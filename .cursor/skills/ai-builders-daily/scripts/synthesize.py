#!/usr/bin/env python3
"""Synthesize a podcast script with Doubao Seed-TTS 2.0, one paragraph at a time.

Reads VOLCENGINE_DOUBAO_TTS_API_KEY from the environment. Never logs the key.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import uuid
import urllib.error
import urllib.request
from pathlib import Path

TTS_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
RESOURCE_TTS20 = "seed-tts-2.0"
MAX_CHARS = 210
SENTENCE_RE = re.compile(r".+?(?:[。！？!?]|$)")


def api_key() -> str:
    key = os.environ.get("VOLCENGINE_DOUBAO_TTS_API_KEY", "").strip()
    if not key:
        raise SystemExit("VOLCENGINE_DOUBAO_TTS_API_KEY is not set")
    return key


def redact(text: str, key: str | None = None) -> str:
    secret = key if key is not None else os.environ.get("VOLCENGINE_DOUBAO_TTS_API_KEY", "")
    if secret:
        return text.replace(secret, "[REDACTED]")
    return text


def split_sections(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?m)^\s*-{3,}\s*$", text) if part.strip()]


def split_paragraphs(section: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", section) if part.strip()]


def split_long_paragraph(paragraph: str, limit: int = MAX_CHARS) -> list[str]:
    if len(paragraph) <= limit:
        return [paragraph]
    sentences = [m.group(0) for m in SENTENCE_RE.finditer(paragraph) if m.group(0)]
    if not sentences:
        return [paragraph]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current += sentence
    if current:
        chunks.append(current)
    return chunks


def plan_chunks(script: str) -> list[dict]:
    chunks: list[dict] = []
    for section_index, section in enumerate(split_sections(script)):
        paragraphs = split_paragraphs(section)
        pieces: list[str] = []
        for paragraph in paragraphs:
            pieces.extend(split_long_paragraph(paragraph))
        for paragraph_index, text in enumerate(pieces):
            chunks.append({
                "section": section_index,
                "paragraph": paragraph_index,
                "text": text,
                "last_in_section": paragraph_index == len(pieces) - 1,
            })
    return chunks


def chunk_stem(chunk: dict) -> str:
    return f"s{chunk['section']:02d}_p{chunk['paragraph']:02d}"


def synthesize_text(
    text: str,
    speaker: str,
    *,
    speech_rate: int = 0,
    retries: int = 4,
    timeout: int = 180,
) -> dict:
    key = api_key()
    last = None
    for attempt in range(retries):
        req_id = str(uuid.uuid4())
        headers = {
            "Content-Type": "application/json",
            "X-Api-Key": key,
            "X-Api-Resource-Id": RESOURCE_TTS20,
            "X-Api-Request-Id": req_id,
            "X-Control-Require-Usage-Tokens-Return": "*",
        }
        payload = {
            "req_params": {
                "text": text,
                "speaker": speaker,
                "audio_params": {
                    "format": "mp3",
                    "sample_rate": 24000,
                    "speech_rate": speech_rate,
                },
            }
        }
        request = urllib.request.Request(
            TTS_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                status = resp.status
                logid = resp.headers.get("X-Tt-Logid")
                body = resp.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            logid = exc.headers.get("X-Tt-Logid") if exc.headers else None
            body = exc.read()
        except Exception as exc:
            last = {
                "ok": False,
                "audio": b"",
                "usage": None,
                "code": None,
                "message": redact(f"{type(exc).__name__}: {exc}", key),
                "logid": None,
                "http_status": None,
            }
            time.sleep(1.5 * (attempt + 1))
            continue

        text_body = redact(body.decode("utf-8", errors="replace"), key)
        audio = b""
        usage = None
        codes = []
        err_msg = None
        lines = [ln.strip() for ln in text_body.splitlines() if ln.strip()] or ([text_body.strip()] if text_body.strip() else [])
        objs = []
        for line in lines:
            try:
                objs.append(json.loads(line))
            except json.JSONDecodeError:
                err_msg = (err_msg or "") + f" nonjson:{line[:200]}"
        for obj in objs:
            if "header" in obj and isinstance(obj["header"], dict) and "code" in obj["header"]:
                header = obj["header"]
                codes.append(header.get("code"))
                err_msg = header.get("message") or err_msg
                continue
            codes.append(obj.get("code"))
            if obj.get("message") and obj.get("message") not in ("", "OK", "ok"):
                err_msg = obj.get("message")
            if obj.get("data"):
                audio += base64.b64decode(obj["data"])
            if obj.get("usage"):
                usage = obj["usage"]
        ok = status == 200 and len(audio) > 800 and (0 in codes or 20000000 in codes)
        msg = err_msg or ""
        retryable = (
            status in (429, 502, 503, 504)
            or "quota exceeded" in msg.lower()
            or "concurrency" in msg.lower()
        )
        last = {
            "ok": ok,
            "audio": audio,
            "usage": usage,
            "code": codes[-1] if codes else None,
            "message": msg,
            "logid": logid,
            "http_status": status,
        }
        if ok:
            return last
        if retryable and attempt < retries - 1:
            time.sleep(1.8 * (attempt + 1))
            continue
        return last
    return last or {"ok": False, "audio": b"", "message": "no attempt", "usage": None, "logid": None}


def cached_ok(mp3_path: Path, meta_path: Path, text: str, voice: str) -> bool:
    if not (mp3_path.exists() and meta_path.exists() and mp3_path.stat().st_size > 800):
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return meta.get("text") == text and meta.get("voice") == voice


def synthesize_script(script_path: Path, voice: str, work_dir: Path, speech_rate: int = 0) -> list[dict]:
    work_dir.mkdir(parents=True, exist_ok=True)
    chunks = plan_chunks(script_path.read_text(encoding="utf-8"))
    records = []
    for chunk in chunks:
        stem = chunk_stem(chunk)
        mp3_path = work_dir / f"{stem}.mp3"
        meta_path = work_dir / f"{stem}.json"
        if cached_ok(mp3_path, meta_path, chunk["text"], voice):
            print(f"[skip] {stem}", flush=True)
            records.append(json.loads(meta_path.read_text(encoding="utf-8")))
            continue
        result = None
        for attempt in range(3):
            result = synthesize_text(chunk["text"], voice, speech_rate=speech_rate)
            if result["ok"]:
                break
            print(
                f"  retry {stem} http={result.get('http_status')} code={result.get('code')} "
                f"msg={redact(str(result.get('message')))}",
                flush=True,
            )
            time.sleep(3 * (attempt + 1))
        if not result or not result["ok"]:
            raise SystemExit(
                f"FAIL {stem} http={result.get('http_status') if result else None} "
                f"code={result.get('code') if result else None} "
                f"msg={redact(str(result.get('message') if result else 'unknown'))}"
            )
        mp3_path.write_bytes(result["audio"])
        meta = {
            "section": chunk["section"],
            "paragraph": chunk["paragraph"],
            "voice": voice,
            "text": chunk["text"],
            "last_in_section": chunk["last_in_section"],
            "bytes": mp3_path.stat().st_size,
            "usage": result.get("usage"),
            "logid": result.get("logid"),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[ok] {stem} chars={len(chunk['text'])} bytes={meta['bytes']}", flush=True)
        records.append(meta)
        time.sleep(0.3)
    (work_dir / "chunks_sent.json").write_text(
        json.dumps(
            [{"section": c["section"], "paragraph": c["paragraph"], "text": c["text"]} for c in chunks],
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return records


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Synthesize script.md with Doubao Seed-TTS 2.0")
    parser.add_argument("--script", required=True, help="Path to script.md")
    parser.add_argument("--voice", required=True, help="Doubao speaker id")
    parser.add_argument("--work-dir", help="Directory for per-paragraph cache (default: <script dir>/tts-chunks)")
    parser.add_argument("--speech-rate", type=int, default=0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    script = Path(args.script)
    if not script.exists():
        print(f"script not found: {script}", file=sys.stderr)
        return 1
    work_dir = Path(args.work_dir) if args.work_dir else script.parent / "tts-chunks"
    synthesize_script(script, args.voice, work_dir, speech_rate=args.speech_rate)
    return 0


if __name__ == "__main__":
    sys.exit(main())
