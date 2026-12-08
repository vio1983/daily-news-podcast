#!/usr/bin/env python3
"""把某一条已发布单集的标题改成「发布日期」版本。

用法：.venv/Scripts/python.exe rename_one.py "旧标题" "新标题"
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def opus_frame(page):
    return next((f for f in page.frames if "anchor-opus/opus" in f.url), None)


def open_sound_tab(page):
    opus_frame(page).evaluate(
        """() => {const els=[...document.querySelectorAll('div,span,li,a')]
            .filter(e=>e.children.length===0 && e.textContent.trim()==='声音');
            if(els.length) els[0].click();}"""
    )
    page.wait_for_timeout(5000)


def main() -> int:
    from playwright.sync_api import sync_playwright

    if len(sys.argv) != 3:
        print('用法: rename_one.py "旧标题" "新标题"')
        return 2
    old, new = sys.argv[1], sys.argv[2]
    print("旧:", old, "-> 新:", new)

    state = os.path.join(ROOT, "config", "ximalaya_cookies.json")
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
        print("点击编辑:", res)
        if res != "clicked":
            page.screenshot(path="logs/rename_one_fail.png", full_page=True)
            return 1
        page.wait_for_timeout(8000)

        edit = None
        for _ in range(10):
            edit = next((f for f in page.frames if "sound/edit" in f.url), None)
            if edit:
                break
            page.wait_for_timeout(1500)
        if edit is None:
            print("未进入编辑页")
            page.screenshot(path="logs/rename_one_fail.png", full_page=True)
            return 1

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
        print("写入标题:", filled)
        page.wait_for_timeout(800)
        page.screenshot(path="logs/rename_one_form.png", full_page=True)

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
        print("点击保存:", clicked)
        page.wait_for_timeout(8000)

        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        open_sound_tab(page)
        text = opus_frame(page).locator("body").inner_text()
        ok = new in text
        print("回读含新标题:", ok)
        for line in [l.strip() for l in text.splitlines() if "播报" in l][:8]:
            print("  ", line[:60])
        page.screenshot(path="logs/rename_one_after.png", full_page=True)
        b.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
