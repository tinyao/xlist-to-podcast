#!/usr/bin/env python3
"""Rebuild docs/{podcast}/feed.xml, episodes/index.json, and index.html from committed episode files.

Usage:
  python scripts/rebuild_feed.py --podcast ai-builders

Dependencies: feedgen, pyyaml, and the Python standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from feedgen.feed import FeedGenerator

OSS_PUBLIC_BASE = "https://xlist-podcast.oss-cn-beijing.aliyuncs.com"
DEFAULT_SITE_URL = "https://podcast.zao.im"
FEED_EPISODE_LIMIT = 30
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "index.html"


class RebuildError(Exception):
    """Raised when published files cannot be rebuilt."""


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def load_podcast(yaml_path: Path, podcast_id: str) -> dict[str, Any]:
    if not yaml_path.exists():
        raise RebuildError(f"missing {yaml_path}")
    data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    for entry in data.get("podcasts") or []:
        if entry.get("id") == podcast_id:
            if not entry.get("name"):
                raise RebuildError(f"podcast {podcast_id} is missing name")
            return entry
    raise RebuildError(f"podcast id not found in {yaml_path}: {podcast_id}")


def cover_hash(cover_path: Path) -> str:
    if not cover_path.exists():
        raise RebuildError(f"missing cover file: {cover_path}")
    return hashlib.md5(cover_path.read_bytes()).hexdigest()[:8]


def oss_cover_url(podcast_id: str, digest: str) -> str:
    return f"{OSS_PUBLIC_BASE}/{podcast_id}/cover.jpg?v={digest}"


def parse_created_at(value: Any, source: Path) -> datetime:
    if not value:
        raise RebuildError(f"{source}: missing created_at")
    if isinstance(value, datetime):
        created = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            created = datetime.fromisoformat(text)
        except ValueError as exc:
            raise RebuildError(f"{source}: invalid created_at {value!r}") from exc
    if created.tzinfo is None:
        return created.replace(tzinfo=timezone.utc)
    return created.astimezone(timezone.utc)


def load_episode(ep_file: Path) -> dict[str, Any]:
    try:
        data = json.loads(ep_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RebuildError(f"malformed episode.json: {ep_file}: {exc}") from exc
    except OSError as exc:
        raise RebuildError(f"cannot read episode.json: {ep_file}: {exc}") from exc
    if not isinstance(data, dict):
        raise RebuildError(f"malformed episode.json: {ep_file}: expected object")
    if "status" not in data:
        raise RebuildError(f"malformed episode.json: {ep_file}: missing status")
    if "date" not in data:
        raise RebuildError(f"malformed episode.json: {ep_file}: missing date")
    return data


def load_docs_episodes(docs_dir: Path) -> list[dict[str, Any]]:
    ep_root = docs_dir / "episodes"
    if not ep_root.exists():
        return []
    episodes: list[dict[str, Any]] = []
    for ep_file in sorted(ep_root.glob("*/episode.json")):
        data = load_episode(ep_file)
        data["_path"] = ep_file
        data["_created_at"] = parse_created_at(data.get("created_at"), ep_file)
        episodes.append(data)
    episodes.sort(key=lambda ep: str(ep.get("date", "")), reverse=True)
    return episodes


def shownotes_summary(shownotes: str) -> str:
    for line in (shownotes or "").split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        return line
    return ""


def build_episode_index(episodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    index = []
    for ep in episodes:
        if ep.get("status") != "done":
            continue
        index.append({
            "date": ep["date"],
            "title": ep.get("title", ""),
            "summary": shownotes_summary(ep.get("shownotes", "")),
            "audio_duration": ep.get("audio_duration", 0),
            "audio_url": ep.get("audio_url", ""),
            "tweet_count": ep.get("tweet_count", 0),
        })
    return index


def build_feed(podcast: dict[str, Any], episodes: list[dict[str, Any]], site_url: str, cover_url: str) -> bytes:
    podcast_id = podcast["id"]
    feed_url = f"{site_url.rstrip('/')}/{podcast_id}/feed.xml"
    site_link = f"{site_url.rstrip('/')}/{podcast_id}"

    fg = FeedGenerator()
    fg.load_extension("podcast")
    fg.id(feed_url)
    fg.title(podcast["name"])
    fg.description(podcast.get("description") or podcast["name"])
    fg.language(podcast.get("language") or "zh")
    fg.link(href=feed_url, rel="self")
    fg.link(href=site_link, rel="alternate")

    if cover_url:
        fg.image(cover_url)
        fg.podcast.itunes_image(cover_url)

    fg.podcast.itunes_explicit("no")
    fg.podcast.itunes_author(podcast.get("owner_name") or podcast["name"])
    fg.podcast.itunes_type("episodic")
    fg.podcast.itunes_summary(podcast.get("description") or podcast["name"])
    fg.podcast.itunes_category(podcast.get("category") or "Technology")
    if podcast.get("owner_name") or podcast.get("owner_email"):
        fg.podcast.itunes_owner(
            name=podcast.get("owner_name") or podcast["name"],
            email=podcast.get("owner_email") or "",
        )

    for ep in reversed(episodes[:FEED_EPISODE_LIMIT]):
        audio_url = (ep.get("audio_url") or "").strip()
        fe = fg.add_entry()
        fe.id(audio_url)
        fe.title(ep.get("title") or str(ep.get("date")))
        fe.description(ep.get("shownotes") or "")
        published = ep["_created_at"]
        fe.published(published)
        fe.updated(published)
        fe.enclosure(audio_url, str(ep.get("audio_size") or 0), "audio/mpeg")
        fe.podcast.itunes_duration(str(ep.get("audio_duration") or 0))
        fe.podcast.itunes_summary((ep.get("shownotes") or "")[:500])
        fe.podcast.itunes_episode_type("full")

    return fg.rss_str(pretty=True)


def build_index_html(podcast: dict[str, Any], site_url: str, digest: str) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    site = site_url.rstrip("/")
    podcast_id = podcast["id"]
    cover_url = f"{site}/{podcast_id}/cover.jpg?v={digest}"
    feed_url = f"{site}/{podcast_id}/feed.xml"
    links = dict(podcast.get("subscribe_links") or {})
    if podcast.get("subscribe_url") and "spotify" not in links:
        links["spotify"] = podcast["subscribe_url"]
    return (
        template.replace("{{PODCAST_NAME}}", html.escape(podcast["name"]))
        .replace("{{PODCAST_DESCRIPTION}}", html.escape(podcast.get("description") or ""))
        .replace("{{COVER_URL}}", html.escape(cover_url))
        .replace("{{FEED_URL}}", html.escape(feed_url))
        .replace("{{SUBSCRIBE_LINKS}}", json.dumps(links, ensure_ascii=False))
    )


def rebuild_feed(podcast_id: str, repo_root: Path, site_url: str) -> None:
    podcast = load_podcast(repo_root / "podcasts.yaml", podcast_id)
    docs_dir = repo_root / "docs" / podcast_id
    digest = cover_hash(docs_dir / "cover.jpg")
    cover_url = oss_cover_url(podcast_id, digest)

    episodes = load_docs_episodes(docs_dir)
    done_episodes = [ep for ep in episodes if ep.get("status") == "done"]
    missing_audio = [str(ep.get("date")) for ep in done_episodes if not (ep.get("audio_url") or "").strip()]
    if missing_audio:
        raise RebuildError(
            f"done episodes missing audio_url, cannot rebuild feed: {', '.join(missing_audio)}"
        )

    xml_bytes = build_feed(podcast, done_episodes, site_url, cover_url)
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "feed.xml").write_bytes(xml_bytes)

    index = build_episode_index(episodes)
    idx_path = docs_dir / "episodes" / "index.json"
    idx_path.parent.mkdir(parents=True, exist_ok=True)
    idx_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    (docs_dir / "index.html").write_text(build_index_html(podcast, site_url, digest), encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rebuild podcast RSS feed and landing files from docs/")
    parser.add_argument("--podcast", required=True, help="Podcast id, e.g. ai-builders")
    parser.add_argument("--repo-root", default=str(repo_root_from_script()), help=argparse.SUPPRESS)
    parser.add_argument(
        "--site-url",
        default=os.environ.get("SITE_URL") or DEFAULT_SITE_URL,
        help="Public site URL (default: SITE_URL or https://podcast.zao.im)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        rebuild_feed(args.podcast, Path(args.repo_root), args.site_url)
    except RebuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"rebuilt docs/{args.podcast}/feed.xml, episodes/index.json, and index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
