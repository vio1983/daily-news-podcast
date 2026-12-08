#!/usr/bin/env python3
"""一次性脚本：把已发布单集的标题改成新命名规则。

用法：.venv/Scripts/python.exe rename_episodes.py
"""
from __future__ import annotations

import datetime as dt
import os

import naming

TARGETS = {
    "每日新闻速览 2026-12-07": dt.date(2026, 12, 7),
    "每日新闻速览 2026-12-06": dt.date(2026, 12, 6),
}


def opus_frame(page):
    for f in page.frames:
        if "anchor-opus/opus" in f.url:
            return f
    return None


def open_sound_tab(page):
    fr = opus_frame(page)
    fr.evaluate(
        """() => {const els=[...document.querySelectorAll('div,span,li,a')]
            .filter(e=>e.children.length===0 && e.textContent.trim()==='声音');
            if(els.length) els[0].click();}"""
    )
    page.wait_for_timeout(5000)


def main() -> int:
    from playwright.sync_api import sync_playwright

    state = os.path.join(os.path.dirname(__file__), "config", "ximalaya_cookies.json")
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": True}
    if proxy:
        launch["proxy"] = {"server": proxy}

    with sync_playwright() as pw:
        b = pw.chromium.launch(**launch)
        ctx = b.new_context(storage_state=state, viewport={"width": 1500, "height": 1100})
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(7000)
        open_sound_tab(page)

        for old, day in TARGETS.items():
            new = naming.episode_title(day)
            page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(6000)
            open_sound_tab(page)
            fr = opus_frame(page)
            res = fr.evaluate(
                """(oldTitle) => {
                    const nodes=[...document.querySelectorAll('*')]
                        .filter(e=>e.children.length===0 && e.textContent.trim()===oldTitle);
                    if(!nodes.length) return 'notitle';
                    let row=nodes[0];
                    for(let i=0;i<8 && row.parentElement;i++){ row=row.parentElement;
                        const btns=[...row.querySelectorAll('div,span,button,a')]
                            .filter(e=>e.children.length===0 && e.textContent.trim()==='编辑');
                        if(btns.length){ btns[0].click(); return 'clicked'; } }
                    return 'nobtn';
                }""",
                old,
            )
            print(f"[{old}] 点击编辑: {res}")
            page.wait_for_timeout(8000)

            edit = None
            for _ in range(8):
                edit = next((f for f in page.frames if "sound/edit" in f.url), None)
                if edit:
                    break
                page.wait_for_timeout(1500)
            if edit is None:
                print("  未进入编辑页")
                continue

            filled = False
            inputs = edit.locator("input[type=text]")
            for i in range(inputs.count()):
                el = inputs.nth(i)
                try:
                    if el.is_visible() and (el.input_value() or "").strip() == old:
                        el.fill(new)
                        filled = True
                        break
                except Exception:
                    continue
            print(f"  写入标题: {filled} -> {new}")

            clicked = False
            for btn in edit.locator("button").all():
                try:
                    label = (btn.inner_text() or "").replace(" ", "").strip()
                    if label in ("保存", "保存并发布") and btn.is_visible():
                        btn.click(timeout=8000)
                        clicked = True
                        break
                except Exception:
                    continue
            print(f"  点击保存: {clicked}")
            page.wait_for_timeout(7000)

        # 回读
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(7000)
        open_sound_tab(page)
        text = opus_frame(page).locator("body").inner_text()
        print("=== 回读单集标题 ===")
        for line in [l.strip() for l in text.splitlines() if "播报" in l or "速览" in l]:
            print("  ", line[:70])
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
