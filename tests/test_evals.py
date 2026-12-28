import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evals import run


DAY = "2026-12-18"
POSTS = """[tweet 1]
id: 111
author: Aaron Levie (@levie)
author_bio: ceo @box
time: 2026-12-17T12:00:00.000Z
text: Long-running agents still fail in production.
metrics: like_count=10, retweet_count=0, reply_count=0, quote_count=0, bookmark_count=0
"""


def _repeat(text: str, n: int) -> str:
    return (text * ((n // len(text)) + 1))[:n]


def _paragraphs(sentence: str, total: int) -> str:
    chunks = []
    built = 0
    while built < total:
        piece = sentence
        chunks.append(piece)
        built += len(piece) + 2
    text = "\n\n".join(chunks)
    return text[:total]


def valid_script() -> str:
    sentence = "Aaron Levie 昨天写道，长时 agent 还不能直接放进生产环境。"
    lead = "Aaron Levie 谈长时 agent 的难点。\n\n" + _paragraphs(sentence, 560)
    while len(lead) < 550:
        lead += "他还提到集成。"
    if len(lead) > 650:
        lead = lead[:649] + "。"
    second = (
        "Amjad Masad 谈 AI 加速科研。\n\n"
        + _paragraphs("Replit 的 CEO Amjad Masad 昨天写道，模型擅长检索和重组已有知识。", 420)
    )
    third = (
        "郭宇建议研发放到云端。\n\n"
        "郭宇昨天写道，不要在自己的电脑上做研发，优先用云服务器和云项目。"
        "他说自己目前的做法是用 Claude Projects。"
    )
    deep = (
        "今天的深聊，讲 Simon Willison 为什么觉得 AI 编程更累。\n\n"
        + _paragraphs("Lenny Rachitsky 转述 Simon Willison 的说法，简单的部分被做完了，剩下的都是难决定。", 700)
    )
    quick1 = "下面是几条快讯。\n\nPalcade 开始接受测试用户，Justine Moore 说它像能一起做游戏的社交空间。"
    quick2 = "Riley Brown 说，他现在用 Claude 剪视频，再交给 Gemini 做视频审看。"
    parts = [
        "嗨，各位。\n早上好。\n今天是 2026年12月18日，星期五。\n欢迎收听 AI Builders Daily。\n\n"
        "Aaron Levie 谈了长时 agent 为什么还难进生产。Amjad Masad 写了 AI 加速科研的限度。"
        "后半段深聊，讲 Simon Willison 为什么觉得 AI 编程更累。",
        lead,
        second,
        third,
        deep,
        quick1,
        quick2,
        "今天的内容讲得差不多了。你最近一次让 agent 连续跑很久，卡在哪一步？欢迎到评论区聊聊。\n\n"
        "好了，这就是今天的 AI Builders Daily。感谢收听，我们明天早上见，拜拜。",
    ]
    script = "\n\n---\n\n".join(parts)
    extra = _paragraphs("这条补充只为把全稿字数抬到三千字以上，内容仍来自当天 posts。", 800)
    while len(script) < 3000:
        script = script.replace(third, third + "\n\n" + extra[:200], 1)
        extra = extra[200:] or extra
        if len(script) > 4200:
            break
    return script


def valid_notes() -> str:
    return """## 今日摘要
本期讲了长时 agent、AI 科研和 Simon Willison 的编程感受。

## 重点话题
- 长时 agent：Aaron Levie 认为集成、升级和评估仍要按场景处理。

## 快讯
- Palcade 开始接受测试用户。

## 值得阅读
- [Aaron Levie 谈长时 agent](https://x.com/levie/status/111)：集成和升级仍是难点。
"""


class HardCheckTest(unittest.TestCase):
    def test_valid_script_passes(self):
        problems = run.check_parts(valid_script(), valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertEqual(problems, [])

    def test_short_script_fails_length(self):
        script = valid_script()[:2000]
        problems = run.check_parts(script, valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertTrue(any(p.startswith("篇幅") for p in problems))

    def test_lead_length_is_checked(self):
        script = valid_script().replace(
            "Aaron Levie 谈长时 agent 的难点。",
            "Aaron Levie 谈长时 agent 的难点。短。",
            1,
        )
        # Force a clearly short lead by rewriting the first news item.
        items = run.split_items(valid_script())
        items[1] = "Aaron Levie 谈长时 agent 的难点。\n\n太短了。"
        script = "\n\n---\n\n".join(items)
        problems = run.check_parts(script, valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertTrue(any(p.startswith("头条") for p in problems))

    def test_missing_separator_fails(self):
        script = valid_script().replace("\n---\n", "\n")
        problems = run.check_parts(script, valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertIn("缺少 --- 分隔", problems)

    def test_slop_phrase_fails(self):
        script = valid_script().replace("欢迎收听 AI Builders Daily。", "欢迎收听 AI Builders Daily。有意思的是，今天有几条新闻。", 1)
        problems = run.check_parts(script, valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertTrue(any("有意思的是" in p for p in problems))

    def test_spoken_headline_must_be_statement(self):
        script = valid_script().replace("Aaron Levie 谈长时 agent 的难点。", "长时 agent 难在哪？", 1)
        problems = run.check_parts(script, valid_notes(), "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertTrue(any("标题句" in p for p in problems))

    def test_unknown_shownotes_link_fails(self):
        notes = valid_notes().replace("https://x.com/levie/status/111", "https://example.com/not-in-posts")
        problems = run.check_parts(valid_script(), notes, "20261218-长时agent与AI科研", DAY, POSTS)
        self.assertTrue(any(p.startswith("链接无出处") for p in problems))

    def test_load_raw_supports_step_dir_and_legacy_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            day_dir = out / "demo" / DAY
            day_dir.mkdir(parents=True)
            (day_dir / "script.md").write_text(valid_script(), encoding="utf-8")
            (day_dir / "shownotes.md").write_text(valid_notes(), encoding="utf-8")
            (day_dir / "title.txt").write_text("20261218-长时agent与AI科研\n", encoding="utf-8")
            legacy = out / "legacy"
            legacy.mkdir()
            (legacy / f"{DAY}.txt").write_text(
                run.pack_raw(valid_script(), valid_notes(), "20261218-长时agent与AI科研"),
                encoding="utf-8",
            )
            with mock.patch.object(run, "OUT", out):
                packed = run.load_raw("demo", DAY)
                legacy_raw = run.load_raw("legacy", DAY)
            self.assertIn("<script>", packed)
            self.assertEqual(run.tag(legacy_raw, "title"), "20261218-长时agent与AI科研")

    def test_check_command_needs_no_api_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = root / "cases"
            cases.mkdir()
            (cases / f"{DAY}.md").write_text(POSTS, encoding="utf-8")
            out = root / "out"
            day_dir = out / "demo" / DAY
            day_dir.mkdir(parents=True)
            (day_dir / "script.md").write_text(valid_script(), encoding="utf-8")
            (day_dir / "shownotes.md").write_text(valid_notes(), encoding="utf-8")
            (day_dir / "title.txt").write_text("20261218-长时agent与AI科研\n", encoding="utf-8")
            with mock.patch.object(run, "CASES", cases), mock.patch.object(run, "OUT", out), mock.patch.dict(
                "os.environ", {}, clear=True
            ):
                self.assertTrue(run.check_run("demo", [DAY]))

    def test_score_requires_backend(self):
        with mock.patch.object(run, "backend_name", return_value=""):
            with self.assertRaises(SystemExit):
                run.require_backend()


class RubricHelpersTest(unittest.TestCase):
    def test_verdict_flags_major_fact_and_style(self):
        problems = run.verdict(
            ["篇幅 1000 字"],
            {"issues": [{"quote": "错句", "problem": "编造", "severity": "major"}]},
            {
                "coverage": [{"topic": "必讲", "priority": "must", "covered": False}],
                "items": [],
                "depth": {"score": 3, "reason": "浅"},
                "selection": {"score": 4, "reason": "可"},
            },
            {"scores": {k: {"score": 3, "reason": "弱"} for k in run.STYLE_DIMENSIONS}, "slop": []},
        )
        self.assertTrue(any(p.startswith("硬检查") for p in problems))
        self.assertTrue(any(p.startswith("事实错误") for p in problems))
        self.assertTrue(any(p.startswith("漏掉 must") for p in problems))
        self.assertTrue(any(p.startswith("文风") for p in problems))

    def test_gold_topics_cache_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cache = out / "topics"
            cache.mkdir()
            payload = {"topics": [{"topic": "x", "type": "news", "priority": "must", "why": "y"}]}
            (cache / f"{DAY}.json").write_text(json.dumps(payload), encoding="utf-8")
            with mock.patch.object(run, "OUT", out):
                self.assertEqual(run.gold_topics(DAY), payload)


if __name__ == "__main__":
    unittest.main()
