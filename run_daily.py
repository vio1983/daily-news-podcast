#!/usr/bin/env python3
"""每日流水线入口：采集 -> 写稿 -> 合成 -> 发布。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CN_TZ = dt.timezone(dt.timedelta(hours=8))
STEPS = ["fetch_news.py", "build_script.py", "synthesize.py", "publish.py"]

# 计划任务里 stdout 被重定向到文件时默认用 GBK，打印子进程输出会抛 UnicodeEncodeError。
# 这里强制 UTF-8 且遇到无法编码的字符不中断，避免整条流水线因日志打印而失败。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD，默认前一天")
    ap.add_argument("--skip-publish", action="store_true")
    args = ap.parse_args()
    day = (dt.date.fromisoformat(args.date) if args.date
           else (dt.datetime.now(CN_TZ) - dt.timedelta(days=1)).date())

    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / f"{day.isoformat()}.log"
    steps = [s for s in STEPS if not (args.skip_publish and s == "publish.py")]

    with log_file.open("a", encoding="utf-8") as log:
        def emit(msg: str) -> None:
            line = f"[{dt.datetime.now(CN_TZ).isoformat(timespec='seconds')}] {msg}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()

        emit(f"=== start {day.isoformat()} ===")
        for step in steps:
            emit(f"--- {step} ---")
            cmd = [sys.executable, str(ROOT / step), "--date", day.isoformat()]
            proc = subprocess.run(cmd, cwd=str(ROOT), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            if proc.stdout:
                log.write(proc.stdout)
                log.flush()
                print(proc.stdout[-1500:], flush=True)
            if proc.returncode != 0:
                emit(f"FAILED {step} exit={proc.returncode}")
                return proc.returncode
            emit(f"OK {step}")

        manifest_path = ROOT / "data" / day.isoformat() / "manifest.json"
        summary = {"date": day.isoformat(), "status": "ok", "log": str(log_file)}
        if manifest_path.exists():
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            summary.update({
                "audio": m.get("audio"),
                "duration_seconds": m.get("duration_seconds"),
                "news_count": m.get("news_count"),
            })
        status_path = ROOT / "pending" / day.isoformat() / "status.json"
        if status_path.exists():
            summary["publish"] = json.loads(status_path.read_text(encoding="utf-8")).get("status")
        emit("SUMMARY " + json.dumps(summary, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
