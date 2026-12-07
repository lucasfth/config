"""Launcher preflight checks; no real runtime, credentials, or listeners."""
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).with_name('splash-serve.sh')


class SplashLaunchTests(unittest.TestCase):
    def run_launcher(self, root):
        return subprocess.run(['/bin/sh', str(LAUNCHER)],
                              env={'HOME': str(root), 'GIMLE_QWEN_ROOT': str(root)},
                              capture_output=True, text=True, timeout=5)

    def test_requires_pinned_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            launch = self.run_launcher(Path(folder))
            self.assertEqual(launch.returncode, 78)
            self.assertIn('provision the pinned Splash 1.7.6 release', launch.stderr)

    def test_rejects_missing_assembly_and_key(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            splash = root / 'splash'
            release = splash / 'splash-1.7.6-arm64-macos26'
            for relative in ('python/bin/python3', 'engine/splash', 'server/server.py'):
                file = release / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('#!/bin/sh\nexit 99\n')
                file.chmod(0o700)
            for directory in ('home', 'data'):
                (splash / directory).mkdir()
            pointer = splash / 'prepared-model'
            pointer.write_text(str(root) + '\n')
            launch = self.run_launcher(root)
            self.assertEqual(launch.returncode, 78)
            self.assertIn('must name a local Splash assembly', launch.stderr)
            assembly = splash / 'data/models/.resolved/fixture'
            assembly.mkdir(parents=True)
            pointer.write_text(str(assembly) + '\n')
            launch = self.run_launcher(root)
            self.assertEqual(launch.returncode, 78)
            self.assertIn('prepared Splash model is missing', launch.stderr)
            (assembly / 'model.json').write_text('{}')
            launch = self.run_launcher(root)
            self.assertEqual(launch.returncode, 78)
            self.assertIn('API key must be an owned mode-0600 file', launch.stderr)


if __name__ == '__main__':
    unittest.main()
