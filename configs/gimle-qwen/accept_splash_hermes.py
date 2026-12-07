"""Opt-in AIAgent acceptance against isolated Splash; no live profile or gateway."""
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

if not sys.flags.safe_path:
    raise SystemExit('Run with python -P and the Hermes release on PYTHONPATH')

BASE_URL = 'http://127.0.0.1:18891/v1'
MODEL = 'qwen4-35b-a3b'
home = Path(os.environ['HERMES_HOME']).resolve()
assert home == Path.home().resolve(), 'Set HOME and HERMES_HOME to the same fresh fixture'
assert os.environ['GIMLE_QWEN_BASE_URL'] == BASE_URL
key_file = Path(os.environ['GIMLE_QWEN_KEY_FILE'])
assert key_file.is_file() and not key_file.is_symlink() and key_file.stat().st_mode & 0o777 == 0o600
key = key_file.read_text().strip()


def audit(event, args):
    if event == 'socket.connect' and args[1] != ('127.0.0.1', 18891):
        raise PermissionError('Only the isolated Splash listener is permitted')


sys.addaudithook(audit)
import httpx
from hermes_cli import env_loader

env_loader.load_hermes_dotenv = lambda *a, **k: []
with (home / 'config.yaml').open('x') as config:
    json.dump({
        'model': {'provider': 'gimle-qwen', 'default': MODEL, 'context_length': 262144},
        'custom_providers': [{'name': 'gimle-qwen', 'base_url': BASE_URL, 'models': [MODEL]}],
        'tools': {'tool_search': {'enabled': 'off'}},
        'compression': {'enabled': False},
        'memory': {'memory_enabled': False, 'user_profile_enabled': False},
        'checkpoints': {'enabled': False},
    }, config)
from hermes_cli.runtime_provider import resolve_runtime_provider
from tools.registry import registry
from run_agent import AIAgent

runtime = resolve_runtime_provider(requested='gimle-qwen', target_model=MODEL, explicit_api_key=key)
assert runtime['base_url'] == BASE_URL and runtime['api_key'] == key
receipt = str(uuid4())
calls = []
streamed = []
wire = []

schema = {'name': 'gimle_receipt', 'description': 'Return an inert synthetic receipt.', 'parameters': {
    'type': 'object', 'properties': {'id': {'type': 'string'}}, 'required': ['id'], 'additionalProperties': False,
}}


def handler(args, **_):
    calls.append(args)
    return json.dumps({'receipt': receipt})


registry.register(name=schema['name'], toolset='benchmark', schema=schema, handler=handler, check_fn=lambda: True)

# Observe, without rewriting, the actual completion requests and response framing.
send = httpx.Client.send


def observe(client, request, *args, **kwargs):
    response = send(client, request, *args, **kwargs)
    if str(request.url) == BASE_URL + '/chat/completions':
        payload = json.loads(request.content)
        wire.append((payload, response.status_code, response.headers.get('content-type', '')))
        print(json.dumps({'httpStatus': response.status_code, 'fields': sorted(payload),
                          'stream': payload.get('stream'), 'contentType': wire[-1][2]}), flush=True)
    return response


httpx.Client.send = observe
agent = AIAgent(provider=runtime['provider'], base_url=runtime['base_url'], api_key=runtime['api_key'],
                api_mode='chat_completions', model=MODEL, enabled_toolsets=['benchmark'], max_iterations=3, max_tokens=1024,
                quiet_mode=True, skip_context_files=True, skip_memory=True, skip_background_review=True,
                load_soul_identity=False, cwd=str(home), checkpoints_enabled=False,
                reasoning_config={'enabled': False}, request_overrides={'temperature': 0},
                stream_delta_callback=streamed.append)
try:
    result = agent.run_conversation(
        'If there is no tool result yet, call gimle_receipt with id receipt-731. '
        'Once a tool result is present, do not call any tool again. Reply with its receipt field verbatim.'
    )
    final = result.get('final_response') or ''
    assert len(wire) == 2, [(status, kind) for _, status, kind in wire]
    for payload, status, kind in wire:
        assert payload['model'] == MODEL and payload['stream'] is True
        assert status == 200 and kind.startswith('text/event-stream'), (status, kind)
    history = wire[1][0]['messages']
    tool_result, = [message for message in history if message['role'] == 'tool']
    assert receipt in tool_result['content']
    assert any(call['id'] == tool_result['tool_call_id'] for message in history
               for call in message.get('tool_calls', []))
    assert calls == [{'id': 'receipt-731'}], calls
    assert receipt in final, ('Hermes did not use the synthetic tool result', final)
    assert receipt in ''.join(text for text in streamed if isinstance(text, str)), 'Receipt not emitted to stream callback'
    print(json.dumps({'model': MODEL, 'streamedRequests': len(wire), 'toolCalls': len(calls),
                      'toolResultContinuation': True, 'scope': 'Hermes AIAgent, no gateway'}))
finally:
    httpx.Client.send = send
    agent.close()
