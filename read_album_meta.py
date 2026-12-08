#!/usr/bin/env python3
"""只读回读：打开专辑编辑页，打印当前的 专辑名 / 卖点 / 简介，不做修改。"""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    from playwright.sync_api import sync_playwright

    state = os.path.join(ROOT, "config", "ximalaya_cookies.json")
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": True}
    if proxy:
        launch["proxy"] = {"server": proxy}

    with sync_playwright() as pw:
        b = pw.chromium.launch(**launch)
        ctx = b.new_context(storage_state=state, viewport={"width": 1500, "height": 1200})
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        fr = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        fr.get_by_text("编辑", exact=True).first.click(timeout=20000)
        page.wait_for_timeout(8000)
        form = None
        for _ in range(12):
            form = next((f for f in page.frames if "albumMgr" in f.url), None)
            if form:
                break
            page.wait_for_timeout(1500)
        if form is None:
            print("没拿到编辑表单")
            return 2

        if not form.locator("#title").first.is_visible():
            form.get_by_text("修改", exact=True).first.click(timeout=10000)
            page.wait_for_timeout(3000)

        print("专辑名:", form.locator("#title").first.input_value())
        print("卖点:", form.locator("#customTitle").first.input_value())
        for cf in form.child_frames:
            try:
                t = cf.locator("body").inner_text().strip()
                if t:
                    print("简介:", t.replace("\n", " / "))
                    break
            except Exception:
                continue
        # 分类 / 标签
        print("--- 表单正文片段 ---")
        print(form.locator("body").inner_text()[:800])
        page.screenshot(path="logs/album_readback.png", full_page=True)
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
