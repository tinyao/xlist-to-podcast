import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "rebuild_feed.py"


def _write_yaml(path: Path, podcasts: list[dict]) -> None:
    import yaml

    path.write_text(yaml.safe_dump({"podcasts": podcasts}, allow_unicode=True), encoding="utf-8")


def _yaml_entry(podcast_id: str, **kw) -> dict:
    entry = {
        "id": podcast_id,
        "name": podcast_id,
        "description": "Desc",
        "language": "zh",
        "owner_name": "Owner",
        "owner_email": "owner@example.com",
        "category": "Technology",
        "subscribe_links": {"spotify": "https://open.spotify.com/show/x"},
    }
    entry.update(kw)
    return entry


def _episode_payload(podcast_id: str, day: date, *, status: str = "done", title: str = "", audio_url: str = "") -> dict:
    created = datetime(day.year, day.month, day.day, 12, 0, 0)
    return {
        "id": f"{podcast_id}-{day.isoformat()}",
        "podcast_id": podcast_id,
        "date": day.isoformat(),
        "title": title or f"{day.isoformat()} title",
        "script": "script",
        "shownotes": "## 今日摘要\n第一段摘要文字。\n",
        "audio_path": f"{podcast_id}/episodes/{day}/audio.mp3",
        "audio_duration": 120,
        "audio_size": 12345,
        "tweet_count": 4,
        "status": status,
        "error_msg": "",
        "created_at": created.isoformat(),
        "audio_url": audio_url if audio_url != "" else (
            "" if status != "done" else f"https://cdn.test/{podcast_id}/episodes/{day}/audio.mp3"
        ),
    }


def _run_rebuild(root: Path, podcast_id: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["SITE_URL"] = "https://x.test"
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--podcast", podcast_id, "--repo-root", str(root)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


class RebuildFeedCliTest(unittest.TestCase):
    def test_requires_podcast_flag(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--podcast", result.stderr + result.stdout)

    def test_does_not_import_legacy_pipeline(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("import app", source)
        self.assertNotIn("from app", source)
        self.assertNotIn("import generate", source)
        self.assertNotIn("from generate", source)


class RebuildFeedTest(unittest.TestCase):
    def test_rebuilds_feed_and_index_from_docs_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("p", name="P", description="Desc")])
            docs = root / "docs" / "p"
            episodes_dir = docs / "episodes"
            cover = docs / "cover.jpg"
            cover.parent.mkdir(parents=True)
            cover.write_bytes(b"cover-bytes")
            start = date(2026, 11, 1)
            done_days = [start + timedelta(days=i) for i in range(32)]  # 32 done → feed cap 30
            for day in done_days:
                ep_dir = episodes_dir / str(day)
                ep_dir.mkdir(parents=True)
                (ep_dir / "episode.json").write_text(
                    json.dumps(_episode_payload("p", day), ensure_ascii=False),
                    encoding="utf-8",
                )
            failed_day = date(2026, 10, 31)
            failed_dir = episodes_dir / str(failed_day)
            failed_dir.mkdir(parents=True)
            (failed_dir / "episode.json").write_text(
                json.dumps(_episode_payload("p", failed_day, status="failed"), ensure_ascii=False),
                encoding="utf-8",
            )

            result = _run_rebuild(root, "p")
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

            newest = done_days[-1]
            oldest_in_feed = done_days[2]
            dropped = done_days[0]
            feed = (docs / "feed.xml").read_text(encoding="utf-8")
            self.assertIn("<title>P</title>", feed)
            self.assertIn(f"https://cdn.test/p/episodes/{newest}/audio.mp3", feed)
            self.assertIn('length="12345"', feed)
            self.assertIn('type="audio/mpeg"', feed)
            self.assertNotIn(str(failed_day), feed)
            self.assertEqual(feed.count("<item>"), 30)
            self.assertIn(f"{newest.isoformat()} title", feed)
            self.assertIn(f"{oldest_in_feed.isoformat()} title", feed)
            self.assertNotIn(f"{dropped.isoformat()} title", feed)

            tree = ET.fromstring(feed)
            guid = tree.find("./channel/item/guid")
            self.assertIsNotNone(guid)
            self.assertEqual(guid.text, f"https://cdn.test/p/episodes/{newest}/audio.mp3")
            self.assertEqual(guid.get("isPermaLink"), "false")

            pub = tree.find("./channel/item/pubDate").text
            expected = datetime(newest.year, newest.month, newest.day, 12, 0, 0, tzinfo=timezone.utc)
            parsed = datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %z")
            self.assertEqual(parsed, expected)

            index = json.loads((episodes_dir / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index), 32)
            self.assertEqual(index[0]["date"], newest.isoformat())
            self.assertEqual(index[0]["audio_url"], f"https://cdn.test/p/episodes/{newest}/audio.mp3")
            self.assertEqual(index[0]["summary"], "第一段摘要文字。")
            html = (docs / "index.html").read_text(encoding="utf-8")
            self.assertIn("https://x.test/p/cover.jpg", html)
            self.assertTrue((docs / "index.html").exists())
            self.assertEqual(cover.read_bytes(), b"cover-bytes")

    def test_rebuild_rejects_done_episode_without_audio_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("p", name="P")])
            docs = root / "docs" / "p"
            ep_dir = docs / "episodes" / "2026-12-01"
            ep_dir.mkdir(parents=True)
            (docs / "cover.jpg").write_bytes(b"cover")
            payload = _episode_payload("p", date(2026, 12, 1), audio_url="")
            payload["audio_url"] = ""
            (ep_dir / "episode.json").write_text(json.dumps(payload), encoding="utf-8")

            result = _run_rebuild(root, "p")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((docs / "feed.xml").exists())

    def test_malformed_episode_json_fails_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("p", name="P")])
            docs = root / "docs" / "p"
            ep_dir = docs / "episodes" / "2026-12-01"
            ep_dir.mkdir(parents=True)
            (docs / "cover.jpg").write_bytes(b"cover")
            (ep_dir / "episode.json").write_text("{not-json", encoding="utf-8")

            result = _run_rebuild(root, "p")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("episode.json", result.stderr + result.stdout)
            self.assertFalse((docs / "feed.xml").exists())

    def test_cover_url_uses_docs_cover_md5_and_oss_convention(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("ai-builders", name="AI Builders Daily")])
            docs = root / "docs" / "ai-builders"
            ep_dir = docs / "episodes" / "2026-12-01"
            ep_dir.mkdir(parents=True)
            cover_bytes = b"unique-cover"
            (docs / "cover.jpg").write_bytes(cover_bytes)
            (ep_dir / "episode.json").write_text(
                json.dumps(_episode_payload("ai-builders", date(2026, 12, 1)), ensure_ascii=False),
                encoding="utf-8",
            )
            covers_dir = root / "covers"
            covers_dir.mkdir()
            (covers_dir / "ai-daily.jpg").write_bytes(b"legacy-cover-should-be-ignored")

            result = _run_rebuild(root, "ai-builders")
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            import hashlib

            digest = hashlib.md5(cover_bytes).hexdigest()[:8]
            feed = (docs / "feed.xml").read_text(encoding="utf-8")
            self.assertIn(
                f"https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/cover.jpg?v={digest}",
                feed,
            )
            html = (docs / "index.html").read_text(encoding="utf-8")
            self.assertIn(f"https://x.test/ai-builders/cover.jpg?v={digest}", html)
            self.assertEqual((docs / "cover.jpg").read_bytes(), cover_bytes)


class RebuildFeedLiveDocsTest(unittest.TestCase):
    def test_ai_builders_rebuild_matches_published_docs_except_last_build_date(self):
        import re
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy2(REPO_ROOT / "podcasts.yaml", root / "podcasts.yaml")
            shutil.copytree(REPO_ROOT / "docs" / "ai-builders", root / "docs" / "ai-builders")
            before_feed = (root / "docs/ai-builders/feed.xml").read_text(encoding="utf-8")
            before_index = (root / "docs/ai-builders/episodes/index.json").read_text(encoding="utf-8")
            before_html = (root / "docs/ai-builders/index.html").read_text(encoding="utf-8")
            before_cover = (root / "docs/ai-builders/cover.jpg").read_bytes()

            result = _run_rebuild(root, "ai-builders", extra_env={"SITE_URL": "https://podcast.zao.im"})
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

            after_feed = (root / "docs/ai-builders/feed.xml").read_text(encoding="utf-8")
            after_index = (root / "docs/ai-builders/episodes/index.json").read_text(encoding="utf-8")
            after_html = (root / "docs/ai-builders/index.html").read_text(encoding="utf-8")
            after_cover = (root / "docs/ai-builders/cover.jpg").read_bytes()

            def strip_build(text: str) -> str:
                return re.sub(
                    r"<lastBuildDate>.*?</lastBuildDate>",
                    "<lastBuildDate>STRIPPED</lastBuildDate>",
                    text,
                )

            self.assertEqual(strip_build(before_feed), strip_build(after_feed))
            self.assertEqual(before_index, after_index)
            self.assertEqual(before_html, after_html)
            self.assertEqual(before_cover, after_cover)
            self.assertEqual(after_feed.count("<item>"), 30)
            guid = ET.fromstring(after_feed).find("./channel/item/guid")
            self.assertEqual(
                guid.text,
                "https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/2026-12-27/audio.mp3",
            )


if __name__ == "__main__":
    unittest.main()
