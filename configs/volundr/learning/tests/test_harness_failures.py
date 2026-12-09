"""Synthetic SQLite and Pi JSONL inputs; never opens live histories."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from learning import harness_failures as miner


DAY = date(2026, 12, 8)
STAMP = datetime(2026, 12, 7, tzinfo=timezone.utc).timestamp()
SECRET = 'sk-' + ''.join(['live', '-ABCDEFGHIJKLMNOPQRST123456'])  # assembled so no key literal is in source


class MinerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / 'history ?#.db'
        self.sessions = self.root / 'pi'
        self.pi = self.sessions / 'nested' / 'trace.jsonl'
        self.pi.parent.mkdir(parents=True)
        self.append(self.pi, {'type': 'session', 'id': 'private-pi-session'})
        self.config = {'vault': str(self.root / 'vault'), 'state': str(self.root / 'state'),
                       'harness_failures': {'hermes_db': str(self.db), 'pi_sessions': str(self.sessions)}}
        with sqlite3.connect(self.db) as db:
            db.executescript('''
                CREATE TABLE sessions (id TEXT PRIMARY KEY, model TEXT);
                INSERT INTO sessions VALUES ('private-hermes-session', 'hermes-model');
                CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT,
                    role TEXT, content TEXT, tool_calls TEXT, tool_name TEXT, tool_call_id TEXT, timestamp REAL);
            ''')
        self.i = 0
        self.time = STAMP

    @staticmethod
    def append(path, record):
        with path.open('a') as handle:
            handle.write(json.dumps(record) + '\n')

    def message(self, role, content=None, *, calls=None, tool=None, call_id=None, model='pi-model'):
        self.i += 1
        if self.harness == 'loki':
            with sqlite3.connect(self.db) as db:
                db.execute('INSERT INTO messages VALUES (NULL,?,?,?,?,?,?,?)',
                           ('private-hermes-session', role, content, json.dumps(calls) if calls else None,
                            tool, call_id, self.time))
        else:
            message = {'role': role, 'timestamp': int(self.time * 1000)}
            if role == 'tool':
                data = json.loads(content)
                message.update(role='toolResult', isError='error' in data, toolName=tool, toolCallId=call_id,
                               content=[{'type': 'text', 'text': data.get('error', content)}])
            elif calls:
                message.update(model=model, content=[{'type': 'toolCall', 'id': c['id'],
                               'name': c['function']['name'], 'arguments': c['function']['arguments']} for c in calls])
            else:
                message.update(model=model, content=[{'type': 'text', 'text': content}])
            self.append(self.pi, {'type': 'message', 'id': str(self.i), 'message': message})

    def call(self, tool, error=None, args=None, model='pi-model'):
        call_id = f'call-{self.i}'
        self.message('assistant', calls=[{'id': call_id, 'function': {'name': tool,
                     'arguments': args if args is not None else {'value': SECRET}}}], model=model)
        self.message('tool', json.dumps({'error': error} if error else {'success': True}),
                     tool=tool, call_id=call_id)

    def mine(self):
        return miner.run(self.config, today=DAY)

    def files(self):
        return {p.name: p.read_bytes() for p in (self.root / 'state' / 'harness-failures').glob('*.json') if p.name != 'last-report.json'}

    def test_patch_candidates_redact_and_rerun_byte_identically(self):
        for self.harness, tool, message in [('loki', 'patch', 'could not find old_string'),
                                            ('hugi', 'edit', '[E_STALE_ANCHOR] Anchor does not match')]:
            self.call(tool, message + ' ' + SECRET + ' /private/example', args={'old': 'private input'})
        before_db = self.db.read_bytes()
        first = self.mine()
        files = self.files()
        self.assertEqual(first['new_cases']['patch-edit-mismatch'], 2)
        for harness in ('loki', 'hugi'):
            source = json.loads(files[harness + '.json'])
            case, = source['cases'].values()
            self.assertEqual(case['status'], 'candidate')
            self.assertEqual(case['harness'], harness)
            self.assertRegex(case['id'], r'^[0-9a-f]{64}$')
            self.assertRegex(case['session_id_hash'], r'^[0-9a-f]{64}$')
            self.assertEqual(case['date'], '2026-12-07')
            self.assertLessEqual(len(case['excerpt']), 200)
        second = self.mine()
        self.assertFalse(any(second['new_cases'].values()))
        self.assertEqual(files, self.files())
        self.assertEqual(before_db, self.db.read_bytes())
        for private in (SECRET, 'private input', '/private/example', 'private-hermes-session', 'private-pi-session'):
            self.assertNotIn(private, str(files))

    def test_other_classes_guardrails_and_trends_across_incremental_runs(self):
        for self.harness in ('loki', 'hugi'):
            original = self.time
            self.time -= 7 * 86400
            self.call('tool_call')
            self.time = original
            self.call('tool_call', "'calls' is not valid JSON", model='other-model')
            self.call('other_tool', 'failed', args={'a': 1, 'b': 2})
            self.call('other_tool', 'failed', args={'b': 2, 'a': 1})
            self.message('assistant', 'The work is complete.')
            self.message('user', 'Can you check this first?')
        initial = self.mine()
        self.assertEqual(initial['new_cases']['tool-call-arguments'], 2)
        for self.harness in ('hugi', 'loki'):
            self.message('assistant', 'Which part?')
            self.message('user', "That's wrong. PRIVATE_CORRECTION")
            for _ in range(4):
                self.call('other_tool', 'failed', args={'b': 1, 'a': 2})
            for reason in ('not_bot_chat', 'too_many', 'busy', 'open_elsewhere', 'runtime_coordination_required'):
                for _ in range(3):
                    self.call('work_send', reason)
        result = self.mine()
        self.assertEqual(result['new_cases'], {'patch-edit-mismatch': 0, 'tool-call-arguments': 0,
                                               'identical-failing-retry': 2, 'corrected-completion': 2})
        self.assertNotIn('PRIVATE_CORRECTION', str(self.files()))
        rates = {(r['harness'], r['tool'], r['model']): r for r in result['rates']}
        self.assertNotIn('work_send', {r['tool'] for r in rates.values()})
        self.assertEqual(rates['loki', 'tool_call', 'hermes-model']['trend'], '↑')
        self.assertEqual(rates['hugi', 'tool_call', 'other-model']['current']['failed'], 1)

    def test_legacy_hermes_retry_links_three_plaintext_patch_failures(self):
        self.harness = 'loki'
        for i in range(3):
            call_id = f'call_Fixture{i:03}'
            args = '{"old_string":"fixture","new_string":"replacement"}'
            self.message('assistant', calls=[{'id': call_id, 'type': 'function',
                         'function': {'name': 'patch', 'arguments': args}}])
            self.message('tool', 'Could not find a match for old_string in the file.',
                         tool='patch', call_id=call_id)
        result = self.mine()
        self.assertEqual(result['new_cases']['identical-failing-retry'], 1)
        self.assertEqual(result['new_cases']['patch-edit-mismatch'], 3)

    def test_observed_patch_diagnostics_distinguish_mismatches_from_missing_arguments(self):
        self.harness = 'loki'
        self.call('patch', 'Found 2 matches for old_string; use more context.', args={'n': 1})
        self.call('patch', 'Could not find exact match for old_string.', args={'n': 2})
        self.call('patch', 'old_string and new_string are required', args={'n': 3})
        result = self.mine()
        self.assertEqual(result['new_cases']['patch-edit-mismatch'], 2)
        self.assertEqual(result['new_cases']['tool-call-arguments'], 1)

    def test_retry_spans_checkpoint_but_not_batches_success_or_user_turns(self):
        self.harness = 'hugi'
        for _ in range(2):
            self.call('test_tool', 'failed')
        self.assertEqual(self.mine()['new_cases']['identical-failing-retry'], 0)
        self.call('test_tool', 'failed')
        self.assertEqual(self.mine()['new_cases']['identical-failing-retry'], 1)
        self.call('test_tool')
        self.call('test_tool', 'failed')
        ids = ['parallel-1', 'parallel-2', 'parallel-3']
        self.message('assistant', calls=[{'id': i, 'function': {'name': 'test_tool',
                      'arguments': {'value': SECRET}}} for i in ids])
        for i in ids:
            self.message('tool', '{"error":"failed"}', tool='test_tool', call_id=i)
        self.message('user', 'new task')
        for _ in range(2):
            self.call('test_tool', 'failed')
        self.assertEqual(self.mine()['new_cases']['identical-failing-retry'], 0)

    def test_unreadable_source_preserves_checkpoint_and_other_source_runs(self):
        self.harness = 'hugi'
        self.call('edit', '[E_MULTI_MATCH] Multiple matches')
        self.mine()
        before = self.files()['hugi.json']
        self.config['harness_failures']['pi_sessions'] = str(self.root / 'missing')
        self.harness = 'loki'
        self.call('patch', 'Hunk validation failed')
        result = self.mine()
        self.assertEqual(result['sources'], {'loki': 'complete', 'hugi': 'skipped-unreadable'})
        self.assertEqual(result['new_cases']['patch-edit-mismatch'], 1)
        self.assertEqual(self.files()['hugi.json'], before)
        self.assertNotIn(str(self.root), str(result))

    def test_state_inside_history_source_is_rejected_without_writing(self):
        for parent in (self.sessions, self.db):
            with self.subTest(parent=parent), patch.object(miner.sqlite3, 'connect') as connect:
                state = parent / 'unexpected-state'
                self.config['state'] = str(state)
                self.assertEqual(self.mine(), {'state': 'skipped-unsafe-state'})
                connect.assert_not_called()
                self.assertFalse(state.exists())

    def test_nightly_line_is_compact_and_full_report_stays_private(self):
        self.harness = 'hugi'
        self.call('edit', '[E_MULTI_MATCH] Multiple matches')
        full = self.mine()
        line = miner.compact(full, floor=1)
        self.assertNotIn('rates', line)
        self.assertEqual(line['rate_rows'], len(full['rates']))
        self.assertLessEqual(len(line['worst']), 5)
        self.assertLess(len(json.dumps(line)), 2000)
        self.assertEqual(json.loads((self.root / 'state' / 'harness-failures' / 'last-report.json').read_text())['rates'], full['rates'])
        legacy = {'harness': 'loki', 'tool': 'work_read', 'model': 'm', 'trend': '↑',
                  'current': {'calls': 50, 'failed': 40, 'pct': 80.0}, 'prior': {'calls': 0, 'failed': 0, 'pct': None}}
        native = dict(legacy, tool='message_agent', current={'calls': 50, 'failed': 5, 'pct': 10.0})
        tools = [w['tool'] for w in miner.compact(dict(full, rates=[legacy, native]))['worst']]
        self.assertEqual(tools, ['message_agent'])
        self.assertEqual(miner.compact({'state': 'skipped-unsafe-state'}), {'state': 'skipped-unsafe-state'})

    def test_history_source_inside_state_is_rejected_without_writing(self):
        self.config['state'] = str(self.root)
        self.assertEqual(self.mine(), {'state': 'skipped-unsafe-state'})
        self.assertFalse((self.root / 'harness-failures').exists())

    def test_deleted_pi_sessions_leave_the_aggregates(self):
        self.harness = 'hugi'
        self.call('edit', '[E_MULTI_MATCH] Multiple matches')
        self.mine()
        self.assertTrue(any(r['failed'] for r in self.files_rates()))
        self.pi.unlink()
        self.mine()
        self.assertFalse(any(r['failed'] for r in self.files_rates()))

    def files_rates(self):
        return [r['current'] for r in self.mine()['rates'] if r['harness'] == 'hugi'] + \
               [r['prior'] for r in self.mine()['rates'] if r['harness'] == 'hugi']

    def test_state_inside_vault_rejected_before_source_read(self):
        self.config['state'] = str(Path(self.config['vault']) / 'state')
        with patch.object(miner.sqlite3, 'connect') as connect, self.assertRaises(ValueError):
            self.mine()
        connect.assert_not_called()
        self.assertFalse(Path(self.config['vault']).exists())
