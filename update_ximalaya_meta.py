#!/usr/bin/env python3
"""一次性脚本：把喜马拉雅专辑标题/卖点/简介改成新版播报的命名与文案。

用法：.venv/Scripts/python.exe update_ximalaya_meta.py
只改专辑本身，不动音频；改完会回读校验。
"""
from __future__ import annotations

import os
import sys

import naming

NEW_NAME = naming.album_name()
NEW_SELL = "杭州天气＋本地新闻，双主播全文播报"
NEW_DESC = (
    "<p>每天早上六点更新一档杭州每日新闻，男女双主播轮流播报。</p>"
    "<p>内容包括：杭州当日天气；杭州本地新鲜事，覆盖教育、健康、生活服务与城市动态；"
    "视当日新闻量补充「很短很新鲜」国际短讯。</p>"
    "<p>素材来自都市快报数字报，按原文全文播读，不截断、不摘要；"
    "每期条数与时长随当日新闻量而定，适合通勤、早餐、洗漱时收听。</p>"
)


def find_form_frame(page):
    for f in page.frames:
        if "albumMgr" in f.url:
            return f
    return None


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

        fr = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        if fr is None:
            print("找不到后台主框架")
            return 2
        fr.get_by_text("编辑", exact=True).first.click(timeout=15000)
        page.wait_for_timeout(7000)

        form = None
        for _ in range(10):
            form = find_form_frame(page)
            if form:
                break
            page.wait_for_timeout(1500)
        if form is None:
            print("找不到专辑编辑表单")
            page.screenshot(path="logs/album_edit_fail.png", full_page=True)
            return 2

        name_input = form.locator("#title")
        sell_input = form.locator("#customTitle")

        # 编辑页默认是只读视图，需先点「修改」才出现输入框
        if not name_input.first.is_visible():
            form.get_by_text("修改", exact=True).first.click(timeout=8000)
            page.wait_for_timeout(3000)
            print("已点击「修改」进入编辑态")

        print("原专辑名:", name_input.input_value())
        print("原卖点:", sell_input.input_value())

        name_input.fill(NEW_NAME)
        sell_input.fill(NEW_SELL)

        # 简介是富文本编辑器，优先用可见的 contenteditable
        plain = (
            "每天早上六点更新一档杭州每日新闻，男女双主播轮流播报。内容包括：杭州当日天气；"
            "杭州本地新鲜事，覆盖教育、健康、生活服务与城市动态；视当日新闻量补充「很短很新鲜」国际短讯。"
            "素材来自都市快报数字报，按原文全文播读，不截断、不摘要；"
            "每期条数与时长随当日新闻量而定，适合通勤、早餐、洗漱时收听。"
        )
        done = False
        for cf in form.child_frames:
            try:
                cf.locator("body").wait_for(timeout=5000)
                if not cf.locator("body").inner_text().strip():
                    continue
                cf.locator("body").click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                page.keyboard.insert_text(plain)
                done = True
                print("简介已通过 KindEditor iframe 写入")
                break
            except Exception:
                continue
        if not done:
            for ed in form.locator("[contenteditable=true]").all():
                try:
                    if ed.is_visible():
                        ed.click()
                        page.keyboard.press("Control+A")
                        page.keyboard.press("Delete")
                        page.keyboard.insert_text(plain)
                        done = True
                        print("简介已通过富文本写入")
                        break
                except Exception:
                    continue
        if not done:
            print("简介写入失败，保持原样")

        page.wait_for_timeout(1000)
        saved = False
        for btn in form.locator("button").all():
            try:
                if (btn.inner_text() or "").strip() == "保存" and btn.is_visible():
                    btn.click(timeout=8000)
                    saved = True
                    break
            except Exception:
                continue
        print("点击保存:", saved)
        page.wait_for_timeout(7000)
        page.screenshot(path="logs/album_after_save.png", full_page=True)

        # 回读校验
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(7000)
        fr2 = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        text = fr2.locator("body").inner_text() if fr2 else ""
        ok = NEW_NAME in text
        print("回读含新专辑名:", ok)
        if not ok:
            print(text[:600])
        b.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
