#!/usr/bin/env python3
"""Dashboard boot must use the private Loki tree on Gimle's Data volume."""
import importlib.machinery
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

path = Path(__file__).resolve().parents[1] / 'scripts/loki-dashboard-run'
loader = importlib.machinery.SourceFileLoader('dashboard_run', str(path))
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)


class DashboardBoot(unittest.TestCase):
    def test_wrong_account_denied(self):
        with patch.object(module.os, 'geteuid', return_value=0):
            with self.assertRaisesRegex(AssertionError, 'gimle'):
                module.main()

    def test_unexpected_data_identity_denied(self):
        for changes in [{'MountPoint': '/'}, {'VolumeUUID': 'other'}]:
            with self.subTest(changes=changes):
                info = {'MountPoint': str(module.DATA_VOLUME), 'VolumeUUID': module.DATA_VOLUME_UUID} | changes
                with patch.object(module.subprocess, 'check_output', return_value=module.plistlib.dumps(info)):
                    with self.assertRaisesRegex(AssertionError, 'main volume'):
                        module.data_device()

    def test_wrong_volume_denied_before_launch(self):
        for mounted, device in [(True, 42), (False, 99)]:
            with self.subTest(mounted=mounted, device=device):
                volume = MagicMock()
                volume.is_mount.return_value = mounted
                volume.lstat.return_value = SimpleNamespace(st_uid=501, st_mode=0o40700, st_dev=device)
                volume.parent.stat.return_value = SimpleNamespace(st_dev=device)
                with patch.object(module, 'VOLUME', volume), \
                     patch.object(module.os, 'geteuid', return_value=501), \
                     patch.object(module.socket, 'gethostname', return_value='gimle'), \
                     patch.dict(module.os.environ, {'HOME': '/Users/gimle'}), \
                     patch.object(module, 'data_device', return_value=42), \
                     patch.object(module, 'GATE') as gate, \
                     patch.object(module.os, 'execv') as launch:
                    gate.is_file.return_value = False
                    with self.assertRaisesRegex(AssertionError, 'main volume'):
                        module.main()
                    launch.assert_not_called()

    def test_main_volume_uses_existing_dashboard_wrapper(self):
        volume = MagicMock()
        volume.is_mount.return_value = False
        volume.lstat.return_value = SimpleNamespace(st_uid=501, st_mode=0o40700, st_dev=42)
        volume.parent.stat.return_value = SimpleNamespace(st_dev=42)
        gate = MagicMock()
        gate.is_file.return_value = True
        gate.resolve.return_value = Path('/nix/store/existing-etc/loki/production-enabled')
        gate.stat.return_value = SimpleNamespace(st_uid=0, st_mode=0o100444)
        with patch.object(module.os, 'geteuid', return_value=501), \
             patch.object(module.socket, 'gethostname', return_value='gimle'), \
             patch.dict(module.os.environ, {'HOME': '/Users/gimle'}), \
             patch.object(module, 'VOLUME', volume), \
             patch.object(module, 'GATE', gate), \
             patch.object(module, 'data_device', return_value=42), \
             patch.object(module.Path, 'is_file', return_value=True), \
             patch.object(module.os, 'execv') as launch:
            module.main()
            launch.assert_called_once_with('/bin/bash', ['/bin/bash', str(module.RUNNER)])


if __name__ == '__main__':
    unittest.main()
