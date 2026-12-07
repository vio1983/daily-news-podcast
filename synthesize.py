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

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def duration(path: Path) -> float:
    return float(MP3(str(path)).info.length)


async def synth_all(segments: list[dict], folder: Path, voice: str, rate: str) -> None:
    sem = asyncio.Semaphore(4)

    async def one(seg: dict) -> None:
        out = folder / f"seg_{seg['id']:03d}.mp3"
        if out.exists() and out.stat().st_size > 1000:
            return
        async with sem:
            comm = edge_tts.Communicate(seg["text"], voice=voice, rate=rate)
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


def choose_segments(segments: list[dict], folder: Path, cfg: dict) -> list[dict]:
    fixed = [s for s in segments if s["kind"] != "news"]
    news = [s for s in segments if s["kind"] == "news"]
    for s in segments:
        s["_dur"] = duration(folder / f"seg_{s['id']:03d}.mp3")
    base = sum(s["_dur"] for s in fixed)
    pause = float(cfg.get("pause_seconds", 0.6))
    target = float(cfg.get("target_minutes", 10)) * 60
    tol = float(cfg.get("tolerance_minutes", 0.75)) * 60
    low, high = target - tol, target + tol
    min_items = int(cfg.get("min_items", 8))

    dom = [s for s in news if s["section"] == "domestic"]
    intl = [s for s in news if s["section"] == "international"]

    def total(sel: list[dict]) -> float:
        return base + sum(s["_dur"] for s in sel) + pause * (len(fixed) + len(sel) - 1)

    chosen: list[dict] = []
    di = ii = 0
    dom_budget = (target - base) * 0.55
    intl_budget = (target - base) * 0.45
    dsum = isum = 0.0
    while di < len(dom) or ii < len(intl):
        added = False
        if di < len(dom) and dsum <= dom_budget:
            chosen.append(dom[di]); dsum += dom[di]["_dur"]; di += 1; added = True
        if ii < len(intl) and isum <= intl_budget:
            chosen.append(intl[ii]); isum += intl[ii]["_dur"]; ii += 1; added = True
        if not added:
            break
    if total(chosen) < low:
        for s in news:
            if s not in chosen and total(chosen) + s["_dur"] + pause <= high:
                chosen.append(s)
            if total(chosen) >= low:
                break
    if total(chosen) < low and len(chosen) < min_items:
        for s in news:
            if s not in chosen:
                chosen.append(s)
            if total(chosen) >= low:
                break
    while total(chosen) > high and len(chosen) > min_items:
        removable = [s for s in reversed(chosen) if s["kind"] == "news"]
        if not removable:
            break
        # 优先删掉数量较多的一侧，保持国内/国际平衡
        dc = sum(1 for s in chosen if s["section"] == "domestic")
        ic = sum(1 for s in chosen if s["section"] == "international")
        pool = [s for s in removable if s["section"] == ("domestic" if dc >= ic else "international")]
        chosen.remove((pool or removable)[0])

    order = {s["id"]: i for i, s in enumerate(segments)}
    chosen.sort(key=lambda s: order[s["id"]])
    intro = [s for s in fixed if s["kind"] == "intro"]
    dom_header = [s for s in fixed if s["kind"] == "header" and s["section"] == "domestic"]
    intl_header = [s for s in fixed if s["kind"] == "header" and s["section"] == "international"]
    outro = [s for s in fixed if s["kind"] == "outro"]
    news_dom = [s for s in chosen if s["kind"] == "news" and s["section"] == "domestic"]
    news_intl = [s for s in chosen if s["kind"] == "news" and s["section"] == "international"]
    return intro + dom_header + news_dom + intl_header + news_intl + outro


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

    asyncio.run(synth_all(segments, seg_folder, cfg.get("voice", "zh-CN-YunxiNeural"), cfg.get("rate", "+8%")))
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silence = make_silence(seg_folder, float(cfg.get("pause_seconds", 0.6)), ffmpeg)
    selected = choose_segments(segments, seg_folder, cfg)

    out_dir = ROOT / "audio"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{day.isoformat()}_每日新闻速览.mp3"
    assemble(selected, seg_folder, silence, ffmpeg, out)
    seconds = duration(out)
    tags = MP3(str(out))
    if tags.tags is None:
        tags.add_tags()
    tags.tags.title = f"每日新闻速览 {day.isoformat()}"
    tags.tags.artist = "每日新闻速览"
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
    target = float(cfg.get("target_minutes", 10)) * 60
    if abs(seconds - target) > float(cfg.get("tolerance_minutes", 0.75)) * 60:
        print(f"[warn] duration {seconds:.1f}s outside target {target:.0f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
