#!/usr/bin/env python3
"""从候选新闻中挑选条目，生成可播报的分段脚本。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

import naming
import weather

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))
WEEK = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def spoken(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text or "")
    # 去掉不朗读的符号：@ # 【】《》引号、竖线、表情等
    text = re.sub(r"[@#＃＠﹟]", "", text)
    text = re.sub(r"[【】\[\]《》〈〉“”\"'‘’｜|＋+]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = re.sub(r"[℃]", "度", text)
    text = re.sub(r"[，,]{2,}", "，", text)
    text = re.sub(r"[。．.]{2,}", "。", text)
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
    sep = "" if title and title[-1] in "。！？?!；;…" else "。"
    return f"{title}{sep}{summary}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    args = ap.parse_args()
    cfg = load_config()
    day = (dt.date.fromisoformat(args.date) if args.date
           else (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date())
    data = json.loads((ROOT / "data" / day.isoformat() / "candidates.json").read_text(encoding="utf-8"))
    items = data["items"]
    max_items = int(cfg.get("max_items", 15))
    budget = cfg.get("duration_budget", {})
    budget_on = bool(budget.get("enabled", False))
    target_sec = float(budget.get("target_minutes", 10)) * 60
    # 290 字/分钟是从 2026-12-08 实测日志校准：3984 字 + 17 次段间静音 = 824.6 秒
    cpm = float(budget.get("chars_per_minute", 290))
    pause_sec = float(cfg.get("pause_seconds", 0.6))

    # 片头/天气都用「发布日期」，与单集标题里的日期保持同一天；
    # 报纸日只用来定位素材，不再对外播报。
    today = naming.publish_day(day)
    # 片头只报日期星期，日期之后的说明性内容一律去掉
    intro = (f"各位听众，早上好。今天是{today.year}年{today.month}月{today.day}日，"
             f"{WEEK[today.weekday()]}。")
    outro = f"以上就是今天的{naming.album_name(cfg)}。感谢您的收听，我们明天再见。"

    weight = {"时政": 5, "国际": 5, "财经": 4, "社会": 3, "重要": 4, "一带一路": 3, "湾区": 2,
              "教育": 2, "文化": 1, "健康": 2, "理论": 1}
    for it in items:
        it["_score"] = weight.get(it.get("label", ""), 2) + min(len(it.get("summary", "")), 260) / 300

    # 「很短很新鲜」（国际短讯）固定排在最后，条数上限优先让给其它版面。
    brief_board = cfg.get("dskb", {}).get("brief_board", "很短很新鲜")
    is_brief = lambda x: (x.get("board") or "") == brief_board
    main_items = sorted([x for x in items if not is_brief(x)], key=lambda x: -x["_score"])
    brief_items = [x for x in items if is_brief(x)]
    selected_items = main_items[:max_items]

    def item_chars(it: dict) -> int:
        """估算一条新闻播报字数（标题 + 分隔句号 + 正文），不去重以免误减。"""
        return len(spoken(it["title"])) + len(spoken(it.get("summary", ""))) + 2

    def est_seconds(n_news: int, total_chars: int) -> float:
        # 片头 + 天气 + 片尾 + n_news 条新闻 => n_news+3 段，段间静音 n_news+2 次
        return total_chars / cpm * 60 + (n_news + 2) * pause_sec

    fixed_chars = len(intro) + len(outro) + (60 if cfg.get("weather", {}).get("enabled", True) else 0)
    total_chars = fixed_chars + sum(item_chars(x) for x in selected_items)
    est = est_seconds(len(selected_items), total_chars)

    if budget_on:
        # 主新闻已凑够目标时长就不再用短讯补数；不足时逐条补到刚达标即停。
        # 主新闻的选取与排序保持原样，只调整「补足」这一步。
        for b in brief_items:
            if est >= target_sec or len(selected_items) >= max_items:
                break
            selected_items.append(b)
            total_chars += item_chars(b)
            est = est_seconds(len(selected_items), total_chars)
    else:
        selected_items += brief_items[: max(0, max_items - len(selected_items))]

    print(f"[script] order: main {len([x for x in selected_items if not is_brief(x)])} + "
          f"brief {len([x for x in selected_items if is_brief(x)])} = {len(selected_items)} "
          f"(cap {max_items}) | ~{est:.0f}s / target {target_sec:.0f}s | "
          f"budget {'on' if budget_on else 'off'}")

    # 不区分国内/国际栏目：所有条目按打分顺序平铺，片头（含天气）之后直接进新闻
    segments: list[dict] = [{"id": 0, "kind": "intro", "section": "none", "title": "片头", "url": "", "text": intro}]

    # 片头之后插入杭州当日天气
    if cfg.get("weather", {}).get("enabled", True):
        w = weather.hangzhou_today(today)
        if w:
            segments.append({
                "id": len(segments), "kind": "weather", "section": "none",
                "title": f"天气 {w.get('ymd', '')}".strip(), "url": "", "text": w["text"],
            })
            print(f"[script] weather: {w['text']}")
        else:
            print("[script] weather unavailable, skipped")
    n = 0
    seen: set[str] = set()
    for it in selected_items:
        text = news_text(it, n + 1, seen)
        if not text:
            continue
        n += 1
        segments.append({
            "id": len(segments), "kind": "news", "section": it["section"],
            "title": it["title"], "url": it["url"], "text": text,
        })
    segments.append({"id": len(segments), "kind": "outro", "section": "none", "title": "片尾", "url": "", "text": outro})

    folder = ROOT / "data" / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "script.json").write_text(json.dumps({
        "date": day.isoformat(), "segments": segments,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "script.txt").write_text("\n\n".join(s["text"] for s in segments), encoding="utf-8")
    print(f"[script] {len(segments)} segments, {n} news")
    return 0 if len(segments) >= 4 else 2


if __name__ == "__main__":
    raise SystemExit(main())
