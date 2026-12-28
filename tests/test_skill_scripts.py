import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_SCRIPTS = REPO_ROOT / ".cursor" / "skills" / "ai-builders-daily" / "scripts"


def load_script(name: str):
    path = SKILL_SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SynthesizeHelpersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.synth = load_script("synthesize")

    def test_voice_is_required(self):
        result = subprocess.run(
            [sys.executable, str(SKILL_SCRIPTS / "synthesize.py"), "--script", "missing.md"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--voice", result.stderr + result.stdout)

    def test_breakthrough_is_allowed(self):
        chunks = self.synth.plan_chunks("这是一次 breakthrough，不是停顿标记。")
        self.assertEqual(len(chunks), 1)
        self.assertIn("breakthrough", chunks[0]["text"])

    def test_long_paragraph_splits_on_sentence_boundaries(self):
        sentence = "这是一句完整的话，用来测试拆分。"
        paragraph = sentence * 20  # well over 210 chars
        self.assertGreater(len(paragraph), 210)
        chunks = self.synth.plan_chunks(paragraph)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk["text"]), 210)
            self.assertTrue(chunk["text"].endswith("。"))
        self.assertEqual("".join(c["text"] for c in chunks), paragraph)

    def test_section_boundaries_are_marked(self):
        script = "开场。\n\n---\n\n第一条新闻。\n\n继续讲。\n\n---\n\n收尾。"
        chunks = self.synth.plan_chunks(script)
        self.assertEqual([c["section"] for c in chunks], [0, 1, 1, 2])
        self.assertTrue(chunks[0]["last_in_section"])
        self.assertFalse(chunks[1]["last_in_section"])
        self.assertTrue(chunks[2]["last_in_section"])

    def test_source_has_no_hardcoded_secrets_or_workspace_paths(self):
        source = (SKILL_SCRIPTS / "synthesize.py").read_text(encoding="utf-8")
        self.assertIn("VOLCENGINE_DOUBAO_TTS_API_KEY", source)
        self.assertNotIn("/workspace/", source)
        self.assertNotIn("/home/box/", source)
        self.assertNotRegex(source, r"['\"]sk-")

    def test_resume_skips_cached_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            script = work / "script.md"
            script.write_text("第一段。\n\n第二段。", encoding="utf-8")
            voice = "zh_female_qingchezizi_uranus_bigtts"
            chunks = self.synth.plan_chunks(script.read_text(encoding="utf-8"))
            first = chunks[0]
            mp3 = work / self.synth.chunk_stem(first)
            mp3.with_suffix(".mp3").write_bytes(b"x" * 900)
            meta = {
                "text": first["text"],
                "voice": voice,
            }
            mp3.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")

            calls = []

            def fake_synthesize(text, speaker, **kwargs):
                calls.append(text)
                return {"ok": True, "audio": b"y" * 900, "usage": None, "logid": "id", "message": ""}

            with mock.patch.object(self.synth, "synthesize_text", side_effect=fake_synthesize), \
                    mock.patch.dict(os.environ, {"VOLCENGINE_DOUBAO_TTS_API_KEY": "test-key"}):
                self.synth.synthesize_script(script, voice, work)
            self.assertEqual(calls, [chunks[1]["text"]])


class StitchAudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stitch = load_script("stitch_audio")
        cls.synth = load_script("synthesize")

    def _tone_mp3(self, path: Path, duration: float = 0.4) -> None:
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
                "-ar", "24000", "-ac", "1", str(path),
            ],
            check=True,
        )

    def test_stitches_with_section_and_paragraph_pauses(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            script = work / "script.md"
            script.write_text("第一段。\n\n第二段。\n\n---\n\n下一条。", encoding="utf-8")
            chunks = self.synth.plan_chunks(script.read_text(encoding="utf-8"))
            for chunk in chunks:
                stem = work / self.synth.chunk_stem(chunk)
                self._tone_mp3(stem.with_suffix(".mp3"))
                stem.with_suffix(".json").write_text(
                    json.dumps({"text": chunk["text"], "voice": "v"}),
                    encoding="utf-8",
                )
            out = work / "audio.mp3"
            report = self.stitch.stitch(script, work, out)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 0)
            self.assertGreater(report["duration"], 1.0)
            self.assertEqual(report["chunks"], 3)
            kinds = [item["kind_after"] for item in report["segments"]]
            self.assertEqual(kinds, ["paragraph", "section", "end"])


class UploadOssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upload = load_script("upload_oss")

    def test_refuses_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "audio.mp3"
            local.write_bytes(b"abc123")

            def fake_urlopen(req, timeout=0):
                method = req.get_method()
                if method == "HEAD":
                    resp = mock.Mock()
                    resp.status = 200
                    resp.headers = {"Content-Length": "6"}
                    resp.read.return_value = b""
                    resp.__enter__ = lambda s: s
                    resp.__exit__ = lambda *a: None
                    return resp
                raise AssertionError(f"unexpected {method}")

            with mock.patch.dict(os.environ, {
                "OSS_ACCESS_KEY_ID": "id",
                "OSS_ACCESS_KEY_SECRET": "secret",
            }), mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                with self.assertRaises(SystemExit) as raised:
                    self.upload.upload_file(local, "ai-builders/episodes/2026-12-27/audio.mp3", overwrite=False)
                self.assertNotEqual(raised.exception.code, 0)

    def test_put_and_verify_public_get(self):
        payload = b"hello-oss-bytes"
        digest = hashlib.md5(payload).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "audio.mp3"
            local.write_bytes(payload)
            seen = []

            class FakeResp:
                def __init__(self, status, body=b"", headers=None):
                    self.status = status
                    self._body = body
                    self.headers = headers or {}

                def read(self):
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return None

            def fake_urlopen(req, timeout=0):
                method = req.get_method()
                url = req.full_url
                seen.append((method, url))
                if method == "HEAD":
                    raise HTTPError(url, 404, "missing", hdrs=None, fp=io.BytesIO())
                if method == "PUT":
                    self.assertEqual(req.data, payload)
                    self.assertIn("OSS id:", req.headers.get("Authorization", ""))
                    return FakeResp(200)
                if method == "GET":
                    return FakeResp(200, payload, {"Content-Length": str(len(payload)), "ETag": f'"{digest}"'})
                raise AssertionError(method)

            with mock.patch.dict(os.environ, {
                "OSS_ACCESS_KEY_ID": "id",
                "OSS_ACCESS_KEY_SECRET": "secret",
            }), mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                result = self.upload.upload_file(
                    local,
                    "ai-builders/episodes/2026-12-27/audio.mp3",
                    overwrite=False,
                )
            self.assertEqual(result["status"], 200)
            self.assertEqual(result["bytes"], len(payload))
            self.assertEqual(result["md5"], digest)
            self.assertTrue(any(method == "PUT" for method, _ in seen))
            self.assertTrue(any(method == "GET" for method, _ in seen))


class PrepareEpisodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepare = load_script("prepare_episode")

    def test_writes_and_validates_episode_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            date = "2026-12-27"
            ep_dir = root / "docs" / "ai-builders" / "episodes" / date
            ep_dir.mkdir(parents=True)
            (ep_dir / "posts.md").write_text("posts", encoding="utf-8")
            (ep_dir / "script.md").write_text("嗨，各位。", encoding="utf-8")
            (ep_dir / "shownotes.md").write_text("## 今日摘要\n摘要。\n", encoding="utf-8")
            payload = self.prepare.prepare_episode(
                repo_root=root,
                date=date,
                title="20261227-测试标题",
                audio_duration=12,
                audio_size=3456,
                tweet_count=7,
            )
            written = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
            self.assertEqual(written["title"], "20261227-测试标题")
            self.assertEqual(written["status"], "done")
            self.assertEqual(
                written["audio_url"],
                "https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/2026-12-27/audio.mp3",
            )
            self.assertEqual(written["audio_path"], "ai-builders/episodes/2026-12-27/audio.mp3")
            self.assertEqual(payload["date"], date)
            self.prepare.validate_episode(root, date)

    def test_missing_required_files_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            date = "2026-12-27"
            ep_dir = root / "docs" / "ai-builders" / "episodes" / date
            ep_dir.mkdir(parents=True)
            (ep_dir / "script.md").write_text("x", encoding="utf-8")
            with self.assertRaises(self.prepare.PrepareError):
                self.prepare.prepare_episode(
                    repo_root=root,
                    date=date,
                    title="t",
                    audio_duration=1,
                    audio_size=1,
                    tweet_count=1,
                )


if __name__ == "__main__":
    unittest.main()
