import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

from app.services import llm
from app.services.twitter import FetchResult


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


class GenerateContentTest(unittest.TestCase):
    def test_rejects_placeholder_script(self):
        with mock.patch.object(llm.settings, "llm_backend", "openrouter"), \
                mock.patch.object(llm, "_generate_via_openrouter", return_value="<script>朗读稿</script>\n正文"):
            with self.assertRaisesRegex(ValueError, "过短"):
                llm.generate_content(FetchResult(count=1, text="x"), "Show", "zh", date(2026, 12, 20))


class PromptTest(unittest.TestCase):
    def test_v5_prompt_renders_date_weekday_and_posts(self):
        prompt = llm._build_prompt(
            FetchResult(count=1, text="POST {raw}"), "Show", "zh", date(2026, 12, 20),
            "daily", "", "prompts/tech-daily-v5.md", None,
        )
        self.assertIn("今天是 2026年12月20日，星期日。", prompt)
        self.assertIn("20261220-主标题", prompt)
        self.assertIn("POST {raw}", prompt)


if __name__ == "__main__":
    unittest.main()
