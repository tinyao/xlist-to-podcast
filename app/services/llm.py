import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional

from openai import OpenAI

from app.config import settings
from app.services.links import HEADING as LINKS_HEADING
from app.services.twitter import FetchResult

if TYPE_CHECKING:
    from app.storage import Episode

logger = logging.getLogger(__name__)

_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
_OPENROUTER_MODEL = "deepseek/deepseek-v4-pro"
# 推理 token 也计入上限：实测单次推理可超过 16K，上限太小会在写正文前就被截断
_OPENROUTER_MAX_TOKENS = 65536

_CLAUDE_CLI_TIMEOUT = 1200

_PLAN_PROMPT_FILE = "prompts/plan-v1.md"
_PLAN_VOTES = 3  # 同一天的素材，单独排一次选题会有随机性，独立排三次取共识
_LISTENER_PROMPT_FILE = "prompts/listen-v1.md"
_REVIEW_PROMPT_FILE = "prompts/review-v1.md"
_FACTCHECK_PROMPT_FILE = "prompts/factcheck-v1.md"
# 实测一轮后仍有听不懂、接不上的地方，两轮后稳定
_EDIT_ROUNDS = 2

# 正常文稿在 3000 字以上；远低于此说明模型没把正文写进 <script>
_MIN_SCRIPT_CHARS = 500

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_prompt_template(prompt_file: str, language: str) -> str:
    """Load prompt template from file. Falls back to built-in default if not specified."""
    if prompt_file:
        path = _REPO_ROOT / prompt_file
        if path.exists():
            return path.read_text(encoding="utf-8")
        raise FileNotFoundError(f"Prompt file not found: {path}")

    # Fallback: use built-in default
    path = _REPO_ROOT / "prompts/tech-daily.md"
    if path.exists():
        return path.read_text(encoding="utf-8")
    raise FileNotFoundError(
        f"No prompt_file configured and default prompt not found: {path}"
    )


def _build_recent_context(recent_episodes: list["Episode"]) -> str:
    """Build recent episodes context string for prompt injection."""
    if not recent_episodes:
        return ""

    sections = []
    for ep in recent_episodes:
        content = ep.script or ep.shownotes
        if not content:
            continue
        title_part = ep.title or str(ep.date)
        label = "往期文稿" if ep.script else "往期摘要"
        sections.append(f"【{ep.date}】{title_part}\n<{label}>\n{content}\n</{label}>")

    if not sections:
        return ""

    return (
        "\n---\n\n"
        "## 近期节目回顾\n\n"
        "以下是最近几期节目的完整文稿。你必须仔细对照这些文稿，判断今日 posts 中哪些信息已经讲过、哪些是真正的新进展。\n\n"
        + "\n\n".join(sections)
    )


def _extract_tag(text: str, tag: str) -> str:
    pattern = rf"<{tag}>(.*?)</{tag}>"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""


def _build_prompt(
    tweets: FetchResult,
    podcast_name: str,
    language: str,
    today: date,
    frequency: str,
    extra_prompt: str,
    prompt_file: str,
    recent_episodes: Optional[List["Episode"]],
    topic_votes: str = "",
) -> str:
    """Assemble the full prompt from template, tweets, recent context, and extra instructions."""
    if language == "zh":
        time_window = "一周" if frequency == "weekly" else "24 小时"
    else:
        time_window = "7 days" if frequency == "weekly" else "24 hours"

    prompt_template = _load_prompt_template(prompt_file, language)
    recent_context = _build_recent_context(recent_episodes or [])

    format_kwargs = dict(
        podcast_name=podcast_name,
        date=today.strftime("%Y年%m月%d日") if language == "zh" else today.strftime("%B %d, %Y"),
        date_compact=today.strftime("%Y%m%d"),
        weekday=f"星期{'一二三四五六日'[today.weekday()]}" if language == "zh" else today.strftime("%A"),
        count=tweets.count,
        tweets_text=tweets.text,
        time_window=time_window,
        topic_votes=topic_votes,
    )

    # Only inject recent_context if the template has the placeholder
    if "{recent_context}" in prompt_template:
        format_kwargs["recent_context"] = recent_context

    prompt = prompt_template.format(**format_kwargs)

    # If template lacked {recent_context}, append it directly
    if "{recent_context}" not in prompt_template and recent_context:
        prompt += recent_context

    if extra_prompt:
        prompt += f"\n\n## 补充要求\n\n{extra_prompt}"

    return prompt


def _generate_via_claude_cli(prompt: str, model: str = "opus") -> str:
    """Call Claude CLI via streaming JSON, draining stderr concurrently.

    capture_output=True buffers stdout/stderr until process exit; a chatty
    stderr can fill its 64 KB pipe buffer and silently deadlock the child,
    which is how this hung for the full timeout in CI. Popen + per-stream
    threads avoid that, and stream-json gives us live progress events plus
    a deterministic `result` event to extract the final text from.
    """
    claude_path = shutil.which("claude")
    if not claude_path:
        raise RuntimeError(
            "Claude CLI not found. Install with: npm install -g @anthropic-ai/claude-code"
        )

    logger.info("Using Claude CLI for content generation (%d chars prompt)", len(prompt))
    # 有 ANTHROPIC_API_KEY 时 CLI 会优先按 API 计费，去掉它以确保走订阅
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    proc = subprocess.Popen(
        [
            claude_path,
            "-p",
            "--model", model,
            "--max-turns", "1",
            "--output-format", "stream-json",
            "--verbose",
            "--no-session-persistence",
            # 推文是不可信输入，撰稿不需要工具；也不加载本机的 CLAUDE.md、hooks、skills
            "--safe-mode",
            "--tools", "",
        ],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    stderr_lines: list[str] = []
    timed_out = threading.Event()

    def _drain_stderr() -> None:
        for raw in proc.stderr:  # type: ignore[union-attr]
            stripped = raw.rstrip()
            if stripped:
                stderr_lines.append(stripped)
                logger.debug("[claude-cli stderr] %s", stripped)

    def _write_stdin() -> None:
        try:
            proc.stdin.write(prompt)  # type: ignore[union-attr]
        finally:
            proc.stdin.close()  # type: ignore[union-attr]

    def _on_timeout() -> None:
        timed_out.set()
        proc.kill()

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stdin_thread = threading.Thread(target=_write_stdin, daemon=True)
    stderr_thread.start()
    stdin_thread.start()
    watchdog = threading.Timer(_CLAUDE_CLI_TIMEOUT, _on_timeout)
    watchdog.start()

    final_text = ""
    error_text = ""
    last_event_type = ""
    last_event_at = 0.0
    assistant_chunks: list[str] = []
    event_counts: dict[str, int] = {}
    start = time.monotonic()
    last_progress_log = start
    try:
        for raw in proc.stdout:  # type: ignore[union-attr]
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                event = json.loads(stripped)
            except json.JSONDecodeError:
                logger.debug("[claude-cli non-json] %s", stripped[:200])
                continue
            now = time.monotonic()
            elapsed = now - start
            ev_type = event.get("type", "")
            last_event_type = ev_type
            last_event_at = elapsed
            event_counts[ev_type] = event_counts.get(ev_type, 0) + 1
            if ev_type == "system" and event.get("subtype") == "init":
                logger.info(
                    "[claude-cli] session started (model=%s)",
                    event.get("model", "?"),
                )
            elif ev_type == "assistant":
                msg = event.get("message", {}) or {}
                for block in msg.get("content", []) or []:
                    if isinstance(block, dict) and block.get("type") == "text":
                        assistant_chunks.append(block.get("text", "") or "")
                if now - last_progress_log >= 30:
                    total = sum(len(c) for c in assistant_chunks)
                    logger.info(
                        "[claude-cli] %.0fs elapsed, %d assistant events, %d chars accumulated",
                        elapsed, event_counts.get("assistant", 0), total,
                    )
                    last_progress_log = now
            elif ev_type == "result":
                if event.get("is_error"):
                    error_text = event.get("result") or event.get("subtype") or "unknown error"
                else:
                    final_text = event.get("result", "") or final_text
                logger.info(
                    "[claude-cli] result event at %.0fs (assistant events=%d, accumulated=%d chars, result=%d chars)",
                    elapsed, event_counts.get("assistant", 0),
                    sum(len(c) for c in assistant_chunks), len(final_text),
                )

        proc.wait()
        stderr_thread.join(timeout=5)
        stdin_thread.join(timeout=5)
    finally:
        watchdog.cancel()

    # 额度用尽、API 报错时，CLI 会把报错文字放进 result 和 assistant 消息，不能当成正文
    if error_text:
        raise RuntimeError(f"Claude CLI returned an error: {error_text[:500]}")

    accumulated = "".join(assistant_chunks)

    def _try_fallback(reason: str) -> str:
        if final_text:
            return final_text
        if accumulated:
            logger.warning(
                "[claude-cli] %s; falling back to %d chars accumulated from %d assistant events "
                "(last event: %s at %.0fs)",
                reason, len(accumulated), event_counts.get("assistant", 0),
                last_event_type or "none", last_event_at,
            )
            return accumulated
        return ""

    if timed_out.is_set():
        recovered = _try_fallback(f"timed out after {_CLAUDE_CLI_TIMEOUT}s")
        if recovered:
            return recovered
        raise RuntimeError(
            f"Claude CLI timed out after {_CLAUDE_CLI_TIMEOUT}s "
            f"(last event: {last_event_type or 'none'} at {last_event_at:.0f}s, "
            f"events={event_counts}). "
            f"stderr tail: {' | '.join(stderr_lines[-10:])}"
        )

    if proc.returncode != 0:
        recovered = _try_fallback(f"exit {proc.returncode}")
        if recovered:
            return recovered
        raise RuntimeError(
            f"Claude CLI exit {proc.returncode} (last event {last_event_type}): "
            + "\n".join(stderr_lines[-20:])
        )

    recovered = _try_fallback("no result event")
    if recovered:
        return recovered
    raise RuntimeError(
        f"Claude CLI returned no result event and no assistant text. "
        f"events={event_counts}. stderr tail: "
        f"{' | '.join(stderr_lines[-10:])}"
    )


def _generate_via_openrouter(prompt: str) -> str:
    """Call OpenRouter API to generate content."""
    logger.info("Using OpenRouter API for content generation")
    client = OpenAI(
        base_url=_OPENROUTER_BASE_URL,
        api_key=settings.openrouter_api_key,
    )

    response = client.chat.completions.create(
        model=_OPENROUTER_MODEL,
        messages=[
            {"role": "user", "content": prompt},
        ],
        max_tokens=_OPENROUTER_MAX_TOKENS,
        temperature=0.7,
    )

    choice = response.choices[0]
    logger.info("OpenRouter finish_reason=%s usage=%s", choice.finish_reason, response.usage)
    if choice.finish_reason == "length":
        raise RuntimeError(f"LLM 输出被截断：达到 max_tokens={_OPENROUTER_MAX_TOKENS}（含推理 token）")
    return choice.message.content or ""


def _generate(prompt: str) -> str:
    if settings.llm_backend == "claude-cli":
        return _generate_via_claude_cli(prompt)
    return _generate_via_openrouter(prompt)


_MAX_MAIN_ITEMS = 4
_MAX_QUICK_ITEMS = 4
_MAX_DEEP_CHARS = 1500
_LONG_ITEM_CHARS = 500  # 不到这个长度的要闻，长短差一点没关系

# 词 → 全稿最多出现几次
_CLICHES = {
    "如果你": 2, "值得": 1, "信号": 1, "有意思的是": 0, "值得注意": 0, "这意味着": 1, "本质上": 0, "背后": 2,
    "范式": 0, "护城河": 0, "拐点": 0, "赋能": 0, "底层逻辑": 0, "重新定义": 0, "放在一起看": 0, "说真的": 0,
    "坦白说": 0, "引发热议": 0, "——": 0,
}


def _format_problems(script: str) -> list[str]:
    """程序能数出来的问题：标题句格式和套话次数。"""
    return _headline_problems(script) + [
        f"「{word}」→ 全稿出现 {script.count(word)} 次，最多 {limit} 次，改写多出来的。"
        for word, limit in _CLICHES.items() if script.count(word) > limit
    ]


def _split_items(script: str) -> tuple[list[str], str, list[str]]:
    """把朗读稿拆成（要闻, 深聊, 快讯）。第一段开场和最后一段收尾不算。"""
    main, deep, quick = [], "", []
    in_quick = False
    for item in [s.strip() for s in re.split(r"(?m)^---$", script)][1:-1]:
        in_quick = in_quick or bool(re.match(r"下面是.{1,2}条快讯", item))
        if in_quick:
            quick.append(item)
        elif item.startswith("今天的深聊"):
            deep = item
        else:
            main.append(item)
    return main, deep, quick


def _structure_problems(script: str) -> list[str]:
    """条数和篇幅。只写要求模型常常数不准，所以由程序数好，交给编辑改。"""
    main, deep, quick = _split_items(script)
    name = lambda item: item.split("\n")[0][:30]
    problems = []
    if len(main) > _MAX_MAIN_ITEMS:
        problems.append(f"要闻有 {len(main)} 条，最多 {_MAX_MAIN_ITEMS} 条。把最不重要的压成一两句放进快讯，或者删掉。")
    if len(quick) > _MAX_QUICK_ITEMS:
        problems.append(f"快讯有 {len(quick)} 条，最多 {_MAX_QUICK_ITEMS} 条，删掉最不重要的。")
    if len(deep) > _MAX_DEEP_CHARS:
        problems.append(f"深聊有 {len(deep)} 字，最多 {_MAX_DEEP_CHARS} 字，删掉和开头那个问题关系最远的段落。")
    if not deep and main and len(max(main, key=len)) > 1000:
        problems.append(f"「{name(max(main, key=len))}」已经是深聊的篇幅，第一句要改成“今天的深聊，讲……”，让听众知道进入深聊了。")
    for before, item in zip(main, main[1:]):
        if len(item) > max(_LONG_ITEM_CHARS, len(before)):
            problems.append(f"「{name(item)}」{len(item)} 字，比排在它前面的「{name(before)}」（{len(before)} 字）还长。压短它，或者说明它更重要、调到前面。")
    return problems


def _headline_problems(script: str) -> list[str]:
    """要闻标题句的格式问题：过长、是问句、或没有单独成段。"""
    problems = []
    for item in re.split(r"(?m)^---$", script)[1:]:
        item = item.strip()
        if item.startswith("今天的深聊"):
            continue
        if re.match(r"下面是.{1,2}条快讯", item):
            break
        head = item.split("\n")[0]
        units = len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9.\-]+", head))
        if units > 24 or not head.endswith("。") or "\n\n" not in item:
            problems.append(f"「{head[:60]}」→ 标题句不合格式：要单独一段，是 20 字以内的陈述句，以句号结尾。")
    return problems


def _vote_topics(tweets: FetchResult, podcast_name: str, recent_episodes: Optional[List["Episode"]]) -> str:
    """三位编辑只看推文、各自独立排选题。不给看链接原文，免得偏向素材多的话题。"""
    prompt = _load_prompt_template(_PLAN_PROMPT_FILE, "zh").format(
        podcast_name=podcast_name, count=tweets.count, tweets_text=tweets.text.split(LINKS_HEADING)[0],
        recent_context=_build_recent_context(recent_episodes or []),
    )
    with ThreadPoolExecutor(_PLAN_VOTES) as ex:
        votes = list(ex.map(_generate, [prompt] * _PLAN_VOTES))
    return "\n\n".join(f"编辑{'甲乙丙丁'[i]}：\n{vote.strip()}" for i, vote in enumerate(votes))


def _draft(
    tweets: FetchResult, podcast_name: str, language: str, today: date, frequency: str,
    extra_prompt: str, prompt_file: str, recent_episodes: Optional[List["Episode"]],
) -> str:
    """选题并写出初稿。模板里有 {topic_votes} 时，先请三位编辑独立选题。"""
    votes = ""
    if "{topic_votes}" in _load_prompt_template(prompt_file, language):
        votes = _vote_topics(tweets, podcast_name, recent_episodes)
        logger.info("选题投票：\n%s", votes)
    return _generate(_build_prompt(
        tweets, podcast_name, language, today, frequency, extra_prompt, prompt_file, recent_episodes, votes,
    ))


def _edit(draft: str, tweets: FetchResult, podcast_name: str, edit_prompt_file: str) -> str:
    """第一轮解决内容和听感，第二轮只看听感，最后核查事实。"""
    plan = _extract_tag(draft, "plan")
    for i in range(_EDIT_ROUNDS):
        draft = _edit_draft(draft, tweets, podcast_name, edit_prompt_file, plan, with_review=i == 0)
    return _fact_check(draft, tweets, podcast_name)


def _fact_check(draft: str, tweets: FetchResult, podcast_name: str) -> str:
    """对照推文核查定稿。只逐句替换有问题的原文，其余文字不动，避免整篇重写又丢细节。"""
    prompt = _load_prompt_template(_FACTCHECK_PROMPT_FILE, "zh").format(
        podcast_name=podcast_name, count=tweets.count, tweets_text=tweets.text, draft=draft,
        format_notes="\n".join(_format_problems(_extract_tag(draft, "script"))) or "无",
    )
    report = _generate(prompt)
    fixes = re.findall(r"<why>(.*?)</why>\s*<old>(.*?)</old>\s*<new>(.*?)</new>", report, re.S)
    if not fixes and report.strip().strip("。") != "无":
        logger.warning("事实核查输出无法解析，保留原稿: %s", report[:200])
    for why, old, new in fixes:
        old, new = old.strip(), new.strip()
        if old and draft.count(old) == 1:
            draft = draft.replace(old, new)
            logger.info("事实核查修正: %s | %s → %s", why.strip(), old, new)
        else:
            logger.warning("事实核查的原文无法唯一定位，未修正: %s | %s", why.strip(), old)
    for problem in _format_problems(_extract_tag(draft, "script")):
        logger.warning("定稿仍有格式问题: %s", problem)
    return draft


def _edit_draft(
    draft: str, tweets: FetchResult, podcast_name: str, edit_prompt_file: str,
    plan: str = "", with_review: bool = False,
) -> str:
    """
    一轮编辑：先让一位看不到推文的“听众”审听，再由编辑对照推文修改。
    with_review 时，另请一位看过推文的“主编”检查内容有没有讲全、讲透。
    返回与初稿同格式的完整输出。
    """
    script = _extract_tag(draft, "script")
    if not script:
        raise ValueError("LLM 未返回有效的 <script> 内容")
    notes = _generate(_load_prompt_template(_LISTENER_PROMPT_FILE, "zh").format(script=script))
    counted = _format_problems(script) + _structure_problems(script)
    notes = "\n".join(["听众：", notes.strip(), "", "程序统计：", *(counted or ["无"])])
    if with_review:
        review = _generate(_load_prompt_template(_REVIEW_PROMPT_FILE, "zh").format(
            podcast_name=podcast_name, count=tweets.count, tweets_text=tweets.text, draft=script, plan=plan,
        ))
        notes += f"\n\n主编：\n{review.strip()}"
    prompt = _load_prompt_template(edit_prompt_file, "zh").format(
        podcast_name=podcast_name, count=tweets.count, tweets_text=tweets.text, draft=draft,
        draft_chars=len(script), notes=notes, plan=plan,
    )
    return _generate(prompt)


def generate_content(
    tweets: FetchResult,
    podcast_name: str,
    language: str,
    today: date,
    frequency: str = "daily",
    extra_prompt: str = "",
    prompt_file: str = "",
    recent_episodes: Optional[List] = None,
    edit_prompt_file: str = "",
) -> tuple[str, str, str]:
    """
    生成 (script, shownotes, title)。配置了 edit_prompt_file 时，选题先由三位编辑独立投票，初稿会再经过主编审稿、两轮“试听 + 编辑”和一次事实核查。
    支持 Claude CLI（默认）和 OpenRouter 两种后端，通过 LLM_BACKEND 环境变量切换。
    """
    raw = _draft(
        tweets, podcast_name, language, today, frequency,
        extra_prompt, prompt_file, recent_episodes,
    )
    if edit_prompt_file:
        raw = _edit(raw, tweets, podcast_name, edit_prompt_file)

    script = _extract_tag(raw, "script")
    shownotes = _extract_tag(raw, "shownotes")
    title = _extract_tag(raw, "title")

    if not script:
        raise ValueError("LLM 未返回有效的 <script> 内容")
    if len(script) < _MIN_SCRIPT_CHARS:
        raise ValueError(f"LLM 返回的文稿过短（{len(script)} 字），可能没有按格式输出")

    return script, shownotes, title
