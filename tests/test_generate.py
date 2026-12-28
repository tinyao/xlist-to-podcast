import json
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import generate
from app.storage import Episode, Podcast

DAY = date(2026, 12, 28)  # 周一


def _podcast(**kw) -> Podcast:
    return Podcast(id="p", name="P", twitter_list_id="1", twitter_list_url="u", **{"publish_hour": 7, **kw})


def _at(hour: int, day: int = 28) -> datetime:
    return datetime(2026, 12, day, hour, 30, tzinfo=generate.SHANGHAI_TZ)


class IsDueTest(unittest.TestCase):
    def test_daily_catches_up_after_publish_hour(self):
        self.assertFalse(generate.is_due(_podcast(), _at(6)))
        self.assertTrue(generate.is_due(_podcast(), _at(7)))
        self.assertTrue(generate.is_due(_podcast(), _at(15)))

    def test_weekly_only_on_publish_day(self):
        weekly = _podcast(frequency="weekly", publish_day=0)
        self.assertTrue(generate.is_due(weekly, _at(15)))
        self.assertFalse(generate.is_due(weekly, _at(15, day=29)))


class PendingBranchTest(unittest.TestCase):
    def test_finds_episode_waiting_in_unmerged_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)

            def git(*args):
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                    cwd=repo, check=True, capture_output=True,
                )

            git("init", "-q")
            ep = repo / "docs/p/episodes" / str(DAY) / "episode.json"
            ep.parent.mkdir(parents=True)
            ep.write_text("{}")
            git("add", ".")
            git("commit", "-qm", "x")
            git("update-ref", "refs/remotes/origin/episode/x", "HEAD")
            with mock.patch.object(generate, "REPO_ROOT", repo):
                self.assertTrue(generate.has_pending_episode("p", DAY))
                self.assertFalse(generate.has_pending_episode("p", date(2026, 12, 29)))
                self.assertFalse(generate.has_pending_episode("other", DAY))


class MainTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, results, pending=False, **kw):
        podcasts = [_podcast(), _podcast().model_copy(update={"id": "q", "name": "Q"})]
        gen = mock.AsyncMock(side_effect=results)
        with mock.patch.multiple(
            generate,
            load_podcasts_from_yaml=lambda: podcasts,
            bootstrap_podcast=mock.Mock(),
            inject_episode_urls=mock.Mock(),
            write_site_files=mock.Mock(),
            is_due=lambda *_: True,
            has_pending_episode=lambda *_: pending,
            generate_episode=gen,
        ):
            try:
                await generate.main(**kw)
                code = 0
            except SystemExit as e:
                code = e.code
            return code, gen.await_count, generate.write_site_files.call_count

    async def test_failure_exits_nonzero_but_other_podcasts_still_publish(self):
        self.assertEqual(await self._run([False, True]), (1, 2, 1))

    async def test_success_exits_zero(self):
        self.assertEqual(await self._run([True, True]), (0, 2, 1))

    async def test_pending_episode_is_not_generated_again(self):
        self.assertEqual(await self._run([True, True], pending=True), (0, 0, 1))

    async def test_force_ignores_pending(self):
        self.assertEqual(await self._run([True, True], pending=True, force=True), (0, 2, 1))


class WriteSiteFilesTest(unittest.TestCase):
    def test_failed_episode_is_not_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            static = root / "static"
            for d, status in ((DAY, "failed"), (date(2026, 12, 27), "done")):
                ep_dir = static / "p/episodes" / str(d)
                ep_dir.mkdir(parents=True)
                (ep_dir / "posts.md").write_text("x")
                (ep_dir / "episode.json").write_text(Episode(podcast_id="p", date=d, status=status).model_dump_json())
            with mock.patch.multiple(generate, REPO_ROOT=root, STATIC_DIR=static), \
                    mock.patch.object(generate.settings, "site_url", "https://x.test"):
                generate.write_site_files([_podcast()])
            docs = root / "docs/p/episodes"
            self.assertFalse((docs / str(DAY)).exists())
            self.assertTrue((docs / "2026-12-27/posts.md").exists())
            self.assertEqual([e["date"] for e in json.loads((docs / "index.json").read_text())], ["2026-12-27"])


def _write_yaml(path: Path, podcasts: list[dict]) -> None:
    import yaml
    path.write_text(yaml.safe_dump({"podcasts": podcasts}, allow_unicode=True), encoding="utf-8")


def _yaml_entry(podcast_id: str, **kw) -> dict:
    entry = {
        "id": podcast_id,
        "name": podcast_id,
        "twitter_list_url": "https://x.com/i/lists/1",
        "twitter_list_id": "1",
        "publish_hour": 7,
    }
    entry.update(kw)
    return entry


class ExternalPodcastSkipTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, podcasts, **kw):
        gen = mock.AsyncMock(return_value=True)
        with mock.patch.multiple(
            generate,
            load_podcasts_from_yaml=lambda: podcasts,
            bootstrap_podcast=mock.Mock(),
            inject_episode_urls=mock.Mock(),
            write_site_files=mock.Mock(),
            is_due=lambda *_: True,
            has_pending_episode=lambda *_: False,
            generate_episode=gen,
        ):
            try:
                await generate.main(**kw)
                code = 0
            except SystemExit as e:
                code = e.code
            generated_ids = [call.args[0] for call in gen.await_args_list]
            published = generate.write_site_files.call_args.args[0] if generate.write_site_files.call_args else []
            return code, generated_ids, [p.id for p in published]

    async def test_normal_run_skips_external_and_generates_the_rest(self):
        podcasts = [
            _podcast(external=True).model_copy(update={"id": "ext", "name": "Ext"}),
            _podcast().model_copy(update={"id": "ci", "name": "CI"}),
        ]
        code, generated_ids, published_ids = await self._run(podcasts)
        self.assertEqual(code, 0)
        self.assertEqual(generated_ids, ["ci"])
        self.assertEqual(published_ids, ["ci"])

    async def test_targeted_run_still_generates_external_podcast(self):
        podcasts = [
            _podcast(external=True).model_copy(update={"id": "ext", "name": "Ext"}),
            _podcast().model_copy(update={"id": "ci", "name": "CI"}),
        ]
        code, generated_ids, published_ids = await self._run(podcasts, podcast_id="ext")
        self.assertEqual(code, 0)
        self.assertEqual(generated_ids, ["ext"])
        self.assertEqual(published_ids, ["ext"])

    def test_yaml_external_flag_is_loaded_and_defaults_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path = Path(tmp) / "podcasts.yaml"
            _write_yaml(yaml_path, [
                _yaml_entry("ai-builders", external=True, name="AI Builders Daily"),
                _yaml_entry("panzi-weekly", name="Panzi Weekly"),
            ])
            with mock.patch.object(generate, "YAML_PATH", yaml_path):
                loaded = {p.id: p for p in generate.load_podcasts_from_yaml()}
            self.assertTrue(loaded["ai-builders"].external)
            self.assertFalse(loaded["panzi-weekly"].external)
            self.assertEqual(loaded["ai-builders"].name, "AI Builders Daily")


def _episode_payload(podcast_id: str, day: date, *, status: str = "done", title: str = "", audio_url: str = "") -> dict:
    payload = json.loads(Episode(
        podcast_id=podcast_id,
        date=day,
        title=title or f"{day.isoformat()} title",
        shownotes="## 今日摘要\n第一段摘要文字。\n",
        audio_path=f"{podcast_id}/episodes/{day}/audio.mp3",
        audio_duration=120,
        audio_size=12345,
        tweet_count=4,
        status=status,
        created_at=datetime(day.year, day.month, day.day, 12, 0, 0),
    ).model_dump_json())
    payload["audio_url"] = audio_url or f"https://cdn.test/{podcast_id}/episodes/{day}/audio.mp3"
    return payload


class RebuildFeedTest(unittest.TestCase):
    def test_rebuilds_feed_and_index_from_docs_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("p", name="P", description="Desc")])
            docs = root / "docs" / "p"
            episodes_dir = docs / "episodes"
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

            blocked = mock.Mock(side_effect=AssertionError("external API must not be called"))
            with mock.patch.multiple(generate, REPO_ROOT=root, YAML_PATH=yaml_path), \
                    mock.patch.object(generate.settings, "site_url", "https://x.test"), \
                    mock.patch("app.services.twitter.fetch_list_tweets", blocked), \
                    mock.patch("app.services.llm.generate_content", blocked), \
                    mock.patch("app.services.tts.text_to_speech", blocked), \
                    mock.patch("app.services.oss.upload_file_sync", blocked), \
                    mock.patch.dict("os.environ", {
                        "TWITTER_BEARER_TOKEN": "",
                        "OPENAI_API_KEY": "",
                        "OPENROUTER_API_KEY": "",
                        "OSS_ACCESS_KEY_ID": "",
                        "OSS_ACCESS_KEY_SECRET": "",
                        "OSS_ENDPOINT": "",
                        "OSS_BUCKET_NAME": "",
                    }, clear=False):
                generate.rebuild_feed()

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

            index = json.loads((episodes_dir / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index), 32)
            self.assertEqual(index[0]["date"], newest.isoformat())
            self.assertEqual(index[0]["audio_url"], f"https://cdn.test/p/episodes/{newest}/audio.mp3")
            self.assertEqual(index[0]["summary"], "第一段摘要文字。")
            self.assertTrue((docs / "index.html").exists())
            blocked.assert_not_called()

    def test_rebuild_rejects_done_episode_without_audio_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml_path = root / "podcasts.yaml"
            _write_yaml(yaml_path, [_yaml_entry("p", name="P")])
            ep_dir = root / "docs" / "p" / "episodes" / "2026-12-01"
            ep_dir.mkdir(parents=True)
            payload = _episode_payload("p", date(2026, 12, 1))
            payload["audio_url"] = ""
            (ep_dir / "episode.json").write_text(json.dumps(payload), encoding="utf-8")

            with mock.patch.multiple(generate, REPO_ROOT=root, YAML_PATH=yaml_path), \
                    mock.patch.object(generate.settings, "site_url", "https://x.test"), \
                    mock.patch.object(generate.settings, "oss_cdn_url", ""):
                with self.assertRaises(SystemExit) as raised:
                    generate.rebuild_feed()
            self.assertEqual(raised.exception.code, 1)
            self.assertFalse((root / "docs/p/feed.xml").exists())
