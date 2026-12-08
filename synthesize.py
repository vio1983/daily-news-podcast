#!/usr/bin/env python3
"""分段语音合成并拼接为约 10 分钟的 MP3。"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from mutagen.mp3 import MP3

import naming

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def duration(path: Path) -> float:
    return float(MP3(str(path)).info.length)


async def synth_all(segments: list[dict], folder: Path, voice: str, rate: str, pitch: str = "+0Hz") -> None:
    sem = asyncio.Semaphore(4)

    async def one(seg: dict) -> None:
        out = folder / f"seg_{seg['id']:03d}.mp3"
        if out.exists() and out.stat().st_size > 1000:
            return
        async with sem:
            comm = edge_tts.Communicate(seg["text"], voice=voice, rate=rate, pitch=pitch)
            await comm.save(str(out))
        print(f"[tts] {seg['id']:03d} {len(seg['text'])} chars", flush=True)

    await asyncio.gather(*(one(s) for s in segments))


def make_silence(folder: Path, seconds: float, ffmpeg: str) -> Path:
    out = folder / "silence.mp3"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
           "anullsrc=r=24000:cl=mono", "-t", f"{seconds:.3f}",
           "-c:a", "libmp3lame", "-b:a", "128k", str(out)]
    subprocess.run(cmd, check=True)
    return out


def assemble(selected: list[dict], folder: Path, silence: Path, ffmpeg: str, out: Path) -> None:
    list_file = folder / "concat.txt"
    lines = []
    for i, seg in enumerate(selected):
        lines.append(f"file '{str(folder / f'seg_{seg['id']:03d}.mp3').replace(chr(92), '/')}'")
        if i < len(selected) - 1:
            lines.append(f"file '{str(silence).replace(chr(92), '/')}'")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
           "-i", str(list_file), "-c:a", "libmp3lame", "-b:a", "128k",
           "-ar", "24000", "-ac", "1", str(out)]
    subprocess.run(cmd, check=True)


# 去掉时长限制：不再按目标时长裁剪，main() 直接按脚本顺序播出全部段落


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    args = ap.parse_args()
    cfg = load_config()
    day = (dt.date.fromisoformat(args.date) if args.date
           else (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date())
    folder = ROOT / "data" / day.isoformat()
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    segments = script["segments"]
    seg_folder = folder / "segments"
    seg_folder.mkdir(parents=True, exist_ok=True)

    asyncio.run(synth_all(
        segments, seg_folder,
        cfg.get("voice", "zh-CN-YunxiNeural"),
        cfg.get("rate", "+8%"),
        cfg.get("pitch", "+0Hz"),
    ))
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silence = make_silence(seg_folder, float(cfg.get("pause_seconds", 0.6)), ffmpeg)
    selected = list(segments)

    out_dir = ROOT / "audio"
    out_dir.mkdir(exist_ok=True)
    out = naming.audio_file(day, cfg)
    assemble(selected, seg_folder, silence, ffmpeg, out)
    seconds = duration(out)
    tags = MP3(str(out))
    if tags.tags is None:
        tags.add_tags()
    tags.tags.title = naming.episode_title(day, cfg)
    tags.tags.artist = naming.album_name(cfg)
    tags.tags.album = naming.album_name(cfg)
    tags.save()

    manifest = {
        "date": day.isoformat(),
        "audio": str(out),
        "duration_seconds": round(seconds, 1),
        "news_count": sum(1 for s in selected if s["kind"] == "news"),
        "domestic_count": sum(1 for s in selected if s["kind"] == "news" and s["section"] == "domestic"),
        "international_count": sum(1 for s in selected if s["kind"] == "news" and s["section"] == "international"),
        "segments": [{"id": s["id"], "title": s["title"], "url": s["url"]} for s in selected],
        "script": str(folder / "script.txt"),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[audio] {out} duration={seconds:.1f}s items={manifest['news_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
