#!/usr/bin/env python3
"""分段语音合成并拼接为单集 MP3（Azure Speech 双主播轮流 / edge-tts 回退）。"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from mutagen.mp3 import MP3

import azure_tts
import naming
import prosody

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))

# Azure 试听预设 D1~D4 -> (voice, style, styledegree, prosody_on)
AZURE_PRESETS = {p[0].split("_", 1)[0]: p[1:] for p in azure_tts.PRESETS}


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def duration(path: Path) -> float:
    return float(MP3(str(path)).info.length)


def tts_signature(cfg: dict, engine: str) -> str:
    """引擎/音色/韵律配置指纹；变化时自动作废旧的 seg_*.mp3 缓存。"""
    t = cfg.get("tts", {})
    raw = "|".join([
        engine,
        str(t.get("rotate", "per_item")),
        ",".join(t.get("presets") or []),
        str(cfg.get("azure_speech", {}).get("region", "")),
        str(cfg.get("voice", "")), str(cfg.get("rate", "")), str(cfg.get("pitch", "")),
        json.dumps(cfg.get("prosody"), sort_keys=True, ensure_ascii=False),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def ensure_cache(folder: Path, cfg: dict, engine: str) -> None:
    sig_file = folder / ".tts_signature"
    sig = tts_signature(cfg, engine)
    old = sig_file.read_text(encoding="utf-8").strip() if sig_file.exists() else None
    if old == sig:
        return
    removed = 0
    for p in folder.glob("seg_*.mp3"):
        p.unlink()
        removed += 1
    sig_file.write_text(sig, encoding="utf-8")
    if removed:
        print(f"[tts] 引擎配置变化，清理 {removed} 个旧语音缓存", flush=True)


def pick_preset(seg: dict, news_index: int, rotate: str,
                presets: list[str], day: dt.date) -> str:
    """轮流策略：per_item 按新闻条目交替 / daily 按天轮换 / none 固定第一组。"""
    if rotate == "daily":
        return presets[day.toordinal() % len(presets)]
    if rotate == "per_item" and seg.get("kind") == "news":
        return presets[news_index % len(presets)]
    return presets[0]


def split_long_text(text: str, limit: int) -> list[str]:
    """超长段落按句末边界对半切分，规避 Azure 单次请求 10 分钟音频上限。"""
    if len(text) <= limit:
        return [text]
    half = len(text) // 2
    best, bestd = 0, len(text)
    for m in re.finditer(r"[。！？]", text):
        d = abs(m.end() - half)
        if d < bestd:
            best, bestd = m.end(), d
    return [text[:best], text[best:]] if best else [text]


def synth_all_azure(segments: list[dict], folder: Path, cfg: dict,
                    day: dt.date, ffmpeg: str) -> None:
    """Azure Speech 同步合成：D2/D3 轮流，超长段落拆请求后拼接，请求间留限流间隔。"""
    az = cfg.get("azure_speech", {})
    key = (os.environ.get("SPEECH_KEY") or "").strip() or str(az.get("key", "")).strip()
    region = (os.environ.get("SPEECH_REGION") or "").strip() or str(az.get("region", "")).strip()
    t = cfg.get("tts", {})
    rotate = t.get("rotate", "per_item")
    presets = [p for p in (t.get("presets") or ["D2", "D3"]) if p in AZURE_PRESETS] or ["D2"]
    interval = float(t.get("request_interval_seconds", 1.0))
    max_chars = int(t.get("max_chars_per_request", 1800))
    silence = make_silence(folder, 0.25, ffmpeg, name="silence_azure.mp3")

    news_index = 0
    for seg in segments:
        out = folder / f"seg_{seg['id']:03d}.mp3"
        is_news = seg.get("kind") == "news"
        if out.exists() and out.stat().st_size > 1000:
            if is_news:
                news_index += 1
            continue
        preset = pick_preset(seg, news_index, rotate, presets, day)
        if is_news:
            news_index += 1
        voice, style, degree, prosody_on = AZURE_PRESETS[preset]
        chunks = split_long_text(seg["text"], max_chars)
        parts: list[Path] = []
        for i, chunk in enumerate(chunks):
            raw = folder / f"seg_{seg['id']:03d}_az{i}_raw.mp3"
            ssml = azure_tts.build_ssml(chunk, voice, style, degree, prosody_on)
            azure_tts.synthesize(ssml, raw, key, region)
            part = folder / f"seg_{seg['id']:03d}_az{i}.mp3"
            azure_tts.normalize(raw, part)
            raw.unlink(missing_ok=True)
            parts.append(part)
            if interval > 0:
                time.sleep(interval)          # F0 免费层限 20 笔/60 秒
        if len(parts) == 1:
            parts[0].replace(out)
        else:
            concat_parts(parts, silence, out, ffmpeg, folder, seg["id"])
            for p in parts:
                p.unlink(missing_ok=True)
        print(f"[tts] {seg['id']:03d} {len(seg['text'])} chars | azure {preset} {voice} "
              f"/ {len(chunks)} req", flush=True)


async def synth_all(segments: list[dict], folder: Path, voice: str, rate: str,
                    pitch: str = "+0Hz", prosody_cfg: dict | None = None) -> None:
    sem = asyncio.Semaphore(4)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    prosody_on = bool(prosody_cfg and prosody_cfg.get("enabled", False))
    pause_file = None
    if prosody_on:
        pause_file = make_silence(
            folder, float(prosody_cfg.get("pause_ms", 180)) / 1000.0,
            ffmpeg, name="silence_prosody.mp3",
        )

    async def plain(seg: dict, out: Path, text: str, r: str, p: str) -> None:
        # 每次请求各自获取信号量：段内多块串行、整体并发仍受 4 限制，避免触发限流
        async with sem:
            await edge_tts.Communicate(text, voice=voice, rate=r, pitch=p).save(str(out))

    async def one(seg: dict) -> None:
        out = folder / f"seg_{seg['id']:03d}.mp3"
        if out.exists() and out.stat().st_size > 1000:
            return
        if not prosody_on:
            await plain(seg, out, seg["text"], rate, pitch)
            print(f"[tts] {seg['id']:03d} {len(seg['text'])} chars", flush=True)
            return

        text = prosody.prosody_text(seg["text"])
        chunks = prosody.split_chunks(
            text,
            int(prosody_cfg.get("chunk_chars", 220)),
            int(prosody_cfg.get("max_chunks", 6)),
        )
        if len(chunks) <= 1:
            await plain(seg, out, chunks[0] if chunks else seg["text"], rate, pitch)
        else:
            parts: list[Path] = []
            for i, chunk in enumerate(chunks):
                r, p = prosody.block_params(i, len(chunks), rate, pitch)
                part = folder / f"seg_{seg['id']:03d}_p{i:02d}.mp3"
                await plain(seg, part, chunk, r, p)
                parts.append(part)
            concat_parts(parts, pause_file, out, ffmpeg, folder, seg["id"])
        suffix = f" / {len(chunks)} blocks" if len(chunks) > 1 else ""
        print(f"[tts] {seg['id']:03d} {len(seg['text'])} chars{suffix}", flush=True)

    await asyncio.gather(*(one(s) for s in segments))


def make_silence(folder: Path, seconds: float, ffmpeg: str, name: str = "silence.mp3") -> Path:
    out = folder / name
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
           "anullsrc=r=24000:cl=mono", "-t", f"{seconds:.3f}",
           "-c:a", "libmp3lame", "-b:a", "128k", str(out)]
    subprocess.run(cmd, check=True)
    return out


def concat_parts(parts: list[Path], silence: Path, out: Path,
                 ffmpeg: str, folder: Path, sid: int) -> None:
    """把一个段内的多个气息块拼成单个 seg_XXX.mp3，块间插入换气静音。"""
    list_file = folder / f"concat_{sid:03d}.txt"
    lines: list[str] = []
    for i, p in enumerate(parts):
        lines.append(f"file '{str(p).replace(chr(92), '/')}'")
        if i < len(parts) - 1:
            lines.append(f"file '{str(silence).replace(chr(92), '/')}'")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # 与 assemble() 一致：必须重编码，不能用 -c copy（非单调 DTS 会让拼接错位）
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
           "-i", str(list_file), "-c:a", "libmp3lame", "-b:a", "128k",
           "-ar", "24000", "-ac", "1", str(out)]
    subprocess.run(cmd, check=True)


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

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    engine = str(cfg.get("tts", {}).get("engine", "edge")).lower()
    az = cfg.get("azure_speech", {})
    has_key = bool((os.environ.get("SPEECH_KEY") or "").strip()
                   or str(az.get("key", "")).strip())
    if engine == "azure" and not has_key:
        print("[tts] 缺少 Azure 密钥，回退 edge-tts", flush=True)
        engine = "edge"
    ensure_cache(seg_folder, cfg, engine)

    if engine == "azure":
        synth_all_azure(segments, seg_folder, cfg, day, ffmpeg)
    else:
        asyncio.run(synth_all(
            segments, seg_folder,
            cfg.get("voice", "zh-CN-YunxiNeural"),
            cfg.get("rate", "+8%"),
            cfg.get("pitch", "+0Hz"),
            cfg.get("prosody"),
        ))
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
