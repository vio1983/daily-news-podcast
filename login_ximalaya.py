#!/usr/bin/env python3
"""一次性登录：打开浏览器，人工登录喜马拉雅后保存 Cookie 供每日自动上传使用。"""
from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "config" / "ximalaya_cookies.json"
LOGIN_COOKIES = {"xm_xmst", "xm_sid", "logintoken", "accesstoken", "access_token", "xmasdt"}


def logged_in(ctx, page) -> bool:
    if "passport" not in page.url and "ximalaya.com" in page.url:
        try:
            text = page.locator("body").inner_text(timeout=3000)
            if any(k in text for k in ["上传作品", "我的作品", "退出登录", "个人中心"]):
                return True
        except Exception:
            pass
    names = {c["name"].lower() for c in ctx.cookies()}
    return bool(names & LOGIN_COOKIES)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=300, help="最长等待登录的秒数")
    args = ap.parse_args()
    STATE.parent.mkdir(parents=True, exist_ok=True)

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    launch = {"headless": False}
    if proxy:
        launch["proxy"] = {"server": proxy}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto("https://studio.ximalaya.com/", wait_until="domcontentloaded", timeout=60000)
        print("请在打开的浏览器中登录喜马拉雅账号；登录后脚本会自动保存登录态。", flush=True)
        deadline = time.time() + args.seconds
        ok = False
        while time.time() < deadline:
            if logged_in(ctx, page):
                ok = True
                ctx.storage_state(path=str(STATE))
                break
            ctx.storage_state(path=str(STATE))
            time.sleep(2)
        time.sleep(2)
        ctx.storage_state(path=str(STATE))
        browser.close()

    if ok:
        print(f"[login] 登录态已保存 -> {STATE}")
        return 0
    print(f"[login] 未确认登录成功，但已保存当前浏览器状态 -> {STATE}")
    print("请检查该文件是否包含登录 Cookie；必要时重新运行本脚本。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
