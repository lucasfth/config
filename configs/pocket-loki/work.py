"""Read-only Config run cards; one private Mac handoff slot."""
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess

REPO = 'lucasfth/config'
GH = Path.home() / '.nix-profile/bin/gh'
PREFIX = 'https://github.com/' + REPO + '/actions/runs/'


def run_id(value):
    value = str(value)
    if not re.fullmatch(r'[1-9][0-9]{0,17}', value):
        raise ValueError('invalid run ID')
    return value


def gh(*args):
    return json.loads(subprocess.check_output([str(GH), 'run', *args, '-R', REPO],
                                             timeout=8, stderr=subprocess.DEVNULL))


def status(row):
    return (row.get('conclusion') or 'unknown') if row['status'] == 'completed' else row['status']


def summary(row):
    return dict(id=run_id(row['databaseId']), title=row['displayTitle'][:160],
                workflow=row['name'][:80], status=status(row), branch=row['headBranch'][:80])


def cards():
    return [summary(row) for row in gh('list', '--limit', '5', '--json',
                                     'databaseId,displayTitle,name,status,conclusion,headBranch')]


def detail(id_):
    id_ = run_id(id_)
    row = gh('view', id_, '--json', 'databaseId,displayTitle,name,status,conclusion,headBranch,jobs')
    card = summary(row)
    if card['id'] != id_:
        raise ValueError('run mismatch')
    jobs = row['jobs']
    card['checks'] = [dict(name=job['name'][:100], status=status(job)) for job in jobs[:20]]
    card['check_count'] = len(jobs)
    card['checked'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    card['url'] = PREFIX + id_
    return card


def handoff(directory, id_):
    card = detail(id_)
    slot = directory / 'resume.json'
    tmp = slot.with_suffix('.tmp')
    tmp.write_text(json.dumps(card) + '\n')
    tmp.replace(slot)
    return {'saved': True}
