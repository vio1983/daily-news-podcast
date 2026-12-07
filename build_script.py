#!/usr/bin/env python3
"""从候选新闻中挑选条目，生成可播报的分段脚本。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))
WEEK = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def spoken(text: str) -> str:
    text = re.sub(r"[【】\[\]《》〈〉“”\"'‘’｜|＋+]", "", text or "")
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def news_text(it: dict, n: int, seen: set[str]) -> str | None:
    title = spoken(it["title"])
    key = re.sub(r"\s+", "", title)[:14]
    if not key or key in seen:
        return None
    seen.add(key)
    summary = spoken(it.get("summary", ""))
    if summary.startswith(title):
        summary = summary[len(title):].lstrip("。，, ")
    return f"第{n}条，{title}。{summary}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    args = ap.parse_args()
    cfg = load_config()
    day = (dt.date.fromisoformat(args.date) if args.date
           else (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date())
    data = json.loads((ROOT / "data" / day.isoformat() / "candidates.json").read_text(encoding="utf-8"))
    items = data["items"]
    max_items = int(cfg.get("max_items", 24))

    weight = {"时政": 5, "国际": 5, "财经": 4, "社会": 3, "重要": 4, "一带一路": 3, "湾区": 2,
              "教育": 2, "文化": 1, "健康": 2, "理论": 1}
    for it in items:
        it["_score"] = weight.get(it.get("label", ""), 2) + min(len(it.get("summary", "")), 260) / 300
    domestic = sorted([x for x in items if x["section"] == "domestic"], key=lambda x: -x["_score"])[: max_items]
    international = sorted([x for x in items if x["section"] == "international"], key=lambda x: -x["_score"])[: max_items]

    today = day + dt.timedelta(days=1)
    intro = (f"各位听众，早上好。今天是{today.year}年{today.month}月{today.day}日，"
             f"{WEEK[today.weekday()]}。这里是每日新闻速览。"
             f"接下来为您梳理昨天，{day.month}月{day.day}日的国内与国际重要新闻。")
    outro = "以上就是本次每日新闻速览的全部内容。感谢您的收听，我们明天再见。"

    segments: list[dict] = [{"id": 0, "kind": "intro", "section": "none", "title": "片头", "url": "", "text": intro}]
    segments.append({"id": 1, "kind": "header", "section": "domestic", "title": "国内新闻", "url": "", "text": "首先来看国内新闻。"})
    n = 0
    seen: set[str] = set()
    for it in domestic:
        text = news_text(it, n + 1, seen)
        if not text:
            continue
        n += 1
        segments.append({
            "id": len(segments), "kind": "news", "section": "domestic",
            "title": it["title"], "url": it["url"], "text": text,
        })
    segments.append({"id": len(segments), "kind": "header", "section": "international", "title": "国际新闻", "url": "", "text": "接下来是国际新闻。"})
    for it in international:
        text = news_text(it, n + 1, seen)
        if not text:
            continue
        n += 1
        segments.append({
            "id": len(segments), "kind": "news", "section": "international",
            "title": it["title"], "url": it["url"], "text": text,
        })
    segments.append({"id": len(segments), "kind": "outro", "section": "none", "title": "片尾", "url": "", "text": outro})

    folder = ROOT / "data" / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "script.json").write_text(json.dumps({
        "date": day.isoformat(), "segments": segments,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "script.txt").write_text("\n\n".join(s["text"] for s in segments), encoding="utf-8")
    print(f"[script] {len(segments)} segments, {len(domestic)} domestic, {len(international)} international")
    return 0 if len(segments) > 5 else 2


if __name__ == "__main__":
    raise SystemExit(main())
