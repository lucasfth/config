"""Keep the private Gimle chat boundary on the pinned Splash frontend."""
from dataclasses import replace
from pathlib import Path
import sys

from gateway import GGUF_CHAT_FIELDS
from service import MAX_BODY, MAX_OUTPUT, validate_request

MODELS = frozenset(('qwen4-35b-a3b', 'qwen3.5-9b-4bit', 'default_model'))
ROUTES = frozenset((('GET', '/health'), ('GET', '/v1/models'), ('POST', '/v1/chat/completions')))


def validate_chat(body):
    model = body.get('model')
    if model not in MODELS or body.keys() - GGUF_CHAT_FIELDS:
        raise ValueError('Unsupported chat model or field')
    checked = validate_request(body, model_id=model, max_output=MAX_OUTPUT)
    if type(body.get('n', 1)) is not int:
        raise ValueError('Only one bounded completion is supported')
    for message in checked['messages']:
        allowed = {'role', 'content', 'tool_calls', 'tool_call_id', 'name'}
        if message['role'] == 'assistant':
            allowed.update(k for k in ('reasoning', 'reasoning_content') if isinstance(message.get(k), str))
        if message.keys() - allowed:
            raise ValueError('Unsupported chat message field')
    # The legacy worker rewrites model IDs. Splash handles its own aliases.
    return {**checked, 'model': model}


def main():
    # Run from the pinned release directory; don't edit its installed files.
    sys.path.append(str(Path.cwd()))
    from server import server
    from server.errors import APIError

    class GimleHandler(server.FrontendHandler):
        def parse_request(self):
            if not super().parse_request():
                return False
            if (self.command, self.path) not in ROUTES:
                self.close_connection = True
                self.safe_error(APIError(404, 'not found', 'not_found'), log=False)
                return False
            return True

        def _read_json_body(self, deadline):
            body = super()._read_json_body(deadline)
            try:
                return validate_chat(body)
            except (TypeError, ValueError):
                raise APIError(400, 'Invalid chat request or limit') from None

    server.FrontendHandler = GimleHandler
    server.ROUTES = {key: replace(server.ROUTES[key], public=False) for key in ROUTES}
    server.main()


if __name__ == '__main__':
    # Reuse Splash's framing/timeout/byte-budget machinery before chat validation.
    sys.argv.extend(('--max-request-size', str(MAX_BODY)))
    main()
