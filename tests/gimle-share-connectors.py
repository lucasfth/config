import runpy
import unittest
from pathlib import Path


plan = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/gimle-share-connectors'))['plan']


class Sharing(unittest.TestCase):
    def setUp(self):
        self.entry = dict(command='/opt/connector', args=[], tools=dict(include=['lookup'], resources=False, prompts=False))
        self.target = dict(platform_toolsets=dict(cli=['web'], desktop=['web'], telegram=['web']))

    def test_share_only_local_and_idempotent(self):
        patched = plan(self.target, 'lookup', self.entry)
        self.assertEqual(patched['platform_toolsets'], dict(cli=['web', 'lookup'], desktop=['web', 'lookup'], telegram=['web']))
        self.assertNotIn('mcp_servers', self.target)
        self.assertEqual(plan(patched, 'lookup', self.entry), patched)

    def test_refuse_overwrite_and_implicit_defaults(self):
        self.target['mcp_servers'] = {'lookup': {'command': '/different'}}
        with self.assertRaises(ValueError):
            plan(self.target, 'lookup', self.entry)
        with self.assertRaises(ValueError):
            plan({'platform_toolsets': {'cli': ['web']}}, 'lookup', self.entry)

    def test_refuse_env_remote_transport_and_unbounded_tools(self):
        for extra in ({'env': {'TOKEN': 'test'}}, {'url': 'https://example.com'}, {'tools': {'include': ['*']}}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                plan(self.target, 'lookup', self.entry | extra)

    def test_refuse_existing_external_exposure(self):
        self.target['platform_toolsets']['telegram'].append('lookup')
        with self.assertRaises(ValueError):
            plan(self.target, 'lookup', self.entry)


if __name__ == '__main__':
    unittest.main()
