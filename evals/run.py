"""
文稿评测：用固定素材生成文稿，再用硬检查 + LLM 评审打分。

  python -m evals.run gen   --run v1 [--dates 2026-12-18 ...]   # 生成文稿
  python -m evals.run score --run v1 [--dates ...]              # 评分
  python -m evals.run calibrate                                 # 校准文风评审：旧稿应不及格，参考节目应及格

结果写入 data/evals/{run}/。达标标准见 verdict()。
"""
import argparse
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from app.services import links, llm
from app.services.twitter import FetchResult
from app.storage import Episode

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "cases"
OUT = ROOT.parent / "data/evals"
REFERENCE_DIR = ROOT.parent / "references/声动早咖啡"
SHOW = "AI Builders Daily"
DEV = ["2026-11-30", "2026-12-18", "2026-12-20", "2026-12-21", "2026-12-23"]
WORKERS = 5

AUDIENCE = """听众是想和 AI 一线保持同步的从业者：工程师、产品经理、创业者。他们关心 AI builders 在做什么、怎么做、学到了什么，不关心网红自媒体。
节目挑三类内容：
- news：圈内热议的新闻
- product：有趣或值得关注的产品、功能发布
- insight：有趣或值得关注的观点、洞察、一线实践"""


# ── 素材 ─────────────────────────────────────────────────────────────────────

def posts(day: str) -> str:
    return (CASES / f"{day}.md").read_text(encoding="utf-8")


def material(day: str) -> str:
    """推文 + 链接原文。原文只缓存在本地，保证各轮用同一份，也不把别人的文章提交进仓库。"""
    path = OUT / "articles" / f"{day}.md"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(links.fetch_articles(posts(day)), encoding="utf-8")
    articles = path.read_text(encoding="utf-8")
    return f"{posts(day)}\n\n{links.HEADING}\n\n{articles}" if articles else posts(day)


def tag(raw: str, name: str) -> str:
    return llm._extract_tag(raw, name)


def ask_json(prompt: str, model: str = "opus") -> dict:
    raw = llm._generate_via_claude_cli(prompt + "\n\n只输出一个 JSON 对象，不要代码块，不要其他文字。", model=model)
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1], strict=False)


def reference_text(prefix: str, limit: int = 5000) -> str:
    """参考节目开头到新闻段落，去掉时间戳，在句号处截断。"""
    path = next(REFERENCE_DIR.glob(f"{prefix}-*.md"))
    lines = re.findall(r"^\[[\d:]+\] - [^:]+: (.*)$", path.read_text(encoding="utf-8"), re.M)
    text = "".join(lines)[:limit]
    return text[:text.rindex("。") + 1]


# ── 生成 ─────────────────────────────────────────────────────────────────────

def generate(run: str, days: list[str], prompt_file: str, edit_prompt_file: str) -> None:
    out = OUT / run
    out.mkdir(parents=True, exist_ok=True)

    def one(day: str, previous: str = "") -> str:
        text = material(day)
        recent = []
        if previous:
            prev_day = date.fromisoformat(day) - timedelta(days=1)
            recent = [Episode(podcast_id="eval", date=prev_day, title=tag(previous, "title"), script=tag(previous, "script"))]
        count = len(re.findall(r"^\[tweet \d+\]", text, re.M))
        raw = llm._draft(FetchResult(count, text), SHOW, "zh", date.fromisoformat(day), "daily", "", prompt_file, recent)
        if edit_prompt_file:
            (out / f"{day}.draft.txt").write_text(raw, encoding="utf-8")
            raw = llm._edit(raw, FetchResult(count, text), SHOW, edit_prompt_file)
        (out / f"{day}.txt").write_text(raw, encoding="utf-8")
        print("generated", day, len(tag(raw, "script")), tag(raw, "title"), flush=True)
        return raw

    def chain(group: list[str]) -> None:
        previous = ""
        for day in group:
            previous = one(day, previous)

    # 连续日期串行生成，把前一天的稿子当作往期文稿，以检验是否重复
    groups: list[list[str]] = []
    for day in sorted(days):
        if groups and date.fromisoformat(day) - date.fromisoformat(groups[-1][-1]) == timedelta(days=1):
            groups[-1].append(day)
        else:
            groups.append([day])
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(chain, groups))


def spoken_units(text: str) -> int:
    """念起来的长度：一个汉字算 1，一个英文单词或数字算 1。"""
    return len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9.\-]+", text))


# ── 硬检查 ───────────────────────────────────────────────────────────────────

def check(raw: str, day: str) -> list[str]:
    """返回硬性问题列表，空列表表示通过。"""
    script, notes, title = (tag(raw, n) for n in ("script", "shownotes", "title"))
    source = material(day)
    items = [s.strip() for s in re.split(r"(?m)^---$", script) if s.strip()]
    problems = []

    if not 2500 <= len(script) <= 5000:
        problems.append(f"篇幅 {len(script)} 字")
    if not script.startswith("嗨，各位。\n早上好。\n今天是 "):
        problems.append("开场不符")
    if not script.endswith(f"好了，这就是今天的 {SHOW}。感谢收听，我们明天早上见，拜拜。"):
        problems.append("告别语不符")
    if re.search(r"<(script|shownotes|title)>", re.sub(r"<(script|shownotes|title)>.*?</\1>", "", raw, flags=re.S)):
        problems.append("标签不完整")
    if not title.startswith(day.replace("-", "")) or spoken_units(title.partition("-")[2]) > 30:
        problems.append(f"标题不符: {title}")

    quick = next((i for i, s in enumerate(items) if re.match(r"下面是.{1,2}条快讯", s)), len(items) - 1)
    main = [s for s in items[1:quick] if not s.startswith("今天的深聊")]
    if not 3 <= len(main) <= 6:
        problems.append(f"要闻 {len(main)} 条")
    for s in main:
        head = s.split("\n")[0]
        if spoken_units(head) < 5:
            problems.append(f"标题句过短: {head}")

    problems += llm._format_problems(script)

    if n := len(re.findall(r"不是[^。？！\n]{1,25}[，。]?\s*而是", script)):
        if n > 1:
            problems.append(f"「不是…而是…」{n} 次")
    if m := re.search(r"https?://|@\w|[（(]|[*#]", script):
        problems.append(f"不适合朗读的符号: {m[0]}")
    for p in script.split("\n\n"):
        if len(p) > 260:
            problems.append(f"段落过长 {len(p)} 字: {p[:20]}")

    own = {i: a.lower() for i, a in re.findall(r"^id: (\d+)\nauthor: .*\(@(\w+)\)", source, re.M)}
    for url in re.findall(r"\]\((https?://[^)]+)\)", notes):
        m = re.search(r"(?:x|twitter)\.com/(\w+)/status/(\d+)", url)
        if url not in source and not (m and own.get(m[2]) == m[1].lower()):
            problems.append(f"链接无出处: {url}")
    return problems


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
{material(day)}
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
    # 生成时会带上前一天的稿子、要求不重复，评审也必须知道前一天讲过什么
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
    out = OUT / run
    raws = {d: (out / f"{d}.txt").read_text(encoding="utf-8") for d in days}

    def previous(day: str) -> str:
        path = out / f"{date.fromisoformat(day) - timedelta(days=1)}.txt"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(gold_topics, days))
        jobs = {}
        for d, raw in raws.items():
            jobs[d] = (ex.submit(judge_facts, raw, d), ex.submit(judge_editorial, raw, d, previous(d)), ex.submit(judge_style, tag(raw, "script")))
        passed = 0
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
    parser.add_argument("command", choices=["gen", "score", "calibrate"])
    parser.add_argument("--run", default="latest")
    parser.add_argument("--dates", nargs="*", default=DEV)
    parser.add_argument("--prompt", default="prompts/tech-daily-v5.md")
    parser.add_argument("--edit-prompt", default="prompts/edit-v1.md")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    llm.logger.setLevel(logging.INFO)  # 显示事实核查改了什么
    if args.command == "gen":
        generate(args.run, args.dates, args.prompt, args.edit_prompt)
    elif args.command == "calibrate":
        calibrate()
    else:
        raise SystemExit(0 if score(args.run, args.dates) else 1)
