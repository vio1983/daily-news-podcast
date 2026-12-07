# daily-news-podcast

每日新闻语音播客流水线：采集前一天国内与国际新闻，生成中文播报稿，合成为约 10 分钟 MP3，并通过浏览器登录态自动发布到喜马拉雅个人账号的指定专辑。

## 功能

- 新闻源：中国新闻网滚动页 + 时政/国际/财经/社会/重要新闻 RSS。
- 写稿：自动去重、筛选、排序，生成片头、国内段、国际段、片尾。
- 语音：edge-tts 分段合成，支持中文音色和语速配置；ffmpeg 拼接，128kbps 输出。
- 时长：默认目标 10 分钟，容差 45 秒。
- 发布：喜马拉雅个人账号通过浏览器登录态上传；登录失效自动降级为本地待发布。
- 专辑：支持自动选择/创建专辑，已配置默认专辑「每日新闻」。

## 快速开始

```bash
python -m venv .venv
# Windows
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium

cp config.example.json config.json
.venv\Scripts\python.exe login_ximalaya.py
.venv\Scripts\python.exe run_daily.py
```

指定日期：

```bash
.venv\Scripts\python.exe run_daily.py --date 2026-12-06
```

首次运行 `login_ximalaya.py` 时需在弹出的浏览器中人工登录喜马拉雅一次。登录态保存在 `config/ximalaya_cookies.json`，该文件已被 `.gitignore` 排除，不要提交。

## 配置

`config.json` 常用字段：

- `voice`：`zh-CN-YunyangNeural`（默认，新闻/专业可靠），可选 `zh-CN-XiaoxiaoNeural` 等。
- `rate`：`+8%`，可调 `+0%`、`+15%`。
- `pause_seconds`：`0.6`。
- `target_minutes` / `tolerance_minutes`：默认 10 / 0.75。
- `ximalaya.mode`：`browser`（个人账号）、`api`（已审核开放平台应用）、`queue`（仅本地待发布）。
- `ximalaya.album_name`：默认「每日新闻」。

修改音色或语速后，删除 `data/<date>/segments/` 再跑，避免复用旧缓存。

## 目录

- `data/<date>/`：候选新闻、播报稿、分段音频、manifest。
- `audio/`：最终 MP3。
- `logs/`：日志与失败页面 dump。
- `pending/<date>/`：待发布降级产物。
- `config/`：浏览器登录态。
- `docs/`：技能说明与喜马拉雅页面结构参考。

## 定时任务

本地定时任务需要电脑开机且客户端运行。云端定时任务无法访问本机脚本、虚拟环境与 Cookie。也可改用 Windows 任务计划程序直接运行 `run_daily.py`，不消耗 Agent token。

## 安全说明

- 不要提交 `config/ximalaya_cookies.json`、`config.json`、音频产物和日志。
- 喜马拉雅个人账号不支持官方开放平台 API 自动上传；本项目使用浏览器登录态实现自动化。
- 登录态过期时脚本会降级到 `pending/`，需重新运行登录脚本。
