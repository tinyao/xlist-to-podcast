#!/usr/bin/env python3
"""Validate docs/ai-builders publish-station files."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
PODCAST_ID = "ai-builders"
DOCS = REPO_ROOT / "docs" / PODCAST_ID


class ValidateError(Exception):
    pass


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidateError(f"malformed JSON: {path}: {exc}") from exc


def validate() -> None:
    feed_path = DOCS / "feed.xml"
    index_path = DOCS / "episodes" / "index.json"
    cover_path = DOCS / "cover.jpg"
    if not feed_path.exists():
        raise ValidateError(f"missing {feed_path}")
    if not index_path.exists():
        raise ValidateError(f"missing {index_path}")
    if not cover_path.exists():
        raise ValidateError(f"missing {cover_path}")

    try:
        feed = ET.parse(feed_path).getroot()
    except ET.ParseError as exc:
        raise ValidateError(f"malformed feed.xml: {exc}") from exc

    items = feed.findall("./channel/item")
    if len(items) > 30:
        raise ValidateError(f"feed.xml has {len(items)} items; expected at most 30")

    index = load_json(index_path)
    if not isinstance(index, list):
        raise ValidateError("episodes/index.json must be a list")

    indexed_dates = []
    for entry in index:
        date = entry.get("date")
        if not date:
            raise ValidateError("index entry missing date")
        indexed_dates.append(date)
        ep_path = DOCS / "episodes" / date / "episode.json"
        if not ep_path.exists():
            raise ValidateError(f"index date {date} has no episode.json")
        episode = load_json(ep_path)
        if episode.get("status") != "done":
            raise ValidateError(f"{ep_path} is indexed but status is {episode.get('status')!r}")
        if episode.get("date") != date:
            raise ValidateError(f"{ep_path} date mismatch")
        if episode.get("audio_url") != entry.get("audio_url"):
            raise ValidateError(f"{date}: index audio_url does not match episode.json")
        if episode.get("title") != entry.get("title"):
            raise ValidateError(f"{date}: index title does not match episode.json")

    if indexed_dates != sorted(indexed_dates, reverse=True):
        raise ValidateError("episodes/index.json is not sorted by date descending")

    feed_guids = []
    for item in items:
        guid = item.findtext("guid")
        enclosure = item.find("enclosure")
        if not guid:
            raise ValidateError("feed item missing guid")
        if enclosure is None or enclosure.get("url") != guid:
            raise ValidateError(f"feed guid must equal enclosure url / audio_url: {guid}")
        feed_guids.append(guid)

    expected_guids = [entry["audio_url"] for entry in index[:30]]
    if feed_guids != expected_guids:
        raise ValidateError("feed.xml items do not match the latest 30 indexed episodes")

    done_dates = []
    for ep_file in sorted((DOCS / "episodes").glob("*/episode.json")):
        episode = load_json(ep_file)
        if episode.get("status") == "done":
            done_dates.append(episode.get("date") or ep_file.parent.name)
    if sorted(done_dates, reverse=True) != indexed_dates:
        raise ValidateError("index.json does not list every done episode")


def main() -> int:
    try:
        validate()
    except ValidateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("docs/ai-builders publish files are consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
