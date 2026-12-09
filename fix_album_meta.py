#!/usr/bin/env python3
"""修好喜马拉雅专辑元信息：专辑名 / 卖点（≤20字）/ 简介，并回读校验。

上次失败原因：卖点 26 字，超过 20 字限制，整张表单保存被拦。
"""
from __future__ import annotations

import os
import sys

import naming

NEW_NAME = naming.album_name()
# 喜马拉雅限制：卖点 ≤ 20 字
NEW_SELL = "杭州天气＋本地新闻，双主播全文播报"
NEW_DESC_PLAIN = (
    f"每天早上六点更新一档{NEW_NAME}，男女双主播轮流播报。\n\n"
    "内容包括：杭州当日天气；杭州本地新鲜事，覆盖教育、健康、生活服务与城市动态；"
    "视当日新闻量补充「很短很新鲜」国际短讯。\n\n"
    "素材来自都市快报数字报，按原文全文播读，不截断、不摘要；"
    "每期条数与时长随当日新闻量而定，适合通勤、早餐、洗漱时收听。"
)

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    from playwright.sync_api import sync_playwright

    assert len(NEW_SELL) <= 20, f"卖点 {len(NEW_SELL)} 字，超限"
    print("新专辑名:", NEW_NAME)
    print(f"新卖点({len(NEW_SELL)}字):", NEW_SELL)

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
        page.wait_for_timeout(8000)

        fr = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        if fr is None:
            print("找不到后台主框架")
            return 2
        fr.get_by_text("编辑", exact=True).first.click(timeout=20000)
        page.wait_for_timeout(8000)

        form = None
        for _ in range(12):
            form = next((f for f in page.frames if "albumMgr" in f.url), None)
            if form:
                break
            page.wait_for_timeout(1500)
        if form is None:
            print("找不到专辑编辑表单")
            page.screenshot(path="logs/fix_album_noframe.png", full_page=True)
            return 2
        print("编辑表单:", form.url)

        name_input = form.locator("#title")
        sell_input = form.locator("#customTitle")
        if not name_input.first.is_visible():
            form.get_by_text("修改", exact=True).first.click(timeout=10000)
            page.wait_for_timeout(3500)
            print("已进入编辑态")

        print("原专辑名:", name_input.first.input_value())
        print("原卖点:", sell_input.first.input_value())

        name_input.first.fill(NEW_NAME)
        sell_input.first.fill(NEW_SELL)
        page.wait_for_timeout(800)

        # 简介：KindEditor iframe
        done = False
        for cf in form.child_frames:
            try:
                cf.locator("body").wait_for(timeout=4000)
                if not cf.locator("body").inner_text().strip():
                    continue
                cf.locator("body").click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                for i, line in enumerate(NEW_DESC_PLAIN.split("\n\n")):
                    if i:
                        page.keyboard.press("Enter")
                        page.keyboard.press("Enter")
                    page.keyboard.insert_text(line)
                done = True
                print("简介已写入 KindEditor iframe")
                break
            except Exception:
                continue
        if not done:
            print("简介写入失败")

        page.wait_for_timeout(1500)
        # 保存前先看有没有校验红字
        body_txt = form.locator("body").inner_text()
        for kw in ("字数过多", "不能为空", "请输入"):
            if kw in body_txt:
                print("⚠ 保存前仍存在校验提示:", kw)
        page.screenshot(path="logs/fix_album_before_save.png", full_page=True)

        clicked = False
        for btn in form.locator("button").all():
            try:
                if (btn.inner_text() or "").strip().replace(" ", "") == "保存" and btn.is_visible():
                    btn.click(timeout=8000)
                    clicked = True
                    break
            except Exception:
                continue
        print("点击保存:", clicked)
        page.wait_for_timeout(8000)
        body_txt2 = form.locator("body").inner_text()
        for kw in ("字数过多", "不能为空", "保存失败"):
            if kw in body_txt2:
                print("⚠ 保存后仍有提示:", kw)
        page.screenshot(path="logs/fix_album_after_save.png", full_page=True)

        # 回读：重新进专辑页检查
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(9000)
        fr2 = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        text = fr2.locator("body").inner_text() if fr2 else ""
        ok_name = NEW_NAME in text
        print("回读含新专辑名:", ok_name)
        page.screenshot(path="logs/fix_album_verify.png", full_page=True)
        b.close()
    return 0 if ok_name else 1


if __name__ == "__main__":
    raise SystemExit(main())
