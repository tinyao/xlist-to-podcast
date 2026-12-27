import base64
import io
import json
import logging
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

import requests
from mutagen.mp3 import MP3
from openai import OpenAI

from app.config import settings

logger = logging.getLogger(__name__)

_MAX_CHARS = 4000  # OpenAI TTS 单次请求上限略低于 4096，留余量
_DOUBAO_MAX_CHARS = 4000  # 豆包 TTS 单次请求字符上限
_DOUBAO_API_URL = "https://openspeech.bytedance.com/api/v1/tts"


_SECTION_PAUSE_SECONDS = 1.0  # 两条新闻之间的停顿


def _split_sections(text: str) -> list[str]:
    """按单独一行的 --- 切成若干条新闻。分隔符本身不朗读。"""
    return [s.strip() for s in re.split(r"(?m)^\s*-{3,}\s*$", text) if s.strip()]


def _join_with_pauses(parts: list[bytes], pause: float = _SECTION_PAUSE_SECONDS) -> bytes:
    """拼接多段 MP3，段与段之间插入静音。"""
    if len(parts) == 1:
        return parts[0]
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["ffmpeg", "-v", "error", "-y"]
        for i, part in enumerate(parts):
            path = Path(tmp) / f"{i}.mp3"
            path.write_bytes(part)
            cmd += ["-i", str(path)]
        last = len(parts) - 1
        filters = [f"[{i}:a]apad=pad_dur={pause if i < last else 0}[a{i}]" for i in range(len(parts))]
        filters.append("".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[out]")
        out = Path(tmp) / "out.mp3"
        cmd += ["-filter_complex", ";".join(filters), "-map", "[out]", "-b:a", "128k", str(out)]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return out.read_bytes()


def _split_text(text: str, max_chars: int = _MAX_CHARS) -> list[str]:
    """按句子边界切割长文本，避免在句子中间断开。"""
    # 匹配中英文句末标点
    # 只在标点后切，换行留在下一句开头，让 TTS 能在段落间停顿
    sentences = re.split(r"(?<=[。！？.!?])", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(current) + len(sentence) > max_chars:
            if current:
                chunks.append(current.strip())
            current = sentence
        else:
            current += sentence
    if current.strip():
        chunks.append(current.strip())
    return chunks


def _openai_tts(text: str, voice: str) -> bytes:
    """使用 OpenAI TTS 合成音频，返回 MP3 字节。"""
    client = OpenAI(api_key=settings.openai_api_key)
    chunks = _split_text(text, _MAX_CHARS)
    parts: list[bytes] = []

    for chunk in chunks:
        response = client.audio.speech.create(
            model="tts-1-hd",
            voice=voice,
            input=chunk,
            response_format="mp3",
        )
        parts.append(response.content)

    return b"".join(parts)


def _doubao_tts(text: str, voice: str) -> bytes:
    """使用火山引擎豆包 TTS 合成音频，返回 MP3 字节。"""
    appid = settings.volcengine_tts_appid
    token = settings.volcengine_tts_token
    if not appid or not token:
        raise ValueError("豆包 TTS 需要配置 VOLCENGINE_TTS_APPID 和 VOLCENGINE_TTS_TOKEN")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer;{token}",
    }

    chunks = _split_text(text, _DOUBAO_MAX_CHARS)
    parts: list[bytes] = []

    for chunk in chunks:
        body = {
            "app": {
                "appid": appid,
                "token": token,
                "cluster": "volcano_tts",
            },
            "user": {
                "uid": "xlist-to-podcast",
            },
            "audio": {
                "voice_type": voice,
                "encoding": "mp3",
                "speed_ratio": 1.0,
            },
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": chunk,
                "operation": "query",
            },
        }

        resp = requests.post(_DOUBAO_API_URL, headers=headers, data=json.dumps(body), timeout=60)
        resp.raise_for_status()
        result = resp.json()

        if result.get("code") == 3000:
            audio_bytes = base64.b64decode(result["data"])
            parts.append(audio_bytes)
        else:
            raise RuntimeError(
                f"豆包 TTS 错误: code={result.get('code')}, message={result.get('message', 'Unknown')}"
            )

    return b"".join(parts)


def text_to_speech(text: str, voice: str, provider: str = "openai") -> tuple[bytes, int]:
    """
    将文本转为 MP3 音频。
    长文本自动分段请求后拼接。
    返回 (mp3_bytes, duration_seconds)。

    provider: "openai" 或 "doubao"
    """
    synthesize = _doubao_tts if provider == "doubao" else _openai_tts
    mp3_bytes = _join_with_pauses([synthesize(s, voice) for s in _split_sections(text)])

    # 计算时长
    audio = MP3(io.BytesIO(mp3_bytes))
    duration = int(audio.info.length)

    return mp3_bytes, duration
