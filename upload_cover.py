#!/usr/bin/env python3
"""上传新版专辑封面到喜马拉雅（专辑 id 133952964）。

用法：.venv/Scripts/python.exe upload_cover.py [封面png路径]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_IMG = os.path.join(ROOT, "assets", "cover_hangzhou_daily.png")


def main() -> int:
    from playwright.sync_api import sync_playwright

    img = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_IMG
    print("封面:", img, os.path.getsize(img), "bytes")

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
            print("找不到专辑编辑表单")
            return 2

        # 进入编辑态（只读视图下 #title 不可见）
        if not form.locator("#title").first.is_visible():
            form.get_by_text("修改", exact=True).first.click(timeout=10000)
            page.wait_for_timeout(3000)
            print("已进入编辑态")

        before = form.evaluate(
            """() => {const im=[...document.querySelectorAll('img')]
                .map(e=>e.src).filter(s=>s.includes('imagev2.xmcdn.com'));
                return im[0]||'';}"""
        )
        print("原封面:", before[:110])

        file_inputs = form.locator("input[type=file]")
        img_input = None
        for i in range(file_inputs.count()):
            acc = file_inputs.nth(i).get_attribute("accept") or ""
            if "PNG" in acc.upper():
                img_input = file_inputs.nth(i)
                break
        if img_input is None:
            print("找不到封面文件输入框")
            return 2
        img_input.set_input_files(img)
        print("已选择本地图片")
        page.wait_for_timeout(6000)
        page.screenshot(path="logs/cover_after_pick.png", full_page=True)

        txt = form.locator("body").inner_text()
        for kw in ("裁剪", "确定", "保存", "上传", "尺寸"):
            if kw in txt:
                print("页面含关键词:", kw)

        # 裁剪弹窗：优先点「确定 / 使用 / 保存」
        for label in ("确定", "确认", "使用", "完成", "保存裁剪"):
            try:
                loc = form.get_by_text(label, exact=True)
                if loc.count() and loc.first.is_visible():
                    # 避免误点表单底部的「保存」按钮
                    if label == "保存裁剪" or label in ("确定", "确认", "使用", "完成"):
                        loc.first.click(timeout=5000)
                        print("裁剪弹窗已点:", label)
                        page.wait_for_timeout(3500)
                        break
            except Exception:
                continue

        page.screenshot(path="logs/cover_before_save.png", full_page=True)
        # 保存整张表单
        clicked = False
        for btn in form.locator("button").all():
            try:
                if (btn.inner_text() or "").replace(" ", "").strip() == "保存" and btn.is_visible():
                    btn.click(timeout=8000)
                    clicked = True
                    break
            except Exception:
                continue
        print("点击保存:", clicked)
        page.wait_for_timeout(9000)
        page.screenshot(path="logs/cover_after_save.png", full_page=True)

        # 回读：重新打开专辑编辑页看封面 src
        page.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        fr2 = next((f for f in page.frames if "anchor-opus/opus" in f.url), None)
        fr2.get_by_text("编辑", exact=True).first.click(timeout=20000)
        page.wait_for_timeout(8000)
        form2 = None
        for _ in range(12):
            form2 = next((f for f in page.frames if "albumMgr" in f.url), None)
            if form2:
                break
            page.wait_for_timeout(1500)
        after = ""
        if form2:
            after = form2.evaluate(
                """() => {const im=[...document.querySelectorAll('img')]
                    .map(e=>e.src).filter(s=>s.includes('imagev2.xmcdn.com'));
                    return im[0]||'';}"""
            )
        print("新封面:", after[:110])
        print("封面已变化:", bool(after) and after != before)
        page.screenshot(path="logs/cover_verify.png", full_page=True)
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
