#!/usr/bin/env python3
"""统一命名：专辑名、单集标题、音频文件名、单集简介。

改名字只改 config.json 的 ximalaya.album_name / title_template / album_description，
synthesize.py 与 publish.py 都从这里取，避免多处硬编码。
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))
WEEK = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
DEFAULT_ALBUM = "杭州每日新闻"
DEFAULT_TEMPLATE = "{name} {month}月{day}日（{week}）"
DEFAULT_DESC = (
    "每天早上六点更新一档杭州每日新闻，男女双主播轮流播报：天气、杭州本地新鲜事、教育健康与生活提示。"
    "素材来自都市快报数字报，按原文全文播读、不截断不摘要；条数与时长随当日新闻量而定。"
)


def load_config() -> dict:
    try:
        return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def album_name(cfg: dict | None = None) -> str:
    cfg = cfg if cfg is not None else load_config()
    return (cfg.get("ximalaya", {}) or {}).get("album_name") or DEFAULT_ALBUM


def album_description(cfg: dict | None = None) -> str:
    cfg = cfg if cfg is not None else load_config()
    return (cfg.get("ximalaya", {}) or {}).get("album_description") or DEFAULT_DESC


def publish_day(news_day: dt.date, now: dt.datetime | None = None) -> dt.date:
    """发布日期：标题/简介里显示的日期。

    流水线在报纸日的次日上午 6 点跑，所以发布日通常是 news_day + 1；
    但若在报纸当天的傍晚手动补跑（数字报 16:00 上线），发布日就是当天。
    两者都用「运行当天」判断，早于新闻日期时才回退到次日。
    """
    today = (now or dt.datetime.now(CN_TZ)).date()
    return today if today > news_day else news_day + dt.timedelta(days=1)


def episode_title(day: dt.date, cfg: dict | None = None,
                  pub_day: dt.date | None = None) -> str:
    """单集标题。day = 新闻日期（报纸日），pub_day = 发布日期（标题里显示的日期）。"""
    cfg = cfg if cfg is not None else load_config()
    tpl = (cfg.get("ximalaya", {}) or {}).get("title_template") or DEFAULT_TEMPLATE
    d = pub_day or publish_day(day)
    try:
        return tpl.format(
            name=album_name(cfg), year=d.year, month=d.month, day=d.day,
            week=WEEK[d.weekday()],
        )
    except Exception:
        return f"{album_name(cfg)} {d.month}月{d.day}日"


def audio_file(day: dt.date, cfg: dict | None = None) -> Path:
    safe = re.sub(r'[\\/:*?"<>|]', "", album_name(cfg))
    return ROOT / "audio" / f"{day.isoformat()}_{safe}.mp3"


def episode_desc(day: dt.date, manifest: dict | None = None, cfg: dict | None = None,
                 pub_day: dt.date | None = None) -> str:
    """单集简介：发布日期 + 条数时长 + 今日天气（取自 script.json）+ 素材说明。"""
    manifest = manifest or {}
    d = pub_day or publish_day(day)
    lines = []
    head = f"{d.month}月{d.day}日 {WEEK[d.weekday()]}，{album_name(cfg)}。"
    count = manifest.get("news_count")
    minutes = round(float(manifest.get("duration_seconds", 0)) / 60)
    if count:
        head += f"本期 {count} 条，约 {minutes} 分钟。"
    lines.append(head)

    script_path = ROOT / "data" / day.isoformat() / "script.json"
    try:
        segs = json.loads(script_path.read_text(encoding="utf-8")).get("segments", [])
        weather = next((s["text"] for s in segs if s.get("kind") == "weather"), "")
        if weather:
            lines.append(weather.replace("先说天气。", "今日天气：").replace("现在", "早晨"))
    except Exception:
        pass

    lines.append("素材：都市快报数字报。每天早上六点更新。")
    return "\n".join(lines)
