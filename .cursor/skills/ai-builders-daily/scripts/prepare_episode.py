#!/usr/bin/env python3
"""Create and validate docs/ai-builders/episodes/{date}/episode.json."""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

PODCAST_ID = "ai-builders"
OSS_PUBLIC_BASE = "https://xlist-podcast.oss-cn-beijing.aliyuncs.com"
REQUIRED_FILES = ("posts.md", "script.md", "shownotes.md")
REQUIRED_JSON_FIELDS = (
    "id",
    "podcast_id",
    "date",
    "title",
    "script",
    "shownotes",
    "audio_path",
    "audio_duration",
    "audio_size",
    "tweet_count",
    "status",
    "created_at",
    "audio_url",
)


class PrepareError(Exception):
    pass


def episode_dir(repo_root: Path, date: str, podcast_id: str = PODCAST_ID) -> Path:
    return repo_root / "docs" / podcast_id / "episodes" / date


def require_files(ep_dir: Path) -> None:
    missing = [name for name in REQUIRED_FILES if not (ep_dir / name).exists()]
    if missing:
        raise PrepareError(f"{ep_dir}: missing required files: {', '.join(missing)}")


def prepare_episode(
    *,
    repo_root: Path,
    date: str,
    title: str,
    audio_duration: int,
    audio_size: int,
    tweet_count: int,
    podcast_id: str = PODCAST_ID,
) -> dict:
    ep_dir = episode_dir(repo_root, date, podcast_id)
    if not ep_dir.exists():
        raise PrepareError(f"missing episode directory: {ep_dir}")
    require_files(ep_dir)
    script = (ep_dir / "script.md").read_text(encoding="utf-8")
    shownotes = (ep_dir / "shownotes.md").read_text(encoding="utf-8")
    payload = {
        "id": str(uuid.uuid4()),
        "podcast_id": podcast_id,
        "date": date,
        "title": title,
        "script": script,
        "shownotes": shownotes,
        "audio_path": f"{podcast_id}/episodes/{date}/audio.mp3",
        "audio_duration": int(audio_duration),
        "audio_size": int(audio_size),
        "tweet_count": int(tweet_count),
        "status": "done",
        "error_msg": "",
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "audio_url": f"{OSS_PUBLIC_BASE}/{podcast_id}/episodes/{date}/audio.mp3",
    }
    (ep_dir / "episode.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    validate_episode(repo_root, date, podcast_id)
    return payload


def validate_episode(repo_root: Path, date: str, podcast_id: str = PODCAST_ID) -> dict:
    ep_dir = episode_dir(repo_root, date, podcast_id)
    require_files(ep_dir)
    json_path = ep_dir / "episode.json"
    if not json_path.exists():
        raise PrepareError(f"missing {json_path}")
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PrepareError(f"malformed episode.json: {json_path}: {exc}") from exc
    missing = [field for field in REQUIRED_JSON_FIELDS if field not in data]
    if missing:
        raise PrepareError(f"{json_path}: missing fields: {', '.join(missing)}")
    if data.get("status") != "done":
        raise PrepareError(f"{json_path}: status must be done")
    expected_url = f"{OSS_PUBLIC_BASE}/{podcast_id}/episodes/{date}/audio.mp3"
    if data.get("audio_url") != expected_url:
        raise PrepareError(f"{json_path}: audio_url must be {expected_url}")
    if data.get("date") != date:
        raise PrepareError(f"{json_path}: date mismatch")
    script = (ep_dir / "script.md").read_text(encoding="utf-8")
    shownotes = (ep_dir / "shownotes.md").read_text(encoding="utf-8")
    if data.get("script") != script:
        raise PrepareError(f"{json_path}: script does not match script.md")
    if data.get("shownotes") != shownotes:
        raise PrepareError(f"{json_path}: shownotes does not match shownotes.md")
    return data


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Write or validate an AI Builders Daily episode.json")
    parser.add_argument("--date", required=True, help="Episode date YYYY-MM-DD in Beijing time")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--title")
    parser.add_argument("--audio-duration", type=int)
    parser.add_argument("--audio-size", type=int)
    parser.add_argument("--tweet-count", type=int, default=0)
    parser.add_argument("--validate-only", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.repo_root)
    try:
        if args.validate_only:
            validate_episode(root, args.date)
            print(f"validated docs/{PODCAST_ID}/episodes/{args.date}/episode.json")
            return 0
        if not args.title or args.audio_duration is None or args.audio_size is None:
            raise PrepareError("--title, --audio-duration, and --audio-size are required unless --validate-only")
        prepare_episode(
            repo_root=root,
            date=args.date,
            title=args.title,
            audio_duration=args.audio_duration,
            audio_size=args.audio_size,
            tweet_count=args.tweet_count,
        )
        print(f"wrote docs/{PODCAST_ID}/episodes/{args.date}/episode.json")
        return 0
    except PrepareError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
