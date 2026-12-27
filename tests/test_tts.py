import io
import shutil
import subprocess
import unittest
from unittest import mock

from mutagen.mp3 import MP3

from app.services import tts


def _tone(seconds: float) -> bytes:
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=duration={seconds}:sample_rate=24000", "-f", "mp3", "-"],
        check=True, capture_output=True,
    ).stdout


class TextTest(unittest.TestCase):
    def test_sections_split_on_separator_lines_only(self):
        self.assertEqual(tts._split_sections("甲。\n\n---\n\n乙 --- 丙。\n---\n"), ["甲。", "乙 --- 丙。"])
        self.assertEqual(tts._split_sections("没有分隔符。"), ["没有分隔符。"])

    def test_paragraph_breaks_reach_the_tts_engine(self):
        self.assertEqual(tts._split_text("标题。\n\n正文。版本 2.6 发布。"), ["标题。\n\n正文。版本 2.6 发布。"])


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class PauseTest(unittest.TestCase):
    def test_pause_is_inserted_between_sections(self):
        with mock.patch.object(tts, "_openai_tts", return_value=_tone(1)) as synth:
            mp3, _ = tts.text_to_speech("甲。\n---\n乙。\n---\n丙。", "nova")
        self.assertEqual([c.args[0] for c in synth.call_args_list], ["甲。", "乙。", "丙。"])
        self.assertAlmostEqual(MP3(io.BytesIO(mp3)).info.length, 3 + 2 * tts._SECTION_PAUSE_SECONDS, delta=0.3)


if __name__ == "__main__":
    unittest.main()
