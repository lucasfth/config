#!/usr/bin/env python3
"""Mocked readiness checks: never attach a real volume or read a real key."""
import importlib.machinery
import importlib.util
from pathlib import Path
import plistlib
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

path = Path(__file__).resolve().parents[1] / 'scripts/loki-volume-mount'
loader = importlib.machinery.SourceFileLoader('loki_mount', str(path))
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)


class VolumeReadiness(unittest.TestCase):
    def fixture(self):
        self.mount = MagicMock()
        self.mount.__str__.return_value = '/Users/gimle/loki-data'
        self.mount.is_dir.return_value = True
        self.mount.is_symlink.return_value = False
        self.mount.is_mount.return_value = True
        self.mount.stat.return_value = SimpleNamespace(st_uid=501, st_mode=0o700)
        self.mount.iterdir.return_value = iter(())
        self.info = {
            'VolumeUUID': '44ECC35F-62A5-4F26-8475-2DBD481A6271',
            'FilesystemType': 'apfs', 'FileVault': True, 'Locked': False,
            'GlobalPermissionsEnabled': True, 'WritableVolume': True,
        }
        for obj, name, value in (
            (module, 'MOUNT', self.mount), (module.os, 'geteuid', lambda: 0),
            (module.socket, 'gethostname', lambda: 'gimle'),
            (module.pwd, 'getpwnam', lambda _: SimpleNamespace(pw_uid=501)),
        ):
            self.enterContext(patch.object(obj, name, value))
        self.probe = self.enterContext(patch.object(module.subprocess, 'check_output'))
        self.probe.side_effect = lambda _: plistlib.dumps(self.info)
        self.run = self.enterContext(patch.object(module.subprocess, 'run'))

    def test_existing_mount_never_remounts(self):
        self.fixture()
        self.info['MountPoint'] = str(self.mount)
        module.main()
        self.run.assert_not_called()

    def test_mount_unlocked_volume_and_recheck(self):
        self.fixture()
        self.mount.is_mount.return_value = False
        def mount(*args, **kwargs):
            self.mount.is_mount.return_value = True
            self.info['MountPoint'] = str(self.mount)
        self.run.side_effect = mount
        module.main()
        self.run.assert_called_once_with([
            '/usr/sbin/diskutil', 'mount', 'nobrowse', '-mountPoint', str(self.mount),
            self.info['VolumeUUID'],
        ], check=True)
        self.assertEqual(self.probe.call_count, 2)

    def test_locked_wrong_volume_unencrypted_and_mounted_elsewhere_rejected(self):
        for key, value in (('Locked', True), ('VolumeUUID', 'other'),
                           ('FileVault', False), ('MountPoint', '/private/tmp/stage')):
            with self.subTest(key=key):
                self.fixture()
                self.mount.is_mount.return_value = False
                self.info[key] = value
                with self.assertRaises(AssertionError):
                    module.main()
                self.run.assert_not_called()

    def test_refuses_to_hide_root_copy(self):
        self.fixture()
        self.mount.is_mount.return_value = False
        self.mount.iterdir.return_value = iter([Path('live')])
        with self.assertRaisesRegex(AssertionError, 'hide files'):
            module.main()
        self.run.assert_not_called()

    def test_wrong_owner_mode_or_mount_flags_rejected(self):
        for uid, mode, flags in ((0, 0o700, {}), (501, 0o755, {}),
                                 (501, 0o700, {'GlobalPermissionsEnabled': False}),
                                 (501, 0o700, {'WritableVolume': False})):
            with self.subTest(uid=uid, mode=mode, flags=flags):
                self.fixture()
                self.mount.stat.return_value = SimpleNamespace(st_uid=uid, st_mode=mode)
                self.info.update(flags, MountPoint=str(self.mount))
                with self.assertRaises(AssertionError):
                    module.main()
                self.run.assert_not_called()

    def test_nonroot_rejected_before_probe(self):
        self.fixture()
        with patch.object(module.os, 'geteuid', return_value=501):
            with self.assertRaises(AssertionError):
                module.main()
        self.probe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
