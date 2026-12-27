import unittest
from types import SimpleNamespace
from unittest import mock

from app.services import llm


def _call(content, finish_reason):
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)],
        usage=SimpleNamespace(completion_tokens=16384),
    )
    with mock.patch.object(llm, "OpenAI") as client:
        create = client.return_value.chat.completions.create
        create.return_value = response
        return llm._generate_via_openrouter("prompt"), create.call_args.kwargs


class OpenRouterTest(unittest.TestCase):
    def test_truncated_output_reports_the_real_cause(self):
        with self.assertRaisesRegex(RuntimeError, "max_tokens"):
            _call("", "length")

    def test_token_budget_leaves_room_for_reasoning(self):
        content, kwargs = _call("<script>x</script>", "stop")
        self.assertEqual(content, "<script>x</script>")
        # 实测单次推理可超过 16K tokens
        self.assertGreaterEqual(kwargs["max_tokens"], 65536)


if __name__ == "__main__":
    unittest.main()
