#!/usr/bin/env python3
"""只读检查：把喜马拉雅创作中心「专辑管理」里的真实标题/卖点/简介读出来。"""
from __future__ import annotations

import os
import re

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(ROOT, "config", "ximalaya_cookies.json")


def main() -> int:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": True}
    if proxy:
        launch["proxy"] = {"server": proxy}

    with sync_playwright() as pw:
        b = pw.chromium.launch(**launch)
        ctx = b.new_context(storage_state=STATE, viewport={"width": 1500, "height": 1100})
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/opus/albumMgr", wait_until="domcontentloaded",
                  timeout=60000)
        page.wait_for_timeout(9000)

        print("frames:")
        for f in page.frames:
            print("  -", f.url[:120])

        target = None
        for f in page.frames:
            if "albumMgr" in f.url:
                target = f
                break
        if target is None:
            target = next((f for f in page.frames if "anchor-opus" in f.url), None)

        if target is not None:
            txt = target.locator("body").inner_text()
            print("\n=== 专辑页正文（前 1500 字）===")
            print(txt[:1500])
        page.screenshot(path="logs/album_check.png", full_page=True)
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
