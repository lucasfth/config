"""Config collision regression; no production reads, writes or network calls."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

import yaml

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/gimle-qwen-loki'


class LokiConfigTests(unittest.TestCase):
    def test_timeout_entry_gets_complete_endpoint_without_touching_neighbors(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            root = home / 'loki-data/gimle-qwen'
            root.mkdir(parents=True)
            root.parent.chmod(0o700)
            (root.parent / 'live').mkdir()
            (root.parent / 'live/preparation.json').write_text('{}')
            (root / 'api-key').write_text('test-key-not-a-real-secret')
            (root / 'api-key').chmod(0o600)
            config = home / '.hermes/config.yaml'
            config.parent.mkdir()
            initial = {'model': {'provider': 'mimer-qwen', 'default': 'existing'},
                       'providers': {'gimle-qwen': {'request_timeout_seconds': 1200},
                                     'mimer-qwen': {'base_url': 'http://existing.invalid/v1'}},
                       'custom_providers': [{'name': 'gimle-qwen', 'base_url': 'http://127.0.0.1:18789/v1'}],
                       'unrelated': {'preserve': True}}
            original_tail = 'unrelated:\n  preserve: true\n'
            config.write_text(yaml.safe_dump(initial, sort_keys=False))
            volume_info = root.parent.stat()
            real_stat = Path.stat

            def fixture_stat(path, *args, **kwargs):
                if path == root.parent:
                    fields = list(volume_info)
                    fields[4] = 501  # st_uid
                    return os.stat_result(fields)
                return real_stat(path, *args, **kwargs)

            with patch('socket.gethostname', return_value='gimle'), patch('os.getuid', return_value=501), \
                    patch.object(Path, 'home', return_value=home), \
                    patch.object(Path, 'stat', fixture_stat), \
                    patch('sys.argv', [str(SCRIPT)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                runpy.run_path(str(SCRIPT), run_name='__main__')
            result = yaml.safe_load(config.read_text())
            provider = result['providers']['gimle-qwen']
            self.assertEqual(provider['base_url'], 'http://127.0.0.1:18789/v1')
            self.assertEqual(provider['models'], {'qwen3.5-9b-4bit': {'context_length': 262144},
                                                  'qwen4-35b-a3b': {'context_length': 262144}})
            self.assertEqual(provider['request_timeout_seconds'], 1200)
            self.assertEqual(result['providers']['mimer-qwen'], initial['providers']['mimer-qwen'])
            self.assertEqual(result['model'], initial['model'])
            self.assertEqual(result['unrelated'], initial['unrelated'])
            self.assertTrue(config.read_text().endswith(original_tail))

    def test_client_reuses_private_key_file_and_preserves_original_config(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            root = home / '.local/share/gimle-qwen'
            root.mkdir(parents=True)
            key = root / 'api-key'
            key.write_text('test-key-not-a-real-secret')
            key.chmod(0o600)
            descriptor = root / 'client.json'
            base_url = 'http://127.0.0.1:18789/v1'
            client = {'baseUrl': base_url, 'keyFile': str(key)}
            descriptor.write_text(json.dumps({**client, 'baseUrl': 'http://public.invalid/v1'}))
            config = home / '.hermes/config.yaml'
            config.parent.mkdir()
            before = b'# unchanged default\nmodel:\n  provider: existing\n  default: existing-model\n'
            config.write_bytes(before)
            with patch.dict(os.environ, {'HOME': str(home), 'HERMES_HOME': str(config.parent)}), \
                    patch('socket.gethostname', return_value='lucas-macbook-pro.local'), \
                    patch('sys.argv', [str(SCRIPT), '--client']), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, 'private Gimle loopback client descriptor'):
                    runpy.run_path(str(SCRIPT), run_name='__main__')
                self.assertEqual(config.read_bytes(), before)
                descriptor.write_text(json.dumps(client))
                runpy.run_path(str(SCRIPT), run_name='__main__')
                installed = config.read_bytes()
                runpy.run_path(str(SCRIPT), run_name='__main__')
            self.assertEqual(config.read_bytes(), installed)
            result = yaml.safe_load(installed)
            provider = result['providers']['gimle-qwen']
            self.assertEqual(result['model'], yaml.safe_load(before)['model'])
            self.assertEqual(provider['base_url'], base_url)
            self.assertEqual(provider['context_length'], 262144)
            self.assertEqual(set(provider['models']), {'qwen3.5-9b-4bit', 'qwen4-35b-a3b'})
            self.assertTrue(all(m['context_length'] == 262144 for m in provider['models'].values()))
            self.assertNotIn(key.read_bytes(), installed)
            self.assertIn(str(key), provider['key_cmd'])
            self.assertEqual(json.loads(descriptor.read_text()), client)
            self.assertIn(before, [p.read_bytes() for p in config.parent.glob('loki-config-before-*.yaml')])


if __name__ == '__main__':
    unittest.main()
