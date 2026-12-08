#!/usr/bin/env python3
"""删除喜马拉雅已发布的单集（通过行尾「更多」菜单）。

用法：.venv/Scripts/python.exe delete_tracks.py "标题1" "标题2" ...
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


def delete_one(page, title: str) -> str:
    fr = opus_frame(page)
    has = fr.evaluate(
        """(t)=>[...document.querySelectorAll('*')]
            .some(e=>e.children.length===0 && e.textContent.trim()===t)""", title)
    if not has:
        return "notfound"

    # 点行尾「更多」图标按钮
    clicked = fr.evaluate(
        """(t)=>{
            const n=[...document.querySelectorAll('*')]
              .filter(e=>e.children.length===0 && e.textContent.trim()===t)[0];
            if(!n) return 'notitle';
            let row=n;
            for(let i=0;i<9 && row.parentElement;i++){
                row=row.parentElement;
                const more=[...row.querySelectorAll('div[tabindex]')]
                  .filter(e=>{const u=e.querySelector('use'); return u && u.getAttribute('xlink:href')==='#more';});
                if(more.length){ more[more.length-1].click(); return 'clicked'; }
            }
            return 'nomore';
        }""", title)
    if clicked != "clicked":
        return clicked
    page.wait_for_timeout(1800)

    # 菜单项通常挂到 body 的浮层
    hit = fr.evaluate(
        """()=>{
            const els=[...document.querySelectorAll('div,span,li,a,button')]
              .filter(e=>e.children.length===0 && e.textContent.trim()==='删除');
            if(!els.length) return 'nodel';
            els[els.length-1].click(); return 'deldel';
        }"""
    )
    if hit != "deldel":
        return hit
    page.wait_for_timeout(1800)
    page.screenshot(path=f"logs/delete_confirm_{abs(hash(title))%10000}.png", full_page=True)

    # 二次确认弹窗里的「确定/确认/删除」
    confirm = fr.evaluate(
        """()=>{
            const els=[...document.querySelectorAll('button,span,div')]
              .filter(e=>e.children.length===0 && ['确定','确认','删除','确定删除'].includes(e.textContent.trim()));
            if(!els.length) return 'noconfirm';
            const t=els[els.length-1]; t.click(); return 'ok:'+t.textContent.trim();
        }"""
    )
    page.wait_for_timeout(4000)
    return confirm


def main() -> int:
    from playwright.sync_api import sync_playwright

    titles = sys.argv[1:]
    if not titles:
        print("用法: delete_tracks.py \"标题\" ...")
        return 2

    state = os.path.join(ROOT, "config", "ximalaya_cookies.json")
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": True}
    if proxy:
        launch["proxy"] = {"server": proxy}

    with sync_playwright() as pw:
        b = pw.chromium.launch(**launch)
        ctx = b.new_context(storage_state=state, viewport={"width": 1500, "height": 1200})
        page = ctx.new_page()

        for t in titles:
            page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(7000)
            open_sound_tab(page)
            try:
                res = delete_one(page, t)
            except Exception as e:
                res = f"error:{e}"
            print(f"[{t}] -> {res}", flush=True)
            page.wait_for_timeout(2000)

        # 回读剩余
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        open_sound_tab(page)
        txt = opus_frame(page).locator("body").inner_text()
        left = [l.strip() for l in txt.splitlines() if "杭州本地生活播报" in l or "每日新闻" in l]
        print("=== 剩余单集 ===")
        for l in left[:20]:
            print("  ", l[:60])
        page.screenshot(path="logs/after_delete.png", full_page=True)
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
