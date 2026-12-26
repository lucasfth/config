"""Gimle only: validate all primary prompts, then --lock or audit existing locks.

For approved revisions, validate the candidate with check() before clearing
uchg on just that file. Replace atomically and re-run --lock immediately.
Keep procedures in on-demand skills, not in the primary prompts.
"""
import argparse
import os
import socket
import stat
from pathlib import Path

LIMITS = {
    'SOUL.md': 2500, 'workspace.md': 900,
    'delivery': 3500, 'review': 2850, 'finance': 2700,
    'interviewer': 2550, 'pocket-loki': 2500, 'legal-counsel': 2500,
    'researcher': 2450, 'shopper': 2450, 'ghost': 2400,
}


def check(name, text):
    if not text.strip() or len(text) > LIMITS[name]:
        raise ValueError(f'{name}: {len(text)}/{LIMITS[name]} characters; refusing empty or oversized prompt')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lock', action='store_true')
    lock = parser.parse_args().lock
    live = Path('/Users/gimle/loki-data/live')
    home = live / 'hermes'
    if socket.gethostname().split('.')[0] != 'gimle' or (Path.home() / '.hermes').resolve() != home:
        raise SystemExit('Expected Gimle Hermes home')
    paths = {'SOUL.md': home / 'SOUL.md', 'workspace.md': live / 'AGENTS.md'}
    for role in LIMITS.keys() - paths.keys():
        paths[role] = home / 'profiles' / role / 'SOUL.md'
    snapshots = {}
    for name, path in paths.items():
        info = path.lstat()
        if path.resolve() != path or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError(f'Unexpected file: {path}')
        text = path.read_bytes().decode()
        check(name, text)
        snapshots[name] = text
    for name, path in paths.items():
        info = path.lstat()
        if lock and not info.st_flags & stat.UF_IMMUTABLE:
            os.chflags(path, info.st_flags | stat.UF_IMMUTABLE, follow_symlinks=False)
        if not path.lstat().st_flags & stat.UF_IMMUTABLE or path.read_bytes().decode() != snapshots[name]:
            raise ValueError(f'Unlocked or changed: {path}')
        print(f'{name}: {len(snapshots[name])}/{LIMITS[name]} locked')


if __name__ == '__main__':
    main()
