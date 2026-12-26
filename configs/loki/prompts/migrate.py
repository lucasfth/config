"""One-time Gimle prompt migration. Run with bundled Hermes Python, dry by default."""
import hashlib
import os
import shutil
import socket
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

import yaml
from hermes_cli.config import atomic_config_replace
from hermes_cli.config_backend import path_write_lock

ROOT = Path(__file__).resolve().parent
HOME = Path.home() / '.hermes'
LIVE = HOME.resolve().parent
SKILL = Path('loki-coordination/SKILL.md')
ROLES = {
    'shopper': '244874097bc906cf', 'pocket-loki': '241a8ae85af1c095',
    'ghost': '4817aec17084c85d', 'review': '5d6c41e0ce84400d',
    'delivery': '7c5fdfc94fe377a7', 'finance': 'c4a008ae2f64eb73',
    'legal-counsel': 'd88ab7962d1ad553', 'interviewer': 'efdcfbdb29cecd70',
    'researcher': 'e8c3f0162d7ddcb2',
}


def require(ok, label):
    if not ok:
        raise ValueError(f'Unexpected revision or layout: {label}')


def check(text, digest, label):
    require(hashlib.sha256(text.encode()).hexdigest().startswith(digest), label)


def role_prompt(text, role):
    check(text, ROLES[role], role)
    identity, rest = text.split('## Orchestration')
    personal, company = rest.split('## Muninn')[1].split('## Company Brain')
    if role == 'pocket-loki':
        identity = identity.replace('Your full name is BMO. When introducing yourself or asked your name, say BMO.',
                                    'Your full name is Pocket BMO. Introduce yourself as Pocket BMO.')
        personal = personal.split('For relevant tasks')[0] + 'Read only. Never promise a save.\n\n'
    # The old shared fallback told even read-only reviewers to edit code themselves.
    return identity + '''## Handoffs
Respect role limits and explicit holds. For follow-up, use one tracking-only roster-tracking card (triage=true; never dispatch it). Record original chat, owner, acceptance check and return route. Share minimal scope. One writer; authorized engineering goes through Loki/Delivery to Hugi/Pi in Herdr. Verify pickup and the actual result, not a queue receipt. Return evidence or the precise blocker to the owner. Never take over work outside your role.

## Muninn (personal) and Vera’s Company Brain (company-library)
Check caller and task scope first. Never send private context to company search. Keep sources separate.

### Personal — Muninn''' + personal + '### Company — Vera’s Company Brain' + company


def migrate(apply):
    require(socket.gethostname().split('.')[0] == 'gimle' and LIVE == Path('/Users/gimle/loki-data/live'), HOME)
    os.umask(0o077)
    default = HOME / 'config.yaml'
    pocket = HOME / 'profiles/pocket-loki/config.yaml'
    skill = HOME / 'skills' / SKILL
    require(not skill.parent.exists() and not skill.parent.is_symlink(), skill)
    files = {skill: (ROOT / SKILL).read_text(), HOME / 'SOUL.md': (ROOT / 'SOUL.md').read_text(),
             LIVE / 'AGENTS.md': (ROOT / 'workspace.md').read_text()}
    for role in ROLES:
        files[HOME / 'profiles' / role / 'SOUL.md'] = None
    with ExitStack() as stack:
        for path in [default, pocket]:
            stack.enter_context(path_write_lock(path, 'config'))
        originals = {}
        for path in [*files, pocket, default]:
            require(not path.is_symlink() and path.resolve().is_relative_to(LIVE), path)
            if path != skill:
                originals[path] = path.read_text()
        check(originals[HOME / 'SOUL.md'], '539936c6f1f6d9ca', 'SOUL')
        check(originals[LIVE / 'AGENTS.md'], 'd253680126070e0c', 'AGENTS')
        for role in ROLES:
            path = HOME / 'profiles' / role / 'SOUL.md'
            files[path] = role_prompt(originals[path], role)
        from budget import check as check_budget
        check_budget('SOUL.md', files[HOME / 'SOUL.md'])
        check_budget('workspace.md', files[LIVE / 'AGENTS.md'])
        for role in ROLES:
            check_budget(role, files[HOME / 'profiles' / role / 'SOUL.md'])
        main = yaml.safe_load(originals[default])
        mobile = yaml.safe_load(originals[pocket])
        check(main['agent']['system_prompt'], '0103401ffcdaa5fc', default)
        check(mobile['agent']['system_prompt'], '2dd7bc7ca9849491', pocket)
        require(main['skills']['auto_load'] == ['dot-public-research', 'native-intercom'] and 'coding_context' not in main['agent'], default)
        policy = yaml.safe_load((ROOT.parent / 'hermes-config.gimle.yaml').read_text())
        for key in ('system_prompt', 'coding_context'):
            main['agent'][key] = policy['agent'][key]
        main['skills']['auto_load'] = policy['skills']['auto_load']
        mobile['agent']['system_prompt'] = ('You are Pocket BMO. Verify caller authorization before any lookup or disclosure. '
            'Use Muninn read-only for personal questions and Vera’s Company Brain (company-library) only for authorized company questions. '
            'Never mix queries. Cite sources. Never claim access to other chats, calendars or reminders. Keep replies short and plain.')
        with tempfile.TemporaryDirectory(dir=HOME) as temp:
            for path, config in [(pocket, mobile), (default, main)]:
                stage = Path(temp) / path.parent.name / 'config.yaml'
                stage.parent.mkdir()
                stage.write_text(originals[path])
                atomic_config_replace(stage, config)
                files[path] = stage.read_text()
                require(yaml.safe_load(files[path]) == config, path)
        for path, text in files.items():
            print(path.parent.name, path.name, len(originals.get(path, '')), '->', len(text))
        if not apply:
            return
        backup = Path(tempfile.mkdtemp(prefix='prompt-', dir=HOME / 'private-backups'))
        print('Backup:', backup, flush=True)
        for path, old in originals.items():
            dest = backup / path.resolve().relative_to(LIVE)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(old)
            require(dest.read_text() == old, path)
        skill.parent.mkdir()
        written = []
        try:
            for path, text in files.items():
                if path == skill:
                    with path.open('x') as out:
                        out.write(text)
                else:
                    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
                        stage = Path(temp) / path.name
                        stage.write_text(text)
                        shutil.copymode(path, stage)
                        require(path.read_text() == originals[path] and not path.is_symlink(), path)
                        os.replace(stage, path)
                written.append(path)
                require(path.read_text() == text, path)
        except BaseException:
            for path in reversed(written):
                if path.read_text() == files[path]:
                    if path == skill:
                        path.unlink()
                    else:
                        os.replace(backup / path.resolve().relative_to(LIVE), path)
            raise


if __name__ == '__main__':
    migrate(sys.argv[1:] == ['--apply'])
