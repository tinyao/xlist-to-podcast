import json
import subprocess
import tempfile
import unittest
from datetime import date, datetime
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


if __name__ == "__main__":
    unittest.main()
