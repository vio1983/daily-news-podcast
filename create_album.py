#!/usr/bin/env python3
"""在喜马拉雅创作者中心创建免费专辑。"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "config" / "ximalaya_cookies.json"
COVER = ROOT / "assets" / "daily_news_cover.png"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="每日新闻")
    ap.add_argument("--category", default="热点")
    ap.add_argument("--intro", default="每天早上六点更新一档杭州每日新闻，男女双主播轮流播报。杭州当日天气、本地新鲜事覆盖教育、健康、生活服务与城市动态；素材来自都市快报数字报，全文播读、不截断不摘要，条数与时长随当日新闻量而定。")
    args = ap.parse_args()
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": True}
    if proxy:
        launch["proxy"] = {"server": proxy}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(storage_state=str(STATE))
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/createAlbum", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        f = next((x for x in page.frames if "album/createFree" in x.url), None)
        if f is None:
            print("[album] 未找到创建专辑表单", file=sys.stderr)
            return 2

        f.locator("input#title").fill(args.name)
        f.locator(".xui-select-input").first.click()
        page.wait_for_timeout(600)
        f.locator(".xui-select-options_item").filter(has_text=args.category).first.click()
        page.wait_for_timeout(600)

        if COVER.exists():
            f.locator('input[type=file]').first.set_input_files(str(COVER))
            page.wait_for_timeout(3000)
            sure = f.locator("button.anchor-cropper-bottom-surebtn")
            if sure.count():
                sure.first.click()
                page.wait_for_timeout(2000)

        if f.locator("text=热点分类").count():
            f.locator("text=热点分类").first.click()
            page.wait_for_timeout(1000)
        tag = f.locator(".xui-tag1:visible").filter(has_text="国际").first
        if tag.count():
            tag.click()
            page.wait_for_timeout(600)
        f.locator("input#customTitle").fill("杭州天气＋本地新闻，双主播全文播报")

        visible = f.locator("textarea:visible").first
        if visible.count():
            visible.fill(args.intro)
        elif f.child_frames:
            f.child_frames[0].locator("body").click(force=True)
            page.keyboard.insert_text(args.intro)

        cb = f.locator('input[type=checkbox]').first
        if cb.count() and not cb.is_checked():
            cb.check()

        btn = f.locator('button:has-text("确认创建")').first
        page.wait_for_timeout(1000)
        if btn.is_disabled():
            html = f.locator("body").inner_text()[:800]
            print(f"[album] 确认创建按钮仍不可用：{html}", file=sys.stderr)
            page.screenshot(path=str(ROOT / "logs" / "create_album_fail.png"), full_page=True)
            return 2
        btn.click()
        print("[album] 已提交创建，等待结果", flush=True)
        for _ in range(20):
            page.wait_for_timeout(1000)
            txt = page.locator("body").inner_text()
            if args.name in txt or "成功" in txt:
                break

        verify = ctx.new_page()
        verify.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=45000)
        verify.wait_for_timeout(6000)
        found = False
        for fr in verify.frames:
            if "anchor-opus/opus" in fr.url:
                found = args.name in fr.locator("body").inner_text()
                break
        browser.close()
        print(f"[album] created={found} name={args.name}")
        return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
