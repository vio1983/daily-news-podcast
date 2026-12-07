---
name: daily-news-podcast
description: 批量采集前一日国内与国际新闻，生成中文播报稿，合成为约 10 分钟 MP3，并通过浏览器登录态自动发布到喜马拉雅个人账号。适用于每日定时新闻播客、新闻语音简报、把新闻稿转语音并上传自媒体的场景。
agent_created: true
---

# Daily News Podcast

## 用途

搭建或维护一条“新闻采集 → 写稿 → 语音合成 → 喜马拉雅发布”的本地自动化流水线。输出为约 10 分钟的中文 MP3，并可自动归入指定专辑。

## 何时使用

- 用户要做每日新闻语音播客、早报音频、新闻简报。
- 用户要把前一日新闻自动合成语音并发布到喜马拉雅。
- 用户要调整已有流水线的音色、时长、新闻源或发布方式。
- 用户要把这套流程做成定时任务。

## 快速开始

1. 将 `scripts/` 中的全部脚本复制到工作区的 `news-audio/` 目录，不要直接放在技能目录内运行；脚本会把 `data/`、`audio/`、`logs/`、`pending/` 建在脚本所在目录。
2. 复制 `assets/config.example.json` 为工作目录的 `config.json`，按需修改：
   - `voice`：默认 `zh-CN-YunyangNeural`；新闻播报推荐云扬，女声可选 `zh-CN-XiaoxiaoNeural`。
   - `rate`：语速，如 `+8%`、`+0%`、`+15%`。
   - `pause_seconds`：段落停顿，默认 `0.6`。
   - `target_minutes` / `tolerance_minutes`：目标时长与容差。
   - `ximalaya.mode`：`browser`（个人账号）/`api`（已审核开放平台应用）/`queue`（本地待发布）。
   - `ximalaya.album_name`：默认 `每日新闻`。
3. 安装依赖（Python 3.11+）：
   ```bash
   python -m venv .venv
   .venv/Scripts/python.exe -m pip install edge-tts requests feedparser beautifulsoup4 lxml imageio-ffmpeg mutagen playwright
   .venv/Scripts/python.exe -m playwright install chromium
   ```
4. 首次发布前运行登录脚本并人工登录一次：
   ```bash
   .venv/Scripts/python.exe login_ximalaya.py
   ```
   登录态保存到 `config/ximalaya_cookies.json`。脚本会在登录过程中持续保存 Cookie，并在离开登录页后判定成功。
5. 手动跑完整流程：
   ```bash
   .venv/Scripts/python.exe run_daily.py
   ```
   指定日期可加 `--date YYYY-MM-DD`。

## 工作流

### 1. 采集新闻

运行 `fetch_news.py`。默认目标日期为北京时间“昨天”。

- 只用中国新闻网滚动页和频道 RSS：`china.xml`、`world.xml`、`finance.xml`、`society.xml`、`importnews.xml`。
- 已验证人民网、新华网、新浪 RSS 长期不更新，不要作为主源。
- 滚动页抓取栏目：时政、国际、财经、社会、教育、文化、湾区、一带一路、理论、健康；排除视频、图片、体育、娱乐。
- 按标题前 14 个字符去重；抓取正文前约 260 字作为摘要。
- 输出：`data/<date>/candidates.json`。

### 2. 生成播报稿

运行 `build_script.py`。

- 按栏目权重、摘要长度排序，国内与国际分别选取。
- 生成 intro、国内新闻段、国际新闻段、outro。
- 去掉标题重复前缀、特殊符号、URL。
- 输出：`data/<date>/script.json` 和 `script.txt`。

### 3. 合成与拼接

运行 `synthesize.py`。

- 用 edge-tts 分段合成 MP3，默认云扬、语速 +8%。
- 用 ffmpeg 将分段与静音拼接，输出 128kbps、24kHz、单声道 MP3。
- 自动选择条目使总时长落在目标时长 ±容差内，并保留国内/国际平衡。
- 输出：`audio/<date>_每日新闻速览.mp3` 与 `data/<date>/manifest.json`。
- 修改音色或语速后，必须删除 `data/<date>/segments/` 再跑，否则会复用旧缓存。

### 4. 发布到喜马拉雅

运行 `publish.py`。

- `browser` 模式是个人账号的实际可用路径；官方开放平台 API 不向个人开发者开放上传能力。
- 上传页在 iframe `webCenter/upload` 内，文件输入为 `input[type=file][name=file]`。
- 等待“上传成功”后选择专辑、标题、分类、AI 合成标记、简介，点击“确认发布”。
- 提交后 iframe 会被销毁，不能把 `Frame was detached` 当作失败；应到作品列表复核。
- 详细页面结构与选择器见 `references/ximalaya.md`。
- 登录失效时自动降级为 `pending/<date>/` 并写 `status.json`。

### 5. 创建专辑

运行 `create_album.py`。必填项包括：专辑名称、分类、封面（需确认裁剪弹窗）、内容分类标签、热点分类标签、专辑卖点、协议勾选。默认生成 1000×1000 封面资源在 `assets/daily_news_cover.png`。

## 定时任务

- 本地定时任务需要电脑开机且 WorkBuddy 客户端运行；云端定时任务无法访问本机脚本、venv 与 Cookie。
- 若用 WorkBuddy 本地定时任务，提示词应给出脚本绝对路径，并要求读取日志与 `pending/<date>/status.json` 汇报。
- 若用 Windows 任务计划程序，直接定时运行 `run_daily.py`，不消耗 Agent token，但失去 WorkBuddy 运行记录与通知。

## 资源

- `scripts/`：完整流水线脚本。
- `assets/config.example.json`：配置模板。
- `assets/daily_news_cover.png`：专辑封面示例。
- `references/pipeline.md`：数据来源、时长控制、缓存与排错细节。
- `references/ximalaya.md`：喜马拉雅创作者中心页面结构、选择器与登录态说明。
