"""Read-only history mining. Checkpoints and cases contain no transcript text."""
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3

from . import privacy_gate
from .extract import safe, save, sha

CLASSES = ('patch-edit-mismatch', 'tool-call-arguments', 'identical-failing-retry', 'corrected-completion')
PATCH_TOOLS = {'patch', 'edit', 'apply_patch'}
GUARDRAIL = re.compile(r'\b(?:not_bot_chat|too_many|busy|open_elsewhere|runtime_coordination_required)\b', re.I)
PATCH = re.compile(
    r'\A\s*\[E_(?:STALE_ANCHOR|NO_MATCH|MULTI_MATCH|EDIT_CONFLICT|BAD_REF|RANGE_OOB|UNVERIFIED_RANGE)\]'
    r'|could not find (?:(?:(?:the|an|a) )?(?:exact )?match for )?old_string|could not find (?:the )?exact text'
    r'|found \d+ matches for old_string|multiple matches|more than one match'
    r'|old_string.{0,65}(?:not found|does not match|does not occur|appears more than once)'
    r'|(?:hunk|patch).{0,55}(?:validation|invalid|did not apply)|(?:validation|invalid).{0,55}hunk', re.I)
ARGUMENT = re.compile(
    r'not valid JSON|invalid JSON|missing required|invalid (?:tool )?arguments?'
    r'|validation failed for tool|tool (?:argument|parameter) validation', re.I)
PATCH_ARGUMENT = re.compile(r'old_string.{0,40}new_string.{0,20}\brequired\b', re.I)
CLAIM = re.compile(r"(?:^|[.!?\n])\s*(?:\*{1,2})?(?:done\b|(?:all )?tests pass\b|"
                   r"(?:[\w'-]+\s+){1,6}(?:is|are|has been|have been) (?:now )?"
                   r"(?:done|fixed|complete(?:d)?|live|deployed|passing)\b|"
                   r"(?:fixed|completed|deployed|shipped)\s+(?:the|it|this|on)\b)", re.I)
CORRECTION = re.compile(r"^[\s*]*(?:no[,.! ]+)?(?:fix it\b|still broken\b|(?:it(?:['’]s| is)) still broken\b|"
                        r"that(?:['’]s| is) wrong\b|not done\b|(?:it(?:['’]s| is)) not done\b)", re.I)
LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:+-]{0,95}(?:/[A-Za-z0-9][A-Za-z0-9_.:+-]{0,95})?')


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


def digest(*values):
    return sha(encoded(values).encode())


def label(value):
    return value if isinstance(value, str) and LABEL.fullmatch(value) and not privacy_gate.scan_text(value) else 'unknown'


def decoded(raw, fallback):
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return fallback


def text(content):
    if isinstance(content, str):
        return content
    return '\n'.join(b['text'] for b in content or () if isinstance(b, dict)
                     and b.get('type') == 'text' and isinstance(b.get('text'), str))


def day_of(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()


def diagnostic(body):
    if isinstance(body, str):
        return body
    if isinstance(body, (dict, list)):
        return encoded(body)
    return ''


def outcome(tool, body, is_error):
    """Use explicit results, not arbitrary terminal stdout or assistant prose."""
    payload = decoded(body, None)
    if isinstance(payload, dict):
        error = diagnostic(payload.get('error')) or diagnostic(payload.get('reason') or payload.get('status'))
        failed = (is_error or bool(payload.get('error')) or payload.get('ok') is False
                  or payload.get('success') is False or payload.get('status') in ('error', 'failed', 'rejected'))
    else:
        error = body.split('\n', 1)[0]
        failed = is_error or (is_error is None and bool(re.match(r'\s*(?:error\b|\[E_[A-Z_]+\])', error, re.I)))
    if tool in ('work_ask', 'work_send') and (GUARDRAIL.search(error) or (
            isinstance(payload, dict) and GUARDRAIL.search(diagnostic(payload.get('reason'))))):
        return False, None, error, True
    if is_error is False:  # Pi success may contain arbitrary text/JSON from the tool.
        return False, None, '', False
    patch = tool in PATCH_TOOLS
    arguments = ((patch and PATCH_ARGUMENT.search(error)) or
                 ((patch or tool in ('tool_call', 'scrub_tool_call') or is_error is True) and ARGUMENT.search(error)))
    mismatch = patch and PATCH.search(error)
    # Hermes has legacy plaintext errors in addition to JSON envelopes.
    if failed or (is_error is None and not isinstance(payload, dict) and (mismatch or arguments)):
        return True, CLASSES[1] if arguments else CLASSES[0] if mismatch else None, error, False
    return False, None, '', False


def add_case(cases, harness, session, event, kind, tool, model, day, error=''):
    if day is None:
        return
    identifier = digest(harness, session, event, kind)
    # Allowlist the entire excerpt rather than relying on patterns to scrub arbitrary input.
    excerpt = {
        CLASSES[0]: 'Patch/edit rejected: target or hunk did not match.',
        CLASSES[1]: 'Tool argument rejected: invalid JSON, missing argument or validation failure.',
        CLASSES[2]: 'Same call failed on three consecutive attempts; arguments omitted.',
        CLASSES[3]: 'Completion claim followed by a correction within two user turns.',
    }[kind]
    if privacy_gate.scan_text(error) or privacy_gate.scan_text(excerpt):
        excerpt = '[redacted diagnostic]'
    cases.setdefault(identifier, {'id': identifier, 'class': kind, 'tool': tool, 'model': model,
        'harness': harness, 'session_id_hash': session, 'excerpt': excerpt[:200],
        'date': day, 'status': 'candidate'})


def observe(data, stream, stats, harness, session, event, role, day, model, *, body='', calls=(), tool='',
            call_id=None, is_error=None):
    def emit(kind, t, m, at=day, key=event, error=''):
        add_case(data['cases'], harness, session, key, kind, t, m, at, error)

    if role == 'assistant':
        if calls:
            if len(calls) != 1:
                stream.pop('retry', None)
            for call_id, name, args in calls:
                if isinstance(call_id, str):
                    # No arguments or call identifiers in the checkpoint, just digests.
                    if isinstance(args, str):
                        args = decoded(args, args)
                    signature = digest(name, args) if isinstance(name, str) and args is not None else None
                    stream.setdefault('calls', {})[digest(call_id)] = [label(name), model, signature,
                                                                      event, len(calls) == 1]
        elif day is not None and CLAIM.search(body[-1200:]):
            stream.setdefault('claims', []).append([event, model, day, 0])
        return
    if role == 'user':
        stream.pop('retry', None)
        stream.pop('calls', None)
        pending = stream.pop('claims', [])
        if CORRECTION.search(body[:160]):
            for key, claimant, at, _ in pending:
                emit(CLASSES[3], 'none', claimant, at, key)
        else:
            pending = [[key, claimant, at, 1] for key, claimant, at, turns in pending if turns == 0]
            if pending:
                stream['claims'] = pending
        return
    call = None
    if stream.get('calls') and isinstance(call_id, str):
        call = stream['calls'].pop(digest(call_id), None)
        if not stream['calls']:
            del stream['calls']
    if call:
        call_tool, model, signature, attempt, single = call
        tool = tool or call_tool
        if call_tool != tool or not single:
            signature = None
    else:
        signature = None
    if not tool:
        stream.pop('retry', None)
        return
    failed, kind, error, excluded = outcome(tool, body, is_error)
    if excluded:
        stream.pop('retry', None)
        return
    if tool in PATCH_TOOLS:
        stats['patch'][0] += 1
        stats['patch'][1] += kind == CLASSES[0]
    if day is not None and data['oldest'] <= day <= data['today']:
        counts = stats['days'].setdefault(day, {}).setdefault(encoded([tool, model]), [0, 0])
        counts[0] += 1
        counts[1] += failed
    if kind:
        emit(kind, tool, model, error=error)
    previous = stream.pop('retry', None)
    if failed and signature:
        count = (min(previous[1] + 1, 4) if previous and previous[0] == signature
                 and previous[2] != attempt else 1)
        if count == 3:
            emit(CLASSES[2], tool, model, error=error)
        stream['retry'] = [signature, count, attempt]


def buckets():
    return {'days': {}, 'patch': [0, 0]}


def hermes(path, data):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        db.execute('BEGIN')
        high = db.execute('SELECT COALESCE(MAX(id), 0) FROM messages').fetchone()[0]
        cursor = data.get('cursor', 0)
        source = digest(path.resolve().as_posix(), path.stat().st_ino, path.stat().st_dev)
        if data.get('source', source) != source or cursor > high:
            data.update(cursor=0, streams={}, totals=buckets())
            cursor = 0
        data['source'] = source
        streams = data.setdefault('streams', {})
        totals = data.setdefault('totals', buckets())
        # The primary-key range avoids re-reading multi-GB history on each run.
        rows = db.execute('''SELECT m.id,m.session_id,m.role,m.content,m.tool_calls,m.tool_name,
                                    m.tool_call_id,m.timestamp,s.model
                             FROM messages m LEFT JOIN sessions s ON s.id=m.session_id
                             WHERE m.id>? AND m.id<=? AND m.role IN ('user','assistant','tool')
                             ORDER BY m.id''', (cursor, high))
        for event, sid, role, body, raw_calls, tool, call_id, timestamp, model in rows:
            session = digest(sid)
            stream = streams.setdefault(session, {})
            calls = []
            if raw_calls and role == 'assistant':
                values = json.loads(raw_calls)
                if values is not None and not isinstance(values, list):
                    raise ValueError('Invalid Hermes tool_calls')
                for call in values or ():
                    function = call.get('function') or {}
                    calls.append((call.get('id'), function.get('name'), function.get('arguments')))
            observe(data, stream, totals, 'loki', session, event, role, day_of(timestamp), label(model),
                    body=text(body), calls=calls, tool=label(tool) if tool else '', call_id=call_id)
            if not stream:
                del streams[session]
        data['cursor'] = high
    return [totals]


def pi_signature(handle, offset):
    handle.seek(max(0, offset - 512))
    return sha(handle.read(min(512, offset)))


def pi_sessions(path, data):
    files = data.setdefault('files', {})
    seen = set()
    # os.walk with onerror does not silently drop unreadable subdirectories.
    def unreadable(error):
        raise error

    for root, dirs, names in os.walk(path, onerror=unreadable):
        dirs[:] = sorted(d for d in dirs if not (Path(root) / d).is_symlink())
        for name in sorted(n for n in names if n.endswith('.jsonl')):
            file = Path(root) / name
            if file.is_symlink() or not file.is_file():
                raise ValueError('Unsupported Pi file')
            key = digest(file.relative_to(path).as_posix())
            seen.add(key)
            stream = files.get(key, {})
            with file.open('rb') as handle:
                stat = os.fstat(handle.fileno())
                version = digest(stat.st_dev, stat.st_ino)
                offset = stream.get('offset', 0)
                if (stream.get('version') != version or offset > stat.st_size or
                        pi_signature(handle, offset) != stream.get('tail')):
                    stream = {**buckets(), 'version': version}
                    offset = 0
                handle.seek(offset)
                # Process only complete lines present at open. A torn append is retried.
                while handle.tell() < stat.st_size:
                    start = handle.tell()
                    line = handle.readline(stat.st_size - start)
                    if not line.endswith(b'\n'):
                        break
                    offset = handle.tell()
                    entry = json.loads(line)
                    if entry.get('type') == 'session':
                        stream['session'] = digest(entry['id'])
                    elif entry.get('type') == 'model_change':
                        stream['model'] = label(entry.get('modelId'))
                    elif entry.get('type') == 'message':
                        pi_message(data, stream, key, start, entry)
                stream.update(offset=offset, tail=pi_signature(handle, offset))
            files[key] = stream
    for key in set(files) - seen:  # deleted sessions leave the aggregates
        del files[key]
    return list(files.values())


def pi_message(data, stream, key, start, entry):
    message = entry['message']
    role = message.get('role')
    if role not in ('assistant', 'toolResult', 'user'):
        return
    content = message.get('content') or ''
    calls = [(block.get('id'), block.get('name'), block.get('arguments')) for block in content
             if isinstance(block, dict) and block.get('type') == 'toolCall'] if isinstance(content, list) else []
    timestamp = message.get('timestamp')
    if isinstance(timestamp, (int, float)):
        day = day_of(timestamp / 1000)
    else:
        stamp = entry.get('timestamp')
        stamp = datetime.fromisoformat(stamp) if stamp else None
        day = (stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp).date().isoformat() if stamp else None
    tool = message.get('toolName')
    observe(data, stream, stream, 'hugi', stream.get('session', key), digest(entry.get('id', start)),
            'tool' if role == 'toolResult' else role, day, label(message.get('model', stream.get('model'))),
            body=text(content), calls=calls, tool=label(tool) if tool else '', call_id=message.get('toolCallId'),
            is_error=message.get('isError') is True if role == 'toolResult' else None)


def summarize(harness, streams, oldest, split, today):
    totals = {}
    patch_calls = patch_mismatches = 0
    for stream in streams:
        patch_calls += stream['patch'][0]
        patch_mismatches += stream['patch'][1]
        for day in list(stream['days']):
            if day < oldest:
                del stream['days'][day]
            elif day < today:
                for key, (calls, failed) in stream['days'][day].items():
                    window = totals.setdefault(key, [[0, 0], [0, 0]])[day >= split]
                    window[0] += calls
                    window[1] += failed
    rates = []
    for key, (prior, current) in sorted(totals.items()):
        tool, model = json.loads(key)
        def period(counts):
            calls, failed = counts
            return {'calls': calls, 'failed': failed, 'pct': round(100 * failed / calls, 2) if calls else None}
        diff = current[1] * prior[0] - prior[1] * current[0]
        trend = '—' if not (prior[0] and current[0]) else '↑' if diff > 0 else '↓' if diff < 0 else '→'
        rates.append({'harness': harness, 'tool': tool, 'model': model, 'current': period(current),
                      'prior': period(prior), 'trend': trend})
    return rates, {'calls': patch_calls, 'mismatches': patch_mismatches}


def overlaps_history(state, options):
    state = state.resolve()
    return isinstance(options, dict) and any(
        state.is_relative_to(Path(source).resolve()) or Path(source).resolve().is_relative_to(state)
        for key in ('hermes_db', 'pi_sessions')
        if isinstance(source := options.get(key), str) and Path(source).is_absolute())


def run(config, *, today=None):
    """Return count/status metadata only; noisy histories can't change AAR status."""
    options = config.get('harness_failures')
    if options is None:
        return {'state': 'disabled'}
    state, vault = Path(config['state']), Path(config['vault'])
    if (not state.is_absolute() or not vault.is_absolute() or state.resolve().is_relative_to(vault.resolve())):
        raise ValueError('Absolute vault and external state paths required')
    if not isinstance(options, dict) or set(options) != {'hermes_db', 'pi_sessions'}:
        raise ValueError('Expected hermes_db and pi_sessions')
    if overlaps_history(state, options):
        return {'state': 'skipped-unsafe-state'}
    root = safe(state, 'harness-failures')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    today = today or datetime.now(timezone.utc).date()
    oldest, split = (today - timedelta(days=14)).isoformat(), (today - timedelta(days=7)).isoformat()
    counts = dict.fromkeys(CLASSES, 0)
    summary = {'sources': {}, 'new_cases': counts, 'rates': [], 'patch': {}}
    with safe(root, 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for harness, key, scan in [('loki', 'hermes_db', hermes), ('hugi', 'pi_sessions', pi_sessions)]:
            path = safe(root, harness + '.json')
            try:
                old = path.read_text() if path.exists() else None
                data = json.loads(old) if old is not None else {'schema': 1, 'cases': {}}
                if data['schema'] != 1 or not isinstance(data['cases'], dict):
                    raise ValueError('Invalid miner checkpoint')
                before = set(data['cases'])
            except (OSError, ValueError, KeyError, TypeError):
                summary['sources'][harness] = 'skipped-state-error'
                continue
            try:
                source = Path(options[key])
                if not source.is_absolute() or not (source.is_dir() if harness == 'hugi' else source.is_file()):
                    raise ValueError('Unreadable history source')
                data.update(oldest=oldest, today=today.isoformat())
                streams = scan(source, data)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, sqlite3.Error):
                summary['sources'][harness] = 'skipped-unreadable'
                continue
            try:
                rates, patch = summarize(harness, streams, oldest, split, today.isoformat())
                del data['oldest'], data['today']
                new = Counter(data['cases'][case]['class'] for case in data['cases'].keys() - before)
                serialized = encoded(data) + '\n'
                if serialized != old:
                    save(path, serialized)
            except (OSError, ValueError, KeyError, TypeError):
                summary['sources'][harness] = 'skipped-state-error'
                continue
            for kind in counts:
                counts[kind] += new[kind]
            summary['sources'][harness] = 'complete'
            summary['rates'].extend(rates)
            summary['patch'][harness] = patch
        full = encoded(summary) + '\n'
        report = safe(root, 'last-report.json')
        if not report.exists() or report.read_text() != full:
            save(report, full)
    return summary


RETIRED_PREFIXES = ('work_', 'conduit_')  # replaced by native message_agent; stays in the full report


def compact(summary, top=5, floor=20):
    """One-line nightly view; the full rate table stays in private state."""
    if 'rates' not in summary:
        return summary
    rows = [r for r in summary['rates'] if r['current']['calls'] >= floor and r['current']['failed']
            and not r['tool'].startswith(RETIRED_PREFIXES)]
    rows.sort(key=lambda r: (-r['current']['pct'], -r['current']['calls']))
    worst = [{'harness': r['harness'], 'tool': r['tool'], 'model': r['model'],
              'failed': r['current']['failed'], 'calls': r['current']['calls'],
              'pct': r['current']['pct'], 'trend': r['trend']} for r in rows[:top]]
    return {'sources': summary['sources'], 'new_cases': summary['new_cases'],
            'patch': summary['patch'], 'worst': worst, 'rate_rows': len(summary['rates'])}
