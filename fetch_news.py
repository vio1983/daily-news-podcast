#!/usr/bin/env python3
"""抓取前一天的国内/国际新闻，生成候选列表。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import feedparser
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
BASE = "https://www.chinanews.com.cn"
SCROLL = BASE + "/scroll-news/news{page}.html"
RSS = {
    "domestic": [
        BASE + "/rss/china.xml",
        BASE + "/rss/finance.xml",
        BASE + "/rss/society.xml",
        BASE + "/rss/importnews.xml",
    ],
    "international": [BASE + "/rss/world.xml"],
}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
ALLOWED_LABELS = {"时政", "国际", "财经", "社会", "教育", "文化", "湾区", "一带一路", "理论", "健康"}
BLOCKED_LABELS = {"视频", "图片", "体育", "娱乐"}
DSKB_BASE = "https://mdaily.hangzhou.com.cn/dskb/{y}/{m:02d}/{d:02d}/"
DSKB_BOARDS = ("中国新闻", "很短很新鲜", "财经新闻", "国际新闻", "世界新闻", "浙江新闻")
DSKB_SKIP_TITLES = ("天气预报", "开奖公告", "彩票", "本报地址")
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def target_date(override: str | None = None) -> dt.date:
    if override:
        return dt.date.fromisoformat(override)
    return (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date()


def year_for(day: dt.date, month: int) -> int:
    if day.month == 1 and month == 12:
        return day.year - 1
    if day.month == 12 and month == 1:
        return day.year + 1
    return day.year


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text or "").strip()


def clean_summary(text: str) -> str:
    text = re.sub(r"^[\s\u3000]*(?:中新社|中新网|新华社)?\s*[\u4e00-\u9fa5]{0,8}\s*\d{1,2}月\d{1,2}日电[，, ]?", "", text)
    text = re.sub(r"[（(](?:记者|通讯员)[^）)]{0,30}[）)]", "", text)
    text = re.sub(r"^[\s\u3000]*(?:央视网消息|新华社消息|中新网消息)[：:]?", "", text)
    text = re.sub(r"[（(]完[）)]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \u3000")


def fetch_scroll(day: dt.date, max_pages: int = 45) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    older_seen = False
    for page in range(1, max_pages + 1):
        try:
            r = requests.get(SCROLL.format(page=page), headers=HEADERS, timeout=15)
            r.raise_for_status()
            r.encoding = "utf-8"
        except Exception as exc:
            print(f"[scroll] page {page} failed: {exc}", file=sys.stderr)
            break
        soup = BeautifulSoup(r.text, "lxml")
        lis = soup.select("div.content_list li")
        if not lis:
            break
        page_has_target = False
        for li in lis:
            a = li.select_one("div.dd_bt a")
            tm = li.select_one("div.dd_time")
            lm = li.select_one("div.dd_lm")
            if not (a and tm and lm):
                continue
            title = a.get_text(strip=True)
            label = lm.get_text(strip=True).strip("[]")
            raw_time = tm.get_text(strip=True)
            m = re.search(r"(\d{1,2})-(\d{1,2})\s+(\d{2}:\d{2})", raw_time)
            if not m or not title:
                continue
            month, dom, hm = int(m.group(1)), int(m.group(2)), m.group(3)
            try:
                pub = dt.date(year_for(day, month), month, dom)
            except ValueError:
                continue
            if pub > day:
                continue
            if pub < day:
                older_seen = True
                continue
            page_has_target = True
            if label in BLOCKED_LABELS or label not in ALLOWED_LABELS:
                continue
            key = normalize(title)
            if not key or key in seen:
                continue
            seen.add(key)
            href = urllib.parse.urljoin(BASE, a.get("href", ""))
            section = "international" if label == "国际" or "/gj/" in href else "domestic"
            items.append({
                "title": title,
                "url": href,
                "label": label,
                "section": section,
                "time": f"{hm}",
                "source": "中国新闻网",
                "summary": "",
            })
        if older_seen and not page_has_target:
            break
        time.sleep(0.1)
    return items


def fetch_rss(day: dt.date) -> list[dict]:
    items: list[dict] = []
    for section, feeds in RSS.items():
        for url in feeds:
            try:
                parsed = feedparser.parse(url, agent=HEADERS["User-Agent"])
            except Exception as exc:
                print(f"[rss] {url} failed: {exc}", file=sys.stderr)
                continue
            for entry in parsed.entries[:80]:
                tp = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
                if not tp:
                    continue
                pub = dt.date(*tp[:3])
                if pub != day:
                    continue
                title = (entry.get("title") or "").strip()
                link = (entry.get("link") or "").strip()
                if not title or not link:
                    continue
                raw = entry.get("summary") or ""
                summary = clean_summary(BeautifulSoup(raw, "lxml").get_text(" "))
                items.append({
                    "title": title,
                    "url": link,
                    "label": "国际" if section == "international" else "时政",
                    "section": section,
                    "time": "",
                    "source": "中国新闻网",
                    "summary": summary,
                })
    return items


def load_source_config() -> dict:
    try:
        return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch_dskb(day: dt.date, cfg: dict) -> list[dict]:
    """都市快报数字报（杭州网）：按版面过滤，只取全国性/国际性版面。"""
    scfg = cfg.get("dskb", {})
    if not scfg.get("enabled", True):
        return []
    boards = tuple(scfg.get("boards", DSKB_BOARDS))
    max_items = int(scfg.get("max_items", 25))
    base = DSKB_BASE.format(y=day.year, m=day.month, d=day.day)
    page = f"article_list_{day.year}{day.month:02d}{day.day:02d}.html"
    try:
        r = requests.get(base + page, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"[dskb] list {r.status_code} for {day}", file=sys.stderr)
            return []
        r.encoding = "utf-8"
    except Exception as exc:
        print(f"[dskb] list failed: {exc}", file=sys.stderr)
        return []

    soup = BeautifulSoup(r.text, "lxml")
    picked: list[dict] = []
    board = ""
    for el in soup.select("div.title, a[href*=article_detail]"):
        if el.name == "div":
            board = el.get_text(" ", strip=True)
            continue
        title = el.get_text(" ", strip=True)
        href = el.get("href", "")
        if not title or not href or not any(b in board for b in boards):
            continue
        if any(k in title for k in DSKB_SKIP_TITLES):
            continue
        international = "很短很新鲜" in board or "国际" in board or "世界" in board
        picked.append({
            "title": re.sub(r"\s+", " ", title).strip(),
            "url": urllib.parse.urljoin(base, href),
            "board": re.sub(r"^第[A-Za-z]?\d+版\s*[：:]?\s*", "", board).strip(),
            "label": "国际" if international else ("财经" if "财经" in board else "时政"),
            "section": "international" if international else "domestic",
            "time": "",
            "source": "都市快报",
            "summary": "",
        })
        if len(picked) >= max_items:
            break
    print(f"[dskb] {len(picked)} articles from allowed boards")
    return picked


# 文首「栏目 / 眉题 + 记者、通讯员等署名」行的识别规则。
# 只在正文开始前连续剔除，正文里出现的「记者」等字样一律保留。
BYLINE_LEAD = re.compile(
    r"^(?:记者|通讯员|特约记者|见习记者|实习生|摄影|摄像|"
    r"讲述人|口述|整理|采写|撰文|编辑|责编|统筹|校对|来源|栏目|版面)"
)
SENTENCE_END = "。！？；!?;"


def _is_head_line(line: str) -> bool:
    """判断是否为正文开始前的栏目 / 眉题行或记者、通讯员署名行。"""
    compact = re.sub(r"\s+", "", line)
    if not compact:
        return True
    # 带句末标点的行一定是正文，不再参与头部识别
    if any(ch in line for ch in SENTENCE_END):
        return False
    # 署名行：含「（记者 XXX）」「通讯员 A B C」等多姓名形式
    if len(compact) <= 40 and (BYLINE_LEAD.match(compact)
                               or re.fullmatch(r"[（(](?:记者|通讯员|摄影)[^）)]{0,30}[）)]", compact)):
        return True
    # 无句读的短行视为栏目名 / 眉题（如「班主任日记」「狮子热点关注」）
    if len(compact) <= 30 and not any(ch in line for ch in "，,、：:"):
        return True
    return False


def clean_dskb_body(text: str) -> str:
    """去掉文首栏目名与记者/通讯员署名，完整保留正文全部段落，不截断、不摘要。

    text 按原文段落用换行分隔。只有正文开始之前的连续头部行会被剔除，
    一旦遇到第一行正文立即停止，之后所有段落一律原样保留（含小标题、短段落）。
    """
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    i = 0
    while i < len(lines) and i < 8 and _is_head_line(lines[i]):
        i += 1
    paras = []
    for line in lines[i:]:
        line = re.sub(r"全文如下[：:]?", "", line)
        line = re.sub(r"[（(]完[）)]", "", line)
        line = re.sub(r"[（(][^）)]{0,12}[左右][）)]", "", line)  # 图片方位说明
        line = re.sub(r"\s+", " ", line).strip(" ，,、")
        if line:
            paras.append(line)
    return " ".join(paras)


def enrich_dskb(item: dict) -> dict:
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=12)
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "lxml")
        body = soup.select_one("div.content")
        if body:
            # 逐段读取原文段落，用换行保留段落边界供文首署名识别；
            # 不按字数截断、不摘要、不丢弃任何正文段落。
            paras = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
                     for p in body.select("p")]
            if not any(paras):
                paras = [body.get_text("\n", strip=True)]
            text = "\n".join(p for p in paras if p)
            cleaned = clean_dskb_body(text)
            if cleaned:
                item["summary"] = cleaned
    except Exception as exc:
        print(f"[dskb] article {item['url']} failed: {exc}", file=sys.stderr)
    time.sleep(0.05)
    return item


def enrich(item: dict) -> dict:
    """抓取正文全文；RSS 自带的摘要只作为抓不到正文时的兜底。"""
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=12)
        r.raise_for_status()
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "lxml")
        body = soup.select_one("div.left_zw") or soup.select_one("div.content_desc")
        if body:
            paras = [clean_summary(p.get_text(" ", strip=True)) for p in body.select("p")]
            # 只跳过空段与图注，短段落、小标题同样保留，不按字数截断
            paras = [p.strip() for p in paras if p.strip() and not p.startswith("图为")]
            if paras:
                item["summary"] = " ".join(paras)
    except Exception as exc:
        print(f"[article] {item['url']} failed: {exc}", file=sys.stderr)
    time.sleep(0.05)
    return item


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    ap.add_argument("--max-candidates", type=int, default=120)
    args = ap.parse_args()
    day = target_date(args.date)
    cfg = load_source_config()

    cn_cfg = cfg.get("chinanews", {})
    dskb = fetch_dskb(day, cfg)
    if cn_cfg.get("enabled", True):
        items = fetch_scroll(day)
        print(f"[fetch] scroll items: {len(items)}")
        items.extend(fetch_rss(day))
        print(f"[fetch] after rss: {len(items)}")
        items.extend(dskb)
    else:
        print("[fetch] chinanews disabled (dskb only)")
        items = list(dskb)
        if not items and cn_cfg.get("fallback_if_dskb_empty", True):
            print("[fetch] dskb empty -> fallback to chinanews", file=sys.stderr)
            items = fetch_scroll(day)
            items.extend(fetch_rss(day))
    print(f"[fetch] total raw: {len(items)}")

    dedup: dict[str, dict] = {}
    for it in items:
        key = normalize(it["title"])[:14]
        if key and key not in dedup:
            dedup[key] = it
    all_items = list(dedup.values())
    # 数字报是补充源，放到截断前列，避免被中新网候选挤掉
    dskb_items = [x for x in all_items if x.get("source") == "都市快报"]
    other_items = [x for x in all_items if x.get("source") != "都市快报"]
    items = (dskb_items + other_items)[: args.max_candidates]

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(enrich_dskb if it.get("source") == "都市快报" else enrich, it)
                   for it in items]
        for f in as_completed(futures):
            f.result()

    items = [it for it in items if len(it.get("summary", "")) >= 45]
    items.sort(key=lambda x: (x["section"] != "international", x.get("time", "")))
    out = ROOT / "data" / day.isoformat() / "candidates.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "date": day.isoformat(),
        "generated_at": dt.datetime.now(CN_TZ).isoformat(timespec="seconds"),
        "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[fetch] usable {len(items)} items -> {out}")
    return 0 if items else 2


if __name__ == "__main__":
    raise SystemExit(main())
