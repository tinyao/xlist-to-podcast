#!/usr/bin/env python3
"""Trim TTS segments and stitch them into one MP3.

News-item boundaries marked by --- get about 0.5s of pause.
Normal paragraphs get about 0.2s of pause.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from synthesize import chunk_stem, plan_chunks  # noqa: E402

SAMPLE_RATE = 24000
TRIM_THR_DB = -45.0
KEEP_LEAD = 0.03
KEEP_TRAIL = 0.05
PAD_SECTION = 0.50
PAD_PARAGRAPH = 0.20


def decode_mp3(path: Path) -> list[float]:
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-"]
    )
    count = len(raw) // 4
    return list(struct.unpack("<" + "f" * count, raw[: count * 4]))


def speech_bounds(samples: list[float], thr_db: float = TRIM_THR_DB, win: float = 0.005) -> tuple[int, int]:
    n = int(SAMPLE_RATE * win)
    if n <= 0 or not samples:
        return 0, len(samples)
    windows = len(samples) // n
    if windows == 0:
        return 0, len(samples)
    loud = []
    for i in range(windows):
        chunk = samples[i * n : (i + 1) * n]
        rms = math.sqrt(sum(x * x for x in chunk) / n + 1e-12)
        db = 20 * math.log10(rms)
        if db > thr_db:
            loud.append(i)
    if not loud:
        return 0, len(samples)
    start = loud[0] * n
    end = min(len(samples), (loud[-1] + 1) * n)
    return start, end


def trim_segment(samples: list[float]) -> list[float]:
    start, end = speech_bounds(samples)
    lead = max(0, start - int(KEEP_LEAD * SAMPLE_RATE))
    trail = min(len(samples), end + int(KEEP_TRAIL * SAMPLE_RATE))
    return samples[lead:trail]


def silence(seconds: float) -> list[float]:
    return [0.0] * int(round(seconds * SAMPLE_RATE))


def encode_mp3(samples: list[float], output: Path) -> None:
    pcm = struct.pack("<" + "f" * len(samples), *samples)
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-",
            "-c:a", "libmp3lame", "-b:a", "128k", "-ar", str(SAMPLE_RATE), "-ac", "1",
            str(output),
        ],
        input=pcm,
        check=True,
    )


def duration_of(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    )
    return float(out.strip())


def volume_stats(path: Path) -> dict:
    proc = subprocess.run(
        ["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    mean = maxv = None
    for line in proc.stderr.splitlines():
        if "mean_volume:" in line:
            mean = line.split("mean_volume:")[1].strip()
        if "max_volume:" in line:
            maxv = line.split("max_volume:")[1].strip()
    return {"mean_volume": mean, "max_volume": maxv}


def stitch(script_path: Path, work_dir: Path, output: Path) -> dict:
    chunks = plan_chunks(script_path.read_text(encoding="utf-8"))
    pieces: list[float] = []
    segments = []
    for index, chunk in enumerate(chunks):
        mp3_path = work_dir / f"{chunk_stem(chunk)}.mp3"
        if not mp3_path.exists():
            raise SystemExit(f"missing synthesized segment: {mp3_path}")
        samples = decode_mp3(mp3_path)
        trimmed = trim_segment(samples)
        pieces.extend(trimmed)
        if index == len(chunks) - 1:
            pad, kind = 0.0, "end"
        elif chunk["last_in_section"]:
            pad, kind = PAD_SECTION, "section"
        else:
            pad, kind = PAD_PARAGRAPH, "paragraph"
        if pad:
            pieces.extend(silence(pad))
        segments.append({
            "chunk": chunk_stem(chunk),
            "kind_after": kind,
            "pad": pad,
            "kept_dur": round(len(trimmed) / SAMPLE_RATE, 3),
        })
    encode_mp3(pieces, output)
    duration = duration_of(output)
    size = output.stat().st_size
    stats = volume_stats(output)
    report = {
        "output": str(output),
        "chunks": len(chunks),
        "duration": duration,
        "bytes": size,
        "segments": segments,
        **stats,
    }
    if duration <= 0 or size <= 0:
        raise SystemExit("stitched audio failed sanity checks")
    print(
        f"[done] {output} chunks={len(chunks)} dur={duration:.3f}s bytes={size} "
        f"mean={stats['mean_volume']} max={stats['max_volume']}",
        flush=True,
    )
    (work_dir / "stitch_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stitch synthesized paragraph MP3s into one episode MP3")
    parser.add_argument("--script", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stitch(Path(args.script), Path(args.work_dir), Path(args.output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
