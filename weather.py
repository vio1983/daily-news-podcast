#!/usr/bin/env python3
"""获取杭州当日天气，生成一句可播报的口播文案。

数据源：t.weather.itboy.net（免费公开接口，无需 key）。
任何异常都返回 None，不阻断主流程。
"""
from __future__ import annotations

import datetime as dt
import re

import requests

API = "http://t.weather.itboy.net/api/weather/city/101210101"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def _num(text: str) -> str:
    m = re.search(r"\d+", text or "")
    return m.group(0) if m else ""


def _temp(text: str) -> str:
    """'高温 14℃' -> '14'"""
    return _num(text)


def hangzhou_today(day: dt.date | None = None) -> dict | None:
    """返回 {'text': 播报文案, 'ymd': 预报日期}，失败返回 None。"""
    day = day or dt.datetime.now(CN_TZ).date()
    try:
        r = requests.get(API, headers=HEADERS, timeout=12)
        r.raise_for_status()
        data = r.json()
    except Exception:
        return None

    body = data.get("data") or {}
    forecast = body.get("forecast") or []
    if not forecast:
        return None

    target = next((f for f in forecast if f.get("ymd") == day.isoformat()), None)
    if target is None:
        target = forecast[0]

    kind = (target.get("type") or "").strip()
    high = _temp(target.get("high", ""))
    low = _temp(target.get("low", ""))
    wind = (target.get("fx") or "").strip()
    level = (target.get("fl") or "").strip()
    quality = (body.get("quality") or "").strip()
    notice = (target.get("notice") or "").strip()
    now = body.get("wendu") or ""
    now = _num(now) if now else ""

    parts = ["先说天气。", "杭州今天"]
    parts.append(kind if kind else "天气平稳")
    if now:
        parts.append(f"，现在{now}度")
    if high and low:
        parts.append(f"，白天最高{high}度，最低{low}度")
    elif high:
        parts.append(f"，最高{high}度")
    if wind and level:
        parts.append(f"，{wind}{level}")
    if quality:
        parts.append(f"，空气质量{quality}")
    parts.append("。")
    text = "".join(parts)
    if notice:
        text += notice if notice.endswith(("。", "！", "!")) else notice + "。"

    return {"text": text, "ymd": target.get("ymd", "")}


if __name__ == "__main__":
    print(hangzhou_today())
