# daily-news-podcast

「杭州每日新闻」播客流水线：每天早上 6 点自动抓取**都市快报数字报**的杭州本地内容，加上当日天气，生成中文播报稿，合成 MP3，并通过浏览器登录态自动发布到喜马拉雅个人账号的专辑。

## 当前形态

- **新闻源**：都市快报数字报（杭州新闻 / 狮子少年 / 超级科学+ / 狮子教育 / 天气与生活 / 很短很新鲜），中新网默认关闭。
- **天气**：杭州当日天气，`t.weather.itboy.net`，写稿时实时请求，失败则跳过该段（不阻断流程）。
- **写稿**：片头报**发布日期**、天气段，随后平铺本地新闻（不分国内/国际栏目），「很短很新鲜」短讯固定排最后；条数由 `duration_budget` 按预估时长决定——主新闻已凑够目标时长就不再补短讯，`max_items` 仅为硬上限。
- **语音**：默认 Azure Speech 双主播轮流——D2（`zh-CN-YunyangNeural` + `newscast-casual` + 逐句语调曲线/停顿）与 D3（`zh-CN-XiaoxiaoNeural` + `newscast`）按新闻条目交替，片头/片尾固定 D2；`tts.engine="edge"` 或缺密钥时自动回退 edge-tts + `prosody.py` 韵律层；ffmpeg 拼接，24kHz 单声道 128kbps。
- **命名**：专辑名、单集标题、MP3 文件名、单集简介统一由 `naming.py` 生成；标题里的日期是**发布日期**，不是报纸日期。
- **发布**：喜马拉雅个人账号（browser 模式），上传页自动选择专辑，发布成功后回写 `pending/<date>/status.json`，已发布则跳过（幂等）。
- **调度**：Windows 计划任务 `DailyNewsPodcast`，每天 06:00 运行 `run_daily_scheduled.bat`；另有每日 06:10 的检查补跑兜底。

## 快速开始

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium

cp config.example.json config.json
.venv\Scripts\python.exe login_ximalaya.py     # 首次需人工登录一次
.venv\Scripts\python.exe run_daily.py          # 默认跑前一天的报纸
```

指定日期：

```bash
.venv\Scripts\python.exe run_daily.py --date 2026-12-07
```

登录态保存在 `config/ximalaya_cookies.json`，已被 `.gitignore` 排除，**不要提交**。

## 配置

`config.json` 常用字段（示例见 `config.example.json`）：

| 字段 | 说明 |
| --- | --- |
| `voice` / `rate` / `pitch` / `pause_seconds` | edge-tts 回退时的音色、语速、音高、段间停顿 |
| `tts.engine` | `azure`（默认）/ `edge`；缺 Azure 密钥时自动回退 edge |
| `tts.rotate` | `per_item`（默认，按新闻条目 D2/D3 交替）/ `daily`（按天整期轮换）/ `none`（固定第一组） |
| `tts.presets` / `request_interval_seconds` / `max_chars_per_request` | 轮流预设名、请求间隔（F0 限 20 笔/60 秒）、超长段落拆分阈值 |
| `max_items` | 新闻条数硬上限，默认 15；实际条数由 `duration_budget` 决定 |
| `duration_budget.enabled` / `target_minutes` / `chars_per_minute` | 是否按时长预算决定补短讯、目标分钟数、估算语速（290 字/分钟，实测校准） |
| `prosody.enabled` / `chunk_chars` / `max_chunks` / `pause_ms` | edge-tts 韵律开关、气息块目标字数、单段最多块数、块间换气静音毫秒数 |
| `azure_speech.key` / `region` | Azure Speech 密钥与区域（也可用环境变量 `SPEECH_KEY` / `SPEECH_REGION`）；留空即回退 edge |
| `dskb.max_items` / `dskb.boards` / `dskb.brief_board` | 数字报抓取上限、版面白名单、短讯版面名 |
| `chinanews.enabled` | 中新网开关，默认 false |
| `weather.enabled` | 天气段开关，默认 true |
| `ximalaya.mode` | `browser`（个人账号）/ `api` / `queue` |
| `ximalaya.album_name` | 专辑名，默认「杭州每日新闻」 |
| `ximalaya.album_aliases` | 旧名列表，用于上传页专辑下拉的兼容匹配 |
| `ximalaya.title_template` | 单集标题模板，默认 `{name} {month}月{day}日（{week}）` |
| `ximalaya.album_description` | 专辑简介（新建专辑时使用） |

引擎/音色/轮流策略/韵律配置变化时，`synthesize.py` 会按配置指纹自动清理 `data/<date>/segments/` 里的旧语音缓存；改稿或改专辑名后仍需手动删除该目录再跑。已上线的音频不受本地重合成影响。

**注意**：`run_daily_scheduled.bat` 必须保持 **CRLF** 换行，cmd.exe 不认纯 LF，否则整份脚本会被当成一行解析、任务挂死且无日志。

## 目录

- `data/<date>/`：`candidates.json`、`script.json`、`segments/`、manifest。
- `audio/`：最终 MP3。
- `logs/`：日志、调度日志 `logs/scheduler/scheduler.log`、失败页面截图。
- `pending/<date>/`：发布状态。
- `config/`：浏览器登录态（不提交）。
- `assets/`：专辑封面源文件与成品。
- `docs/SKILL.md`：流水线完整说明（含喜马拉雅页面结构与排错）。

## 维护脚本（一次性工具）

| 脚本 | 用途 |
| --- | --- |
| `fix_album_meta.py` / `read_album_meta.py` | 修改或回读专辑名、卖点、简介 |
| `upload_cover.py` | 上传专辑封面 |
| `delete_tracks.py` / `list_tracks.py` / `rename_one.py` / `rename_episodes.py` | 删除、查看、重命名单集 |
| `check_album.py` | 查看专辑管理页 |
| `azure_tts.py` | 可选试听：Azure Speech 新闻播报风格 + 完整 SSML（`--dry-run` 可离线预览 SSML），需自备密钥 |

## 定时任务

本地定时任务要求电脑开机且已登录 Windows。云端定时任务无法访问本机脚本、虚拟环境与 Cookie。

```powershell
# 查看状态
Get-ScheduledTaskInfo -TaskName DailyNewsPodcast
```

## 安全说明

- 不要提交 `config.json`、`config/ximalaya_cookies.json`、`audio/`、`data/`、`logs/`、`pending/`；`.gitignore` 已排除。
- 喜马拉雅个人账号不支持官方开放平台 API 自动上传；本项目用浏览器登录态实现。
- 登录态过期时，重新运行 `login_ximalaya.py` 即可。
