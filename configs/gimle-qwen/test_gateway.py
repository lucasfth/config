"""Exercise the public HTTP contract without loading MLX."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import gateway
import llama_swap as lx


class StubResponse:
    status = 200

    def __init__(self, model):
        self.payload = json.dumps({'model': model, 'choices': [{'message': {'content': 'ready'}}]}).encode()

    def getheader(self, name):
        return 'application/json' if name == 'Content-Type' else None

    def read(self):
        return self.payload

    def read1(self, _size):
        payload, self.payload = self.payload, b''
        return payload


class StubWorker:
    def __init__(self, model):
        self.active = model
        self.events = []
        self.fail = set()

    def stop(self):
        self.events.append(('stop', self.active))
        self.active = None

    def start(self, model):
        assert self.active is None, 'workers overlap'
        self.events.append(('start', model))
        if model in self.fail:
            raise RuntimeError('stub load failed')
        self.active = model

    @contextmanager
    def connection(self, method, path, body=None, timeout=None):
        assert method == 'POST' and path == '/v1/chat/completions'
        self.last_body = json.loads(body)
        assert self.last_body['model'] == self.active
        yield StubResponse(self.active)


class GatewayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.four, self.qwen4 = lx.BUILTIN_ID, lx.QWEN4_ID
        reg = {'active': self.four, 'models': {}}
        for name in (self.four, self.qwen4, 'other-mlx'):
            entry = lx.QWEN4 if name == self.qwen4 else {k: v for k, v in lx.BUILTIN.items() if k != 'model_id'}
            reg['models'][name] = entry
            model = self.root / 'models' / name
            model.mkdir(parents=True)
            if name == self.qwen4:
                for filename, size in lx.QWEN4_SHARDS.items():
                    with (model / filename).open('wb') as file:
                        file.truncate(size)
                continue
            for filename in lx.CORE_FILES:
                (model / filename).write_text('{}')
            (model / 'weights.safetensors').write_bytes(b'x')
        lx.save_atomic(self.root / 'swap-registry.json', reg)
        lx.point(self.root, self.four, reg['models'][self.four])
        self.worker = StubWorker(self.four)
        self.models = gateway.Models(self.root, self.worker)
        self.server = gateway.ThreadingHTTPServer(('127.0.0.1', 0), gateway.handler_for(self.models, 'test-key'))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None):
        url = f'http://127.0.0.1:{self.server.server_port}{path}'
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                     headers={'Authorization': 'Bearer test-key'})
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            return response.status, json.load(response)

    def chat(self, model, **extra):
        return self.request('/v1/chat/completions', {'model': model, 'max_tokens': 8,
                            'messages': [{'role': 'user', 'content': 'hi'}], **extra})

    def journal(self):
        return [json.loads(line) for line in (self.root / 'llama-swap.log').read_text().splitlines()]

    def test_one_request_each_way_and_only_two_advertised(self):
        for want in (self.qwen4, self.four):
            status, data = self.chat(want, stream=True)
            self.assertEqual(status, 200)
            self.assertEqual(data['model'], want)
            self.assertEqual(self.worker.last_body.get('return_progress'), True if want == self.qwen4 else None)
            status, roster = self.request('/v1/models')
            self.assertEqual(status, 200)
            self.assertEqual({row['id'] for row in roster['data']}, {self.four, self.qwen4})
            self.assertEqual([row['id'] for row in roster['data'] if row['active']], [want])
            self.assertEqual(next(row['context_length'] for row in roster['data'] if row['id'] == self.qwen4), 131072)
        self.assertEqual(self.worker.events, [('stop', self.four), ('start', self.qwen4),
                                              ('stop', self.qwen4), ('start', self.four)])
        self.assertEqual([(e['event'], e['from'], e['to']) for e in self.journal()],
                         [('swap', self.four, self.qwen4), ('swap', self.qwen4, self.four)])

    def test_progress_is_not_a_client_override(self):
        self.assertEqual(self.chat(self.qwen4, stream=True, return_progress=True)[0], 400)
        self.assertEqual(self.worker.events, [])
        self.assertEqual(self.chat(self.qwen4)[0], 200)
        self.assertNotIn('return_progress', self.worker.last_body)

    def test_qwen4_requires_all_pinned_shards_and_switches_back_to_mlx(self):
        name = self.qwen4
        path = self.root / 'models' / name
        for filename in lx.QWEN4_SHARDS:
            (path / filename).unlink()
        for filename, size in lx.QWEN4_SHARDS.items():
            self.assertEqual(self.chat(name)[0], 400)
            with (path / filename).open('wb') as file:
                file.truncate(size)
        self.assertEqual(self.worker.events, [])
        self.assertEqual(self.chat(name, reasoning_effort='low')[0], 200)
        self.assertNotIn('reasoning_effort', self.worker.last_body)
        self.assertEqual((self.root / 'model').resolve().name, self.four)
        self.assertEqual(self.chat('default_model')[0], 200)
        self.assertEqual(self.worker.active, self.four)

    def test_failed_load_rolls_back_without_answering_wrong_model(self):
        self.worker.fail = {self.qwen4}
        self.assertEqual(self.chat(self.qwen4)[0], 503)
        self.assertEqual(self.worker.active, self.four)
        self.assertEqual(json.loads((self.root / 'swap-state.json').read_text())['model_id'], self.four)
        self.assertEqual(json.loads(self.models.reg_path.read_text())['active'], self.four)
        self.assertEqual(self.journal()[0]['rolled_back'], self.four)
        self.assertEqual(self.chat(self.four)[0], 200)

    def test_failed_rollback_leaves_gateway_unavailable_without_retrying(self):
        self.worker.fail = {self.four, self.qwen4}
        status, data = self.chat(self.qwen4)
        self.assertEqual(status, 503)
        self.assertIn('rollback failed', data['error'].lower())
        self.assertIsNone(self.worker.active)
        self.assertEqual([event['event'] for event in self.journal()], ['rollback-failed'])
        events = self.worker.events.copy()
        self.assertEqual(self.request('/health')[0], 503)
        self.assertEqual(self.chat(self.four)[0], 503)
        self.assertEqual(self.chat(self.qwen4)[0], 503)
        self.assertEqual(self.worker.events, events)
        self.assertFalse(any(row['active'] for row in self.request('/v1/models')[1]['data']))

    def test_held_and_invalid_requests_do_not_replace_worker(self):
        self.assertEqual(self.chat(self.four)[0], 200)
        self.assertEqual(self.chat(self.qwen4, max_tokens=lx.BUILTIN['max_output'] + 1)[0], 400)
        self.assertEqual(self.chat('other-mlx')[0], 400)
        self.assertEqual(self.worker.events, [])
        self.assertFalse((self.root / 'llama-swap.log').exists())

    def test_cli_switch_and_rollback_preserve_mlx_checkpoint_while_qwen4_runs(self):
        from unittest.mock import patch

        state_path = self.root / 'swap-state.json'
        original = state_path.read_bytes(), (self.root / 'model').readlink()
        with (patch.object(lx, 'PORT', self.server.server_port),
              patch.object(lx, 'api_key_of', return_value='test-key')):
            self.assertEqual(lx.cmd_use(self.root, lx.private_json(self.models.reg_path), self.qwen4, False), 0)
            reg = lx.private_json(self.models.reg_path)
            assert reg is not None
            self.assertEqual(reg['active'], self.qwen4)
            self.assertEqual(self.worker.active, self.qwen4)
            self.assertEqual([r['id'] for r in self.request('/v1/models')[1]['data'] if r['active']], [self.qwen4])
            self.assertEqual((state_path.read_bytes(), (self.root / 'model').readlink()), original)
            self.assertEqual(lx.cmd_rollback(self.root, lx.private_json(self.models.reg_path), False), 0)
            self.assertEqual(lx.private_json(self.models.reg_path)['active'], self.four)
            self.assertEqual(self.worker.active, self.four)
            self.assertEqual([r['id'] for r in self.request('/v1/models')[1]['data'] if r['active']], [self.four])
            self.assertEqual((state_path.read_bytes(), (self.root / 'model').readlink()), original)
            self.worker.fail.add(self.qwen4)
            registry = self.models.reg_path.read_bytes()
            with self.assertRaises(SystemExit) as failed:
                lx.cmd_use(self.root, lx.private_json(self.models.reg_path), self.qwen4, False)
            self.assertEqual(failed.exception.code, 2)
            self.assertEqual(self.models.reg_path.read_bytes(), registry)
            self.assertEqual((state_path.read_bytes(), (self.root / 'model').readlink()), original)
            self.assertEqual(self.worker.active, self.four)

    def test_default_alias_restores_four_bit_after_selecting_heavy_model(self):
        self.assertEqual(self.chat(self.qwen4)[0], 200)
        status, data = self.chat('default_model')
        self.assertEqual(status, 200)
        self.assertEqual(data['model'], self.four)

    def test_configured_qwen4_default_routes_alias(self):
        reg = json.loads(self.models.reg_path.read_text())
        lx.save_atomic(self.models.reg_path, {**reg, 'default': self.qwen4})
        self.assertEqual(self.chat('default_model')[1].get('model'), self.qwen4)
        self.assertEqual(self.chat(self.four)[1].get('model'), self.four)
        self.assertEqual(self.chat('default_model')[1].get('model'), self.qwen4)

    def test_unknown_default_does_not_switch_workers(self):
        reg = json.loads(self.models.reg_path.read_text())
        lx.save_atomic(self.models.reg_path, {**reg, 'default': 'missing'})
        self.assertEqual(self.chat('default_model')[0], 400)
        self.assertEqual(self.worker.events, [])

    def test_boot_records_configured_default_only_after_worker_start(self):
        reg = json.loads(self.models.reg_path.read_text())
        lx.save_atomic(self.models.reg_path, {**reg, 'default': self.qwen4})
        self.worker.active = None
        with patch.object(lx, 'root_of', return_value=self.root), \
                patch.object(lx, 'VOLUME', self.root.resolve()), \
                patch.object(gateway.os, 'umask'), \
                patch.object(gateway.signal, 'signal'), \
                patch.object(gateway.service, 'read_key', return_value='test-key'), \
                patch.object(gateway, 'Worker', return_value=self.worker), \
                patch.object(gateway, 'ThreadingHTTPServer'):
            self.worker.fail.add(self.qwen4)
            with self.assertRaisesRegex(RuntimeError, 'stub load failed'):
                gateway.main()
            self.assertEqual(json.loads(self.models.reg_path.read_text())['active'], self.four)
            self.worker.fail.clear()
            gateway.main()
        self.assertEqual(self.worker.events, [('start', self.qwen4), ('stop', None),
                                             ('start', self.qwen4), ('stop', self.qwen4)])
        self.assertEqual(json.loads(self.models.reg_path.read_text())['active'], self.qwen4)

    def test_qwen4_accepts_assistant_reasoning_in_tool_history(self):
        history = [{'role': 'user', 'content': 'Use test tool'},
                   {'role': 'assistant', 'content': None, 'reasoning': 'Synthetic prior reasoning',
                    'reasoning_content': 'Synthetic prior reasoning',
                    'tool_calls': [{'id': 'call_1', 'type': 'function',
                                    'function': {'name': 'test_tool', 'arguments': '{}'}}]},
                   {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'Ready'}]
        for field, value in [('reasoning_content', 7), ('reasoning', []), ('reasoning_details', [])]:
            invalid = [history[0], {**history[1], field: value}, history[2]]
            self.assertEqual(self.chat(self.qwen4, messages=invalid)[0], 400)
        self.assertEqual(self.worker.events, [])
        self.assertEqual(self.chat(self.qwen4, messages=history)[0], 200)
        replayed = self.worker.last_body['messages'][1]
        self.assertNotIn('reasoning', replayed)
        self.assertEqual(replayed['reasoning_content'], 'Synthetic prior reasoning')

    def test_hermes_reasoning_effort_preserves_qwen4_serving_profile(self):
        for value in ('unlimited', -1, {'budget': -1}):
            status, body = self.chat(self.qwen4, reasoning_effort=value)
            self.assertEqual(status, 400)
            self.assertIn('reasoning_effort', body['error'])
        self.assertEqual(self.worker.events, [])
        for value in ('minimal', 'medium', 'high', 'xhigh', 'max', 'ultra', 'low', 'none'):
            self.assertEqual(self.chat(self.qwen4, reasoning_effort=value)[0], 200)
            self.assertNotIn('reasoning_effort', self.worker.last_body)

    def test_heavy_model_rejects_native_output_override_before_switch(self):
        self.assertEqual(self.chat(self.qwen4, n_predict=-1)[0], 400)
        self.assertEqual(self.worker.events, [])

    def test_stop_timeout_does_not_start_another_worker(self):
        from unittest.mock import patch
        with patch.object(self.worker, 'stop', side_effect=gateway.subprocess.TimeoutExpired('stop', 20)):
            status, data = self.chat(self.qwen4)
            self.assertEqual(status, 503)
            self.assertIn('did not stop', data['error'])
            self.assertEqual(self.chat(self.qwen4)[0], 503)
        self.assertEqual(self.worker.events, [])
        self.assertEqual(self.journal()[0]['event'], 'swap-stop-failed')


class WorkerTests(unittest.TestCase):
    def test_worker_launch_health_chat_and_stop(self):
        from unittest.mock import patch

        # The fixture receives the real Worker subprocess arguments and uses real HTTP.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / 'supervise.py'
            fake.write_text('''
from http.server import BaseHTTPRequestHandler, HTTPServer
import json, os, sys
from pathlib import Path
assert os.environ['GIMLE_QWEN_WORKER'] == '1'
assert int(os.environ['GIMLE_QWEN_GATEWAY_PID']) == os.getppid()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/v1/models':
            assert sys.argv[1:] == ['qwen4-35b-a3b']
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"id":"qwen4-35b-a3b"}]}')
            return
        self.send_response(200 if self.path == '/health' else 404)
        self.send_header('X-Gimle-Model', 'qwen3.5-9b-4bit')
        self.end_headers()
    def do_POST(self):
        assert self.path == '/v1/chat/completions'
        assert self.headers['Authorization'] == 'Bearer fixture'
        self.rfile.read(int(self.headers['Content-Length']))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"fixture":true}')
    def log_message(self, *_): pass
server = HTTPServer(('127.0.0.1', 0), Handler)
Path(os.environ['GIMLE_QWEN_ROOT'], 'port').write_text(str(server.server_port))
server.serve_forever()
''')
            connect = gateway.http.client.HTTPConnection
            def connection(host, _port, **kwargs):
                port = root / 'port'
                if not port.exists():
                    raise ConnectionRefusedError
                return connect(host, int(port.read_text()), **kwargs)
            worker = gateway.Worker(root, 'fixture')
            with (patch.object(gateway, '__file__', str(root / 'gateway.py')),
                  patch.object(gateway.http.client, 'HTTPConnection', side_effect=connection),
                  patch.object(lx, 'HEALTH_TIMEOUT_S', 4)):
                try:
                    worker.start(gateway.MODELS[1])
                    process = worker.process
                    with worker.connection('POST', '/v1/chat/completions', '{}') as response:
                        self.assertEqual(json.load(response), {'fixture': True})
                finally:
                    worker.stop()
                self.assertIsNotNone(process.poll())
                (root / 'port').unlink()
                try:
                    with self.assertRaisesRegex(RuntimeError, 'did not become healthy'):
                        worker.start('wrong-model')
                    self.assertIsNone(worker.process)
                finally:
                    worker.stop()
