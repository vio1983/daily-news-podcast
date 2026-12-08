#!/usr/bin/env python3
"""只读：打印声音列表当前所有单集标题 + 发布状态。"""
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
        ctx = b.new_context(storage_state=state, viewport={"width": 1500, "height": 1000})
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        fr = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        fr.evaluate(
            """() => {const els=[...document.querySelectorAll('div,span,li,a')]
                .filter(e=>e.children.length===0 && e.textContent.trim()==='声音');
                if(els.length) els[0].click();}"""
        )
        page.wait_for_timeout(5000)
        txt = fr.locator("body").inner_text()
        keep = [l.strip() for l in txt.splitlines()
                if "播报" in l or "审核" in l or "发布" in l or "播放" in l]
        for l in keep[:30]:
            print(l[:80])
        page.screenshot(path="logs/sound_list_now.png", full_page=True)
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
