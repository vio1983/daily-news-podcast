#!/usr/bin/env python3
"""喜马拉雅发布适配层：queue（默认）/ api / browser。"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import shutil
import sys
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def sign(params: dict, cfg: dict) -> str:
    raw = "&".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    b64 = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    key = cfg.get("app_secret", "") + cfg.get("server_auth_static_key", "")
    digest = hmac.new(key.encode("utf-8"), b64.encode("ascii"), hashlib.sha1).digest()
    return hashlib.md5(digest).hexdigest()


def common_params(cfg: dict, extra: dict | None = None) -> dict:
    p = {
        "app_key": cfg.get("app_key", ""),
        "device_id": cfg.get("device_id", "news-audio-bot-001"),
        "client_os_type": str(cfg.get("client_os_type", 4)),
        "nonce": uuid.uuid4().hex,
        "timestamp": str(int(dt.datetime.now().timestamp() * 1000)),
        "server_api_version": "1.0.0",
    }
    if cfg.get("access_token"):
        p["access_token"] = cfg["access_token"]
    if extra:
        p.update({k: str(v) for k, v in extra.items() if v is not None})
    p["sig"] = sign(p, cfg)
    return p


def to_queue(manifest: dict, xcfg: dict, reason: str) -> dict:
    day = manifest["date"]
    dest = ROOT / "pending" / day
    dest.mkdir(parents=True, exist_ok=True)
    src = Path(manifest["audio"])
    shutil.copy2(src, dest / src.name)
    shutil.copy2(Path(manifest["script"]), dest / Path(manifest["script"]).name)
    status = {
        "date": day,
        "status": "pending",
        "reason": reason,
        "audio": str(dest / src.name),
        "duration_seconds": manifest.get("duration_seconds"),
        "news_count": manifest.get("news_count"),
        "created_at": dt.datetime.now(CN_TZ).isoformat(timespec="seconds"),
    }
    (dest / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[publish] queued -> {dest}")
    return status


def publish_api(manifest: dict, cfg: dict) -> dict:
    x = cfg["ximalaya"]
    missing = [k for k in ("app_key", "app_secret", "album_id") if not x.get(k)]
    if missing:
        return to_queue(manifest, x, f"API 凭据缺失: {', '.join(missing)}")
    title = f"每日新闻速览 {manifest['date']}"
    extra = {
        "album_id": x["album_id"],
        "track_title": title,
        "track_intro": f"国内{manifest.get('domestic_count', 0)}条、国际{manifest.get('international_count', 0)}条，时长约{round(manifest.get('duration_seconds', 0)/60)}分钟。",
        "duration": int(manifest.get("duration_seconds", 0)),
    }
    params = common_params(x, extra)
    url = x.get("api_base", "https://api.ximalaya.com").rstrip("/") + x.get("upload_path", "/track/upload")
    try:
        with open(manifest["audio"], "rb") as fh:
            resp = requests.post(url, data=params,
                                 files={"file": (Path(manifest["audio"]).name, fh, "audio/mpeg")},
                                 timeout=180)
        data = resp.json()
    except Exception as exc:
        return to_queue(manifest, x, f"API 请求失败: {exc}")
    if data.get("ret") != 0:
        return to_queue(manifest, x, f"API 返回错误: {data.get('msg') or data}")
    status = {
        "date": manifest["date"], "status": "published", "mode": "api",
        "track_id": data.get("track_id") or data.get("data", {}).get("track_id"),
        "audio": manifest["audio"],
        "published_at": dt.datetime.now(CN_TZ).isoformat(timespec="seconds"),
    }
    (ROOT / "pending" / manifest["date"]).mkdir(parents=True, exist_ok=True)
    (ROOT / "pending" / manifest["date"] / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[publish] published via api: {status.get('track_id')}")
    return status


UPLOAD_FRAME = "webCenter/upload"


def upload_frame(page):
    for fr in page.frames:
        if UPLOAD_FRAME in fr.url and fr.locator('input[type=file][name=file]').count() > 0:
            return fr
    return None


def dump_page(page, day: str) -> None:
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    try:
        (log_dir / f"ximalaya_upload_{day}.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(log_dir / f"ximalaya_upload_{day}.png"), full_page=True)
    except Exception as exc:
        print(f"[publish] dump failed: {exc}", file=sys.stderr)


def verify_published(ctx, title: str) -> bool:
    try:
        vp = ctx.new_page()
        vp.goto("https://studio.ximalaya.com/opus", wait_until="domcontentloaded", timeout=45000)
        vp.wait_for_timeout(5000)
        for fr in vp.frames:
            if "anchor-opus/opus" in fr.url:
                fr.locator("text=声音").first.click()
                vp.wait_for_timeout(5000)
                found = title in fr.locator("body").inner_text()
                vp.close()
                return found
        vp.close()
    except Exception as exc:
        print(f"[publish] verify failed: {exc}", file=sys.stderr)
    return False


def publish_browser(manifest: dict, cfg: dict) -> dict:
    x = cfg["ximalaya"]
    cookie_file = Path(x.get("cookie_file", "")) if x.get("cookie_file") else ROOT / "config" / "ximalaya_cookies.json"
    if not cookie_file.exists():
        return to_queue(manifest, x, "浏览器模式缺少登录态文件，请先运行 login_ximalaya.py")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return to_queue(manifest, x, "浏览器模式需要 playwright，请先安装")

    day = manifest["date"]
    title = f"每日新闻速览 {day}"
    desc = (f"国内{manifest.get('domestic_count', 0)}条、国际{manifest.get('international_count', 0)}条；"
            f"时长约{round(manifest.get('duration_seconds', 0) / 60)}分钟。")
    try:
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        launch = {"headless": True}
        if proxy:
            launch["proxy"] = {"server": proxy}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**launch)
            ctx = browser.new_context(storage_state=str(cookie_file))
            page = ctx.new_page()
            page.goto("https://www.ximalaya.com/reform-upload/page/upload", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)
            if "passport" in page.url:
                dump_page(page, day)
                raise RuntimeError("登录态失效，请重新运行 login_ximalaya.py")

            fr = upload_frame(page)
            if fr is None:
                dump_page(page, day)
                raise RuntimeError("未找到上传 iframe")
            fr.locator('input[type=file][name=file]').first.set_input_files(manifest["audio"])
            print("[publish] 音频已提交，等待上传完成", flush=True)
            for _ in range(90):
                page.wait_for_timeout(2000)
                if "上传成功" in fr.locator("body").inner_text():
                    break
            else:
                dump_page(page, day)
                raise RuntimeError("等待上传完成超时")

            album_name = x.get("album_name") or "每日新闻"
            fr.locator('button[aria-label="选择专辑"]').first.click()
            page.wait_for_timeout(800)
            fr.get_by_text(album_name, exact=True).first.click()
            page.wait_for_timeout(1000)

            fr.locator('input[placeholder="请输入声音标题"]').first.fill(title)
            try:
                fr.locator('input[type=radio][value="true"]').first.check()
            except Exception:
                pass

            cat = fr.locator(".ant-select-selection").first
            if cat.count() and "热点" not in cat.inner_text():
                cat.click()
                page.wait_for_timeout(1200)
                fr.locator(".ant-select-dropdown-menu-item").filter(has_text="热点").first.click()
                page.wait_for_timeout(800)

            desc_loc = fr.locator("textarea:visible").first
            if desc_loc.count():
                desc_loc.fill(desc)
            elif fr.child_frames:
                editor = fr.child_frames[0]
                editor.locator("body").click()
                page.keyboard.insert_text(desc)
            cb = fr.locator('input[type=checkbox]').first
            if cb.count() and not cb.is_checked():
                cb.check()

            fr.locator('button[aria-label="确认发布"]').first.click()
            print("[publish] 已点击确认发布，等待结果", flush=True)
            success = False
            body = ""
            for _ in range(20):
                page.wait_for_timeout(1000)
                try:
                    body = fr.locator("body").inner_text()
                except Exception:
                    success = True
                    break
                if "发布成功" in body or "提交成功" in body or "发布完成" in body:
                    success = True
                    break
            if not success:
                dump_page(page, day)
                raise RuntimeError(f"未确认发布成功，页面信息：{body[:200]}")
            verified = verify_published(ctx, title)
            browser.close()
        status = {"date": day, "status": "published", "mode": "browser",
                  "audio": manifest["audio"], "verified": verified,
                  "review_status": "审核中" if verified else "未核实",
                  "published_at": dt.datetime.now(CN_TZ).isoformat(timespec="seconds")}
    except Exception as exc:
        return to_queue(manifest, x, f"浏览器上传失败: {exc}")
    print("[publish] published via browser")
    return status


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    args = ap.parse_args()
    cfg = load_config()
    day = (dt.date.fromisoformat(args.date) if args.date
           else (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date())
    manifest = json.loads((ROOT / "data" / day.isoformat() / "manifest.json").read_text(encoding="utf-8"))
    mode = cfg["ximalaya"].get("mode", "queue")
    if mode == "api":
        status = publish_api(manifest, cfg)
    elif mode == "browser":
        status = publish_browser(manifest, cfg)
    else:
        status = to_queue(manifest, cfg["ximalaya"], "当前为 queue 模式，未配置自动发布通道")
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status.get("status") in ("published", "pending") else 1


if __name__ == "__main__":
    raise SystemExit(main())
