import io
import json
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

    def test_ai_builders_prompts_keep_review_rules_from_2026_12_27(self):
        writer = llm._load_prompt_template("prompts/tech-daily-v5.md", "zh")
        editor = llm._load_prompt_template("prompts/edit-v1.md", "zh")
        review = llm._load_prompt_template("prompts/review-v1.md", "zh")
        factcheck = llm._load_prompt_template("prompts/factcheck-v1.md", "zh")
        plan = llm._load_prompt_template("prompts/plan-v1.md", "zh")
        panzi = llm._load_prompt_template("prompts/tech-daily.md", "zh")

        self.assertNotIn("你只看到了文字", writer)
        self.assertIn("视频至少看封面", writer)
        self.assertIn("媒体说明或图片描述", writer)
        self.assertIn("没有附上原文的链接", writer)
        self.assertIn("同一串讨论", writer)
        self.assertIn("五百多字", writer)
        self.assertIn("单独一段，念一句标题", writer)
        self.assertIn("单独写一行 `---`", writer)
        self.assertIn("3000 到 4200 字", writer)

        for text in (editor, review, factcheck):
            self.assertIn("媒体说明或图片描述", text)
        self.assertIn("五百多字", editor)
        self.assertIn("同一串讨论", editor)
        self.assertIn("同一串讨论", review)
        self.assertIn("不要写得过长", review)
        self.assertIn("没看过的媒体", factcheck)
        self.assertIn("同一串讨论", plan)

        self.assertNotIn("视频至少看封面", panzi)
        self.assertNotIn("五百多字", panzi)


class EditTest(unittest.TestCase):
    DRAFT = (
        "<plan>内部选题</plan><script>开场\n\n---\n\n这是一句问句吗？\n\n正文 {braces}\n\n---\n\n"
        "下面是几条快讯。\n\n快讯正文</script><shownotes>s</shownotes><title>t</title>"
    )

    def test_listener_hears_only_the_script_and_editor_gets_the_notes(self):
        with mock.patch.object(llm, "_generate", side_effect=["「某句」→ 听不懂", "edited"]) as generate:
            result = llm._edit_draft(self.DRAFT, FetchResult(1, "POST-SOURCE"), "Show", "prompts/edit-v1.md")
        listener, editor = (c.args[0] for c in generate.call_args_list[:2])
        self.assertEqual(result, "edited")
        self.assertNotIn("POST-SOURCE", listener)
        self.assertNotIn("内部选题", listener)
        self.assertIn("正文 {braces}", listener)
        self.assertIn("POST-SOURCE", editor)
        self.assertIn("「某句」→ 听不懂", editor)
        self.assertIn("标题句不合格式", editor)

    def test_cli_error_result_is_not_used_as_text(self):
        limit = "You've hit your session limit"
        events = [
            {"type": "assistant", "message": {"content": [{"type": "text", "text": limit}]}},
            {"type": "result", "subtype": "success", "is_error": True, "result": limit},
        ]
        proc = mock.Mock(stdin=io.StringIO(), stdout=io.StringIO("\n".join(map(json.dumps, events))),
                         stderr=io.StringIO(""), returncode=1)
        with mock.patch.object(llm.shutil, "which", return_value="/bin/claude"), \
                mock.patch.object(llm.subprocess, "Popen", return_value=proc):
            with self.assertRaisesRegex(RuntimeError, "session limit"):
                llm._generate_via_claude_cli("prompt")

    def test_topic_votes_see_posts_only_and_reach_the_writer(self):
        tweets = FetchResult(1, f"POST-SOURCE\n\n{llm.LINKS_HEADING}\n\nFULL-ARTICLE")
        with mock.patch.object(llm, "_generate", side_effect=["票一", "票二", "票三", "draft"]) as generate:
            result = llm._draft(tweets, "Show", "zh", date(2026, 12, 20), "daily", "", "prompts/tech-daily-v5.md", None)
        prompts = [c.args[0] for c in generate.call_args_list]
        self.assertEqual(result, "draft")
        for vote in prompts[:3]:
            self.assertIn("POST-SOURCE", vote)
            self.assertNotIn("FULL-ARTICLE", vote)
        self.assertIn("FULL-ARTICLE", prompts[3])
        for text in ("票一", "票二", "票三"):
            self.assertIn(text, prompts[3])

    def test_editor_always_gets_the_plan(self):
        replies = ["听众", "主编", self.DRAFT.replace("<plan>内部选题</plan>", ""), "听众", self.DRAFT, "无"]
        with mock.patch.object(llm, "_generate", side_effect=replies) as generate:
            llm._edit(self.DRAFT, FetchResult(1, "p"), "Show", "prompts/edit-v1.md")
        prompts = [c.args[0] for c in generate.call_args_list]
        for i in (1, 2, 4):  # 主编、第一轮编辑、第二轮编辑
            self.assertIn("内部选题", prompts[i])

    def test_only_the_first_round_includes_the_chief_editor(self):
        replies = ["听众意见一", "主编意见", self.DRAFT, "听众意见二", self.DRAFT, "无"]
        with mock.patch.object(llm, "_generate", side_effect=replies) as generate:
            llm._edit(self.DRAFT, FetchResult(1, "POST-SOURCE"), "Show", "prompts/edit-v1.md")
        prompts = [c.args[0] for c in generate.call_args_list]
        self.assertEqual(len(prompts), 6)
        self.assertIn("POST-SOURCE", prompts[1])
        self.assertIn("主编意见", prompts[2])
        self.assertNotIn("主编：\n", prompts[4])

    def test_structure_check_counts_items_and_lengths(self):
        item = lambda title, n: f"{title}。\n\n{'字' * n}"
        script = "\n\n---\n\n".join([
            "开场", item("一", 600), item("二", 300), item("三", 700), item("四", 100), item("五", 100),
            "今天的深聊，讲一件事。\n\n" + "字" * 1600, "下面是几条快讯。\n\n甲", "乙", "收尾",
        ])
        problems = "\n".join(llm._structure_problems(script))
        self.assertIn("要闻有 5 条", problems)
        self.assertIn("深聊有", problems)
        self.assertIn("「三。」", problems)
        self.assertNotIn("快讯有", problems)
        self.assertEqual(len(problems.split("\n")), 3)

    def test_fact_check_replaces_only_uniquely_located_sentences(self):
        fix = "<fix>\n<why>w</why>\n<old>{}</old>\n<new>{}</new>\n</fix>\n"
        report = fix.format("准备撤换。", "已经撤换。") + fix.format("重复", "x") + fix.format("不存在", "y")
        with mock.patch.object(llm, "_generate", return_value=report), self.assertLogs(llm.logger, "WARNING") as logs:
            result = llm._fact_check("董事会准备撤换。重复，重复。", FetchResult(1, "p"), "Show")
        self.assertEqual(result, "董事会已经撤换。重复，重复。")
        self.assertEqual(len([r for r in logs.records if r.levelname == "WARNING"]), 2)

    def test_headline_check_skips_deep_dive_and_quick_items(self):
        script = "开场\n\n---\n\n某公司发布了新模型。\n\n正文\n\n---\n\n今天的深聊，讲什么？\n\n正文\n\n---\n\n下面是几条快讯。\n\n正文\n\n---\n\n另一条快讯"
        self.assertEqual(llm._headline_problems(script), [])


if __name__ == "__main__":
    unittest.main()
