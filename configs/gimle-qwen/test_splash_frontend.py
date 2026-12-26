"""The Splash wrapper validates the old private chat contract before model work."""
import unittest

from splash_frontend import MAX_OUTPUT, MODELS, validate_chat


class SplashFrontendTests(unittest.TestCase):
    body = {'model': 'qwen4-35b-a3b', 'messages': [{'role': 'user', 'content': 'fixture'}]}

    def test_aliases_and_bounded_output(self):
        for model in MODELS:
            request = validate_chat({**self.body, 'model': model, 'max_tokens': 4096})
            self.assertEqual(request['model'], model)
            self.assertEqual(request['max_tokens'], 4096)
        self.assertEqual(validate_chat(self.body)['max_tokens'], 1024)

    def test_rejects_overrides_and_oversized_output(self):
        for field, value in {'adapters': [], 'draft_model': 'fixture', 'chat_template': 'fixture',
                             'chat_template_kwargs': {}, 'max_completion_tokens': 8, 'max_tokens': MAX_OUTPUT + 1,
                             'n': 2, 'enable_thinking': False}.items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_chat({**self.body, field: value})

    def test_rejects_unknown_message_fields_without_stripping_tool_history(self):
        history = [*self.body['messages'], {'role': 'assistant', 'reasoning_content': 'fixture', 'tool_calls': [
            {'id': 'probe', 'type': 'function', 'function': {'name': 'probe', 'arguments': '{}'}}]},
            {'role': 'tool', 'tool_call_id': 'probe', 'content': 'receipt'}]
        self.assertEqual(validate_chat({**self.body, 'messages': history})['messages'], history)
        with self.assertRaisesRegex(ValueError, 'Unsupported chat message field'):
            validate_chat({**self.body, 'messages': [{**history[0], 'tools': []}]})
