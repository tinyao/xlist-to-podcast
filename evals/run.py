"""
文稿评测：对三步写稿流程的产出做硬检查，并在配置了模型后端时跑 LLM 评审。

  python -m evals.run check --run v1-3step [--dates 2026-12-18 ...]  # 离线硬检查，不需要 API key
  python -m evals.run score --run v1-3step [--dates ...]             # 硬检查 + LLM 评审
  python -m evals.run calibrate                                      # 校准文风评审：旧稿应不及格，参考节目应及格

三步流程把产出写到 data/evals/{run}/{date}/script.md、shownotes.md、title.txt。
也兼容旧的 data/evals/{run}/{date}.txt（带 <script>/<shownotes>/<title> 标签）。
达标标准见 verdict()。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "cases"
OUT = ROOT.parent / "data/evals"
REFERENCE_DIR = ROOT.parent / "references/声动早咖啡"
SHOW = "AI Builders Daily"
DEV = ["2026-11-30", "2026-12-18", "2026-12-20", "2026-12-21", "2026-12-23"]
WORKERS = 5
logger = logging.getLogger(__name__)

AUDIENCE = """听众是想和 AI 一线保持同步的从业者：工程师、产品经理、创业者。他们关心 AI builders 在做什么、怎么做、学到了什么，不关心网红自媒体。
节目挑三类内容：
- news：圈内热议的新闻
- product：有趣或值得关注的产品、功能发布
- insight：有趣或值得关注的观点、洞察、一线实践"""

SLOP_PATTERNS = (
    "有意思的是",
    "值得注意的是",
    "有一个细节",
    "他说得很直接",
    "每一条都很具体",
    "这件事值得展开聊聊",
    "放在一起看",
    "引发热议",
    "被大量转发",
    "很多人都在谈",
)
JARGON = (
    "护城河",
    "范式",
    "拐点",
    "赛道",
    "赋能",
    "闭环",
    "底层逻辑",
    "重新定义",
    "杠杆",
    "沉淀",
)


# ── 素材 ─────────────────────────────────────────────────────────────────────

def posts(day: str) -> str:
    return (CASES / f"{day}.md").read_text(encoding="utf-8")


def material(day: str, fetch: bool = False) -> str:
    """推文 + 本地缓存的链接原文。硬检查默认不联网；原文只缓存在本地，不进仓库。"""
    path = OUT / "articles" / f"{day}.md"
    if fetch and not path.exists():
        articles = fetch_articles(posts(day))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(articles, encoding="utf-8")
    articles = path.read_text(encoding="utf-8") if path.exists() else ""
    heading = "===== 以下是 posts 里的链接所指向的原文 ====="
    return f"{posts(day)}\n\n{heading}\n\n{articles}" if articles else posts(day)


def fetch_articles(posts_text: str) -> str:
    """尽力读取 posts 里的公开外链。失败的链接跳过，不阻断评测。"""
    urls = []
    seen = set()
    for url in re.findall(r"https?://[^\s)\]>\"]+", posts_text):
        url = url.rstrip(".,;，。")
        host = re.sub(r"^www\.", "", re.sub(r"^https?://", "", url).split("/")[0].lower())
        if any(host == h or host.endswith("." + h) for h in (
            "x.com", "twitter.com", "t.co", "twimg.com", "youtube.com", "youtu.be",
            "spotify.com", "podcasts.apple.com",
        )):
            continue
        if url not in seen:
            seen.add(url)
            urls.append(url)
    blocks = []
    for url in urls[:12]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; eval-reader/1.0)"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read(400_000).decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError, ValueError):
            continue
        text = re.sub(r"(?is)<(script|style|nav|footer|header|svg|noscript|form)\b.*?</\1>", " ", raw)
        text = " ".join(re.sub(r"(?s)<[^>]+>", " ", text).split())
        if len(text) < 800:
            continue
        blocks.append(f"[article {len(blocks) + 1}]\nurl: {url}\ncontent: {text[:12000]}")
    return "\n\n".join(blocks)


def tag(raw: str, name: str) -> str:
    match = re.search(rf"<{name}>(.*?)</{name}>", raw, re.DOTALL)
    return match.group(1).strip() if match else ""


def spoken_units(text: str) -> int:
    """念起来的长度：一个汉字算 1，一个英文单词或数字算 1。"""
    return len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9.\-]+", text))


def reference_text(prefix: str, limit: int = 5000) -> str:
    """参考节目开头到新闻段落，去掉时间戳，在句号处截断。"""
    path = next(REFERENCE_DIR.glob(f"{prefix}-*.md"))
    lines = re.findall(r"^\[[\d:]+\] - [^:]+: (.*)$", path.read_text(encoding="utf-8"), re.M)
    text = "".join(lines)[:limit]
    return text[:text.rindex("。") + 1]


# ── 读取产出 ─────────────────────────────────────────────────────────────────

def pack_raw(script: str, notes: str, title: str) -> str:
    return f"<title>{title}</title>\n<script>\n{script}\n</script>\n<shownotes>\n{notes}\n</shownotes>"


def load_raw(run: str, day: str) -> str:
    """读取一期产出。优先三步流程目录，其次旧的 {date}.txt。"""
    folder = OUT / run / day
    script_path = folder / "script.md"
    if script_path.exists():
        notes_path = folder / "shownotes.md"
        title_path = folder / "title.txt"
        script = script_path.read_text(encoding="utf-8").strip()
        notes = notes_path.read_text(encoding="utf-8").strip() if notes_path.exists() else ""
        title = title_path.read_text(encoding="utf-8").strip() if title_path.exists() else ""
        return pack_raw(script, notes, title)
    legacy = OUT / run / f"{day}.txt"
    if legacy.exists():
        return legacy.read_text(encoding="utf-8")
    raise FileNotFoundError(f"missing eval output for {run} {day}")


def previous_raw(run: str, day: str) -> str:
    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    try:
        return load_raw(run, prev)
    except FileNotFoundError:
        return ""


# ── 模型后端 ─────────────────────────────────────────────────────────────────

def backend_name() -> str:
    if os.environ.get("EVAL_LLM_BACKEND"):
        return os.environ["EVAL_LLM_BACKEND"]
    if shutil.which("claude"):
        return "claude"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return ""


def require_backend() -> str:
    name = backend_name()
    if not name:
        raise SystemExit(
            "没有可用的模型后端。硬检查请用 python -m evals.run check；"
            "score / calibrate 需要 claude CLI，或 OPENROUTER_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY。"
        )
    return name


def ask_json(prompt: str, model: str = "opus") -> dict:
    raw = generate_text(prompt + "\n\n只输出一个 JSON 对象，不要代码块，不要其他文字。", model=model)
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1], strict=False)


def generate_text(prompt: str, model: str = "opus") -> str:
    name = require_backend()
    if name == "claude":
        return _generate_via_claude_cli(prompt, model=model)
    if name == "openrouter":
        mapped = {"opus": "anthropic/claude-opus-4.6", "sonnet": "anthropic/claude-sonnet-4.6"}.get(model, model)
        return _generate_via_openai_compat(
            prompt,
            base_url="https://openrouter.ai/api/v1",
            api_key=os.environ["OPENROUTER_API_KEY"],
            model=mapped,
        )
    if name == "openai":
        mapped = {"opus": "gpt-4.1", "sonnet": "gpt-4.1-mini"}.get(model, model)
        return _generate_via_openai_compat(
            prompt,
            base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            api_key=os.environ["OPENAI_API_KEY"],
            model=mapped,
        )
    if name == "anthropic":
        mapped = {"opus": "claude-opus-4-6", "sonnet": "claude-sonnet-4-6"}.get(model, model)
        return _generate_via_anthropic(prompt, model=mapped)
    raise SystemExit(f"未知模型后端: {name}")


def _generate_via_claude_cli(prompt: str, model: str = "opus") -> str:
    claude_path = shutil.which("claude")
    if not claude_path:
        raise RuntimeError("Claude CLI not found")
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    proc = subprocess.run(
        [
            claude_path, "-p", "--model", model, "--max-turns", "1",
            "--output-format", "text", "--no-session-persistence", "--tools", "",
        ],
        input=prompt,
        capture_output=True,
        text=True,
        env=env,
        timeout=1200,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "claude CLI failed")
    return proc.stdout.strip()


def _generate_via_openai_compat(prompt: str, base_url: str, api_key: str, model: str) -> str:
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _generate_via_anthropic(prompt: str, model: str) -> str:
    payload = json.dumps({
        "model": model,
        "max_tokens": 8000,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload,
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return "".join(part.get("text", "") for part in data.get("content", []))


# ── 硬检查 ───────────────────────────────────────────────────────────────────

def split_items(script: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?m)^---$", script) if s.strip()]


def lead_item(script: str) -> str:
    items = split_items(script)
    for item in items[1:]:
        if item.startswith("今天的深聊") or re.match(r"下面是.{1,2}条快讯", item):
            continue
        return item
    return ""


def check_parts(script: str, notes: str, title: str, day: str, source: str | None = None) -> list[str]:
    """返回硬性问题列表，空列表表示通过。不访问网络，不需要 API key。"""
    source = source if source is not None else material(day, fetch=False)
    items = split_items(script)
    problems = []

    if not 3000 <= len(script) <= 4200:
        problems.append(f"篇幅 {len(script)} 字")
    month = str(int(day[5:7]))
    day_num = str(int(day[8:10]))
    expected_open = f"嗨，各位。\n早上好。\n今天是 {day[:4]}年{month}月{day_num}日"
    expected_open_padded = f"嗨，各位。\n早上好。\n今天是 {day[:4]}年{day[5:7]}月{day[8:10]}日"
    if not (script.startswith(expected_open) or script.startswith(expected_open_padded)):
        problems.append("开场不符")
    if "欢迎收听 AI Builders Daily。" not in script[:120]:
        problems.append("开场缺欢迎语")
    if not script.endswith(f"好了，这就是今天的 {SHOW}。感谢收听，我们明天早上见，拜拜。"):
        problems.append("告别语不符")
    if re.search(r"(?m)^---$", script) is None:
        problems.append("缺少 --- 分隔")

    main_title = title.partition("-")[2]
    if not title.startswith(day.replace("-", "") + "-") or not main_title or len(main_title) > 24:
        problems.append(f"标题不符: {title}")

    if not notes:
        problems.append("缺少 shownotes")
    else:
        for heading in ("## 今日摘要", "## 重点话题", "## 快讯", "## 值得阅读"):
            if heading not in notes:
                problems.append(f"shownotes 缺少 {heading}")

    quick = next((i for i, s in enumerate(items) if re.match(r"下面是.{1,2}条快讯", s)), len(items) - 1)
    main = [s for s in items[1:quick] if not s.startswith("今天的深聊")]
    if not 3 <= len(main) <= 4:
        problems.append(f"要闻 {len(main)} 条")
    if main:
        lead_len = len(main[0])
        if not 550 <= lead_len <= 650:
            problems.append(f"头条 {lead_len} 字")
    for s in main:
        head = s.split("\n")[0]
        units = spoken_units(head)
        if units < 8 or units > 20:
            problems.append(f"标题句长度不符: {head}")
        if not head.endswith("。") or "？" in head or "?" in head:
            problems.append(f"标题句不是陈述句: {head}")
        if "\n\n" not in s:
            problems.append(f"标题句没有单独成段: {head}")

    if any(s.startswith("今天的深聊") for s in items):
        deep = next(s for s in items if s.startswith("今天的深聊"))
        if not deep.startswith("今天的深聊，讲"):
            problems.append("深聊开场不符")

    if quick < len(items) - 1:
        quick_items = items[quick:-1]
        # 第一条快讯段包含引入句，后面每条快讯各占一段
        quick_count = max(0, len(quick_items))
        if not 2 <= quick_count <= 4:
            problems.append(f"快讯 {quick_count} 条")
    else:
        problems.append("缺少快讯")

    if n := len(re.findall(r"不是[^。？！\n]{1,25}[，。]?\s*而是", script)):
        problems.append(f"「不是…而是…」{n} 次")
    for phrase in SLOP_PATTERNS:
        if phrase in script:
            problems.append(f"套话: {phrase}")
    for word in JARGON:
        if word in script:
            problems.append(f"套话: {word}")
    if "信号" in script:
        problems.append("套话: 信号")
    if m := re.search(r"https?://|@\w|[（）()]|——|[*#]", script):
        problems.append(f"不适合朗读的符号: {m[0]}")
    for p in script.split("\n\n"):
        if p.strip() == "---":
            continue
        if len(p) > 260:
            problems.append(f"段落过长 {len(p)} 字: {p[:20]}")

    own = {i: a.lower() for i, a in re.findall(r"^id: (\d+)\nauthor: .*\(@(\w+)\)", source, re.M)}
    for url in re.findall(r"\]\((https?://[^)]+)\)", notes):
        m = re.search(r"(?:x|twitter)\.com/(\w+)/status/(\d+)", url)
        if url not in source and not (m and own.get(m[2]) == m[1].lower()):
            problems.append(f"链接无出处: {url}")
    return problems


def check(raw: str, day: str) -> list[str]:
    script, notes, title = (tag(raw, n) for n in ("script", "shownotes", "title"))
    if re.search(r"<(script|shownotes|title)>", re.sub(r"<(script|shownotes|title)>.*?</\1>", "", raw, flags=re.S)):
        extra = ["标签不完整"]
    else:
        extra = []
    return extra + check_parts(script, notes, title, day)


def check_run(run: str, days: list[str]) -> bool:
    failed = 0
    for day in days:
        raw = load_raw(run, day)
        problems = check(raw, day)
        status = "PASS" if not problems else "FAIL"
        print(f"{status} {day}")
        for problem in problems:
            print("  -", problem)
        failed += bool(problems)
    print(f"\n{len(days) - failed}/{len(days)} 硬检查通过")
    return failed == 0


# ── LLM 评审 ─────────────────────────────────────────────────────────────────

def gold_topics(day: str) -> dict:
    """只看 posts 列出当天该讲的话题。结果缓存，保证各轮用同一份标准。"""
    path = OUT / "topics" / f"{day}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    result = ask_json(f"""你是一档中文 AI 播客的主编。{AUDIENCE}

下面是当天的 posts。请列出今天最应该讲的话题，最多 8 个，按重要性排序。判断依据：几位成员各自谈到、有新事实、有具体做法或理由、对 builders 有用。
priority 只有两种：must 表示漏掉就是失职，最多 4 个，宁缺毋滥；should 表示讲了更好。

输出格式：{{"topics": [{{"topic": "一句话说明", "type": "news|product|insight", "priority": "must|should", "why": "理由"}}]}}

<posts>
{posts(day)}
</posts>""")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def judge_facts(raw: str, day: str) -> dict:
    return ask_json(f"""你是事实核查员。逐句核对播客稿，找出素材里没有依据的说法。素材是 posts 和后面附的链接原文，下面统称 posts。

重点查：张冠李戴（把 A 说的写成 B 说的，或混淆发帖人和被引用的人）、编造或算错的数字、posts 没有的因果和动机、把宣传说法写成事实、曲解原意、描述了 posts 文字里没有的图片或视频内容。
不算问题：对公开概念的正确解释；公众人物众所周知的身份；合理的单位换算、四舍五入；根据时间戳换算出的“昨天”“今天凌晨”（节目在北京时间早上 7 点播出，posts 是 UTC 时间）。

major：听众会因此得到错误信息。minor：不够严谨，但不误导。
每条都要摘出稿子原句和 posts 里的依据。拿不准就不要列。

输出格式：{{"issues": [{{"quote": "稿子原句", "problem": "问题", "evidence": "posts 里的原文或‘无’", "severity": "major|minor"}}]}}

<posts>
{material(day, fetch=True)}
</posts>

<播客稿>
{tag(raw, "script")}
</播客稿>""")


def judge_editorial(raw: str, day: str, previous: str = "") -> dict:
    """单次打分会在及格线上下跳，所以独立评三次：分数取中位数，是否讲到按多数算。"""
    with ThreadPoolExecutor(3) as ex:
        votes = list(ex.map(lambda _: _judge_editorial_once(raw, day, previous), range(3)))
    middle = lambda key: sorted(votes, key=key)[1]
    result = {k: middle(lambda v: v[k]["score"])[k] for k in ("depth", "selection")}
    result["items"] = middle(lambda v: sum(not i["fit"] for i in v["items"]))["items"]
    result["coverage"] = [
        {"topic": t["topic"], "priority": t["priority"],
         "covered": sum(v["coverage"][n]["covered"] for v in votes if n < len(v["coverage"])) >= 2}
        for n, t in enumerate(gold_topics(day)["topics"])
    ]
    return result


def _judge_editorial_once(raw: str, day: str, previous: str = "") -> dict:
    context = f"""
前一天的节目稿附在最后。前一天已经详细讲过的事，今天只用一两句补充新进展是对的，不算篇幅给少了；重复讲才要扣分。
""" if previous else ""
    appendix = f"\n\n<前一天的节目稿>\n{tag(previous, 'script')}\n</前一天的节目稿>" if previous else ""
    return ask_json(f"""你是一档中文 AI 播客的主编，正在审稿。{AUDIENCE}

下面的“应讲话题”是另一位编辑只看当天 posts 列出来的。请判断：
1. coverage：每个应讲话题，稿子讲了没有。只要核心事实讲到就算 true。
2. items：稿子里的每条内容（要闻、深聊、快讯都算），属于哪一类，对听众有没有用。fit 为 false 的情况：网红营销、涨粉变现技巧、个人生活花絮、空泛表态、和 AI 或科技无关、活动推广。
3. depth（1-5）：读完后，听众能不能知道 builders 具体怎么做、为什么这么做、结果如何。5 = 关键做法和数据都讲到了；4 = 主要话题讲透了，个别可以更深；3 = 大多停留在“某人说了什么”；1 = 只有标题。
4. selection（1-5）：深聊选得对不对，篇幅是不是给了最重要的内容，有没有一件事拖得太长。
每个分数给出具体理由，扣分要指出是哪一条。coverage 按应讲话题的顺序逐条列出，不要增减。
{context}
输出格式：{{"coverage": [{{"topic": "", "priority": "must|should", "covered": true}}], "items": [{{"item": "", "type": "news|product|insight", "fit": true, "reason": ""}}], "depth": {{"score": 0, "reason": ""}}, "selection": {{"score": 0, "reason": ""}}}}

<应讲话题>
{json.dumps(gold_topics(day), ensure_ascii=False)}
</应讲话题>

<播客稿>
{tag(raw, "script")}
</播客稿>{appendix}""")


STYLE_DIMENSIONS = {
    "switching": "只用耳朵听，能不能立刻知道换了一条新闻、现在讲到哪个部分",
    "clarity": "听一遍能不能懂：术语和人物有没有交代，一句话里的信息会不会太多，指代清不清楚",
    "spoken": "像不像主播在说话：句子完整通顺，长短自然；不像翻译腔、文章、PPT，也没有切成碎句",
    "concrete": "每句话有没有实在的信息；有没有空话、点评、升华、对听众喊话",
    "flow": "预告和正文对不对得上；每条新闻内部，前后句有没有逻辑衔接，还是一串事实硬堆在一起；收尾会不会突然",
}


def judge_style(script: str) -> dict:
    """独立评 5 次，各维度取中位数，减少单次打分的波动。"""
    with ThreadPoolExecutor(3) as ex:
        votes = list(ex.map(_judge_style_once, [script] * 5))
    scores = {k: sorted((v["scores"][k] for v in votes), key=lambda s: s["score"])[2] for k in STYLE_DIMENSIONS}
    return {"scores": scores, "slop": sorted((v["slop"] for v in votes), key=len)[2]}


def _judge_style_once(script: str) -> dict:
    dims = "\n".join(f"- {k}：{v}" for k, v in STYLE_DIMENSIONS.items())
    return ask_json(f"""你是一位严格的中文播客编辑，只评文风，不评选题和事实。

{AUDIENCE}
听众懂 AI 行业的常用词，例如 agent、MCP、token、预训练、后训练、评测、开放权重、API，也认识主要公司和它们的主力产品，这些不需要解释。但不出名的人、新产品、新功能、项目内部的叫法，需要交代。

这类早报的惯例是：每条新闻先念一句标题，条目之间有停顿，不写过渡句。稿子里单独一行的 --- 就是停顿。不要因为条目之间没有过渡句扣分。

<参考节目> 是一档成熟的中文商业早报节目的逐字稿节选，由语音识别转写，可能有错字，忽略错字。它代表 5 分的播出水准。请以它为标尺，给 <待评稿> 打分。

各维度 1-5 分：5 = 和参考节目一样好；4 = 可以直接播，有小瑕疵；3 = 能听，但明显需要编辑返工；2 = 问题很多；1 = 不能播。
{dims}

另外，逐条列出 slop，也就是 AI 味明显的句子：空泛升华、硬凑排比或三点、先立靶子再推翻、预告式废话（“有意思的是”）、替听众总结启发、夸大影响、无意义的比喻。引用当事人原话不算。没有就返回空列表，不要硬找。
每个分数写明理由，低于 5 分必须摘出原句。

输出格式：{{"scores": {{{", ".join(f'"{k}": {{"score": 0, "reason": ""}}' for k in STYLE_DIMENSIONS)}}}, "slop": [{{"quote": "", "why": ""}}]}}

<参考节目>
{reference_text("02")}
</参考节目>

<待评稿>
{script}
</待评稿>""", model="sonnet")


# ── 评分 ─────────────────────────────────────────────────────────────────────

def style_problems(style: dict) -> list[str]:
    problems = [f"文风 {k}={v['score']}: {v['reason']}" for k, v in style["scores"].items() if v["score"] < 4]
    if len(style["slop"]) > 1:
        problems += [f"slop: {s['quote']}" for s in style["slop"]]
    return problems


def verdict(hard: list[str], facts: dict, editorial: dict, style: dict) -> list[str]:
    """返回未达标的原因，空列表表示达标。"""
    problems = [f"硬检查: {p}" for p in hard]
    major = [i for i in facts["issues"] if i["severity"] == "major"]
    minor = [i for i in facts["issues"] if i["severity"] == "minor"]
    problems += [f"事实错误: {i['quote']} | {i['problem']}" for i in major]
    if len(minor) > 3:
        problems += [f"事实不严谨: {i['quote']} | {i['problem']}" for i in minor]
    problems += [f"漏掉 must 话题: {c['topic']}" for c in editorial["coverage"] if c["priority"] == "must" and not c["covered"]]
    unfit = [i for i in editorial["items"] if not i["fit"]]
    if len(unfit) > 1:
        problems += [f"不合定位: {i['item']} | {i['reason']}" for i in unfit]
    problems += [f"选题 {k}={editorial[k]['score']}: {editorial[k]['reason']}" for k in ("depth", "selection") if editorial[k]["score"] < 4]
    return problems + style_problems(style)


def score(run: str, days: list[str]) -> bool:
    require_backend()
    raws = {d: load_raw(run, d) for d in days}

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(gold_topics, days))
        jobs = {}
        for d, raw in raws.items():
            jobs[d] = (
                ex.submit(judge_facts, raw, d),
                ex.submit(judge_editorial, raw, d, previous_raw(run, d)),
                ex.submit(judge_style, tag(raw, "script")),
            )
        passed = 0
        out = OUT / run
        out.mkdir(parents=True, exist_ok=True)
        for d in days:
            facts, editorial, style = (j.result() for j in jobs[d])
            hard = check(raws[d], d)
            problems = verdict(hard, facts, editorial, style)
            passed += not problems
            (out / f"{d}.json").write_text(json.dumps(
                {"problems": problems, "hard": hard, "facts": facts, "editorial": editorial, "style": style},
                ensure_ascii=False, indent=2), encoding="utf-8")
            marks = {k: v["score"] for k, v in style["scores"].items()}
            must = [c["covered"] for c in editorial["coverage"] if c["priority"] == "must"]
            print(f"\n{'PASS' if not problems else 'FAIL'} {d} 文风{marks} slop={len(style['slop'])} "
                  f"depth={editorial['depth']['score']} selection={editorial['selection']['score']} must={sum(must)}/{len(must)} "
                  f"事实 major={sum(i['severity'] == 'major' for i in facts['issues'])} minor={sum(i['severity'] == 'minor' for i in facts['issues'])}")
            for p in problems:
                print("  -", p)
    print(f"\n{passed}/{len(days)} 达标")
    return passed == len(days)


def calibrate() -> None:
    require_backend()
    samples = {f"参考 {n}": reference_text(n) + "\n（节选到此为止，没有收尾不扣分）" for n in ("04", "05", "06")}
    for d in ("2026-05-20", "2026-05-21", "2026-05-24"):
        samples[f"旧稿 {d}"] = (ROOT.parent / f"docs/ai-builders/episodes/{d}/script.md").read_text(encoding="utf-8")
    with ThreadPoolExecutor(WORKERS) as ex:
        for name, style in zip(samples, ex.map(judge_style, samples.values())):
            print(name, {k: v["score"] for k, v in style["scores"].items()}, "slop", len(style["slop"]),
                  "→", "FAIL" if style_problems(style) else "PASS")


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "score", "calibrate"])
    parser.add_argument("--run", default="latest")
    parser.add_argument("--dates", nargs="*", default=DEV)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    if args.command == "check":
        raise SystemExit(0 if check_run(args.run, args.dates) else 1)
    if args.command == "calibrate":
        calibrate()
    else:
        raise SystemExit(0 if score(args.run, args.dates) else 1)
