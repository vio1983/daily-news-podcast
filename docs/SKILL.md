---
name: daily-news-podcast
description: 每天早上 6 点抓取都市快报数字报的杭州本地版面并加入当日天气，生成「杭州每日新闻」中文播报稿、合成 MP3、自动发布到喜马拉雅专辑。适用于搭建或维护这条本地自动化流水线：更换新闻源、音色、命名、封面、定时任务与喜马拉雅后台操作。
agent_created: true
---

# Daily News Podcast / 杭州每日新闻

## 用途与触发场景

维护一条「采集 → 写稿 → 合成 → 发布」的本地流水线，每日 06:00 自动产出一期约 12–13 分钟的杭州本地生活播报并上架喜马拉雅。

- 用户要做每日新闻语音播客 / 早报音频。
- 用户要调整新闻源、版面、条数、音色、语速、专辑名、封面或标题日期。
- 用户要把流程挂到 Windows 计划任务，或排查没跑成功的原因。
- 用户要在喜马拉雅后台改专辑信息、删除/重命名单集。

## 当前定稿形态

| 项目 | 现状 |
| --- | --- |
| 专辑 | 「杭州每日新闻」（旧名 `杭州本地生活播报` / `每日新闻` 作为兼容别名） |
| 新闻源 | 都市快报数字报；中新网默认关闭（`chinanews.enabled=false`） |
| 版面白名单 | 杭州新闻、狮子少年、超级科学+、狮子教育、天气与生活、很短很新鲜（短讯固定排最后） |
| 出刊时间 | 当天约 16:00 上线；次日 6 点抓前一天报纸，余量充足 |
| 天气 | `t.weather.itboy.net` 杭州 101210101，写稿时实时请求，失败静默跳过该段 |
| 写稿 | 片头报**发布日**、天气段，随后平铺本地新闻（无国内/国际分栏、无「第x条」），总 15 条 |
| 语音 | edge-tts `zh-CN-YunyangNeural` 男声，`rate=-4%`，`pitch=+0Hz`，段间静音 0.6s |
| 命名 | `naming.py` 统一专辑名、单集标题、MP3 文件名、单集简介；标题日期取**发布日** |
| 发布 | 喜马拉雅 browser 模式，发完回写 `pending/<date>/status.json`，已发布则跳过 |
| 调度 | Windows 计划任务 `DailyNewsPodcast` 每天 06:00；每日 06:10 检查补跑兜底 |

## 目录约定

- `data/<date>/`：`candidates.json`、`script.json`、`script.txt`、`segments/`、`manifest.json`
- `audio/`：最终 MP3，`<报纸日期>_<专辑名>.mp3`
- `logs/`：每日日志、`logs/scheduler/scheduler.log`、失败页面截图
- `pending/<date>/`：发布状态
- `config/`：浏览器登录态（不提交）
- `assets/`：专辑封面源文件 `cover.html` 与成品 `cover_hangzhou_daily.png`
- `docs/`：本文件

## 快速开始

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium

cp config.example.json config.json
.venv\Scripts\python.exe login_ximalaya.py     # 首次人工登录一次
.venv\Scripts\python.exe run_daily.py          # 默认目标日期＝北京时间昨天
.venv\Scripts\python.exe run_daily.py --date 2026-12-07
```

登录态存到 `config/ximalaya_cookies.json`；浏览器需走系统代理环境变量 `HTTPS_PROXY` / `https_proxy`。

## 工作流

### 1. `fetch_news.py` 采集

- 数字报目录页 `https://mdaily.hangzhou.com.cn/dskb/YYYY/MM/DD/article_list_YYYYMMDD.html`，正文 `div.content`，版面 `div.title`。
- 只保留 `dskb.boards` 白名单版面；`很短很新鲜` 映射为短讯，其余按版面归类。
- 摘要按**整句**累积到 260 字内截断，避免念半句；清洗记者/通讯员署名、图片说明、`全文如下：`、`@ # ＃ ＠ ﹟`、表情、`℃→度`。
- 输出 `data/<date>/candidates.json`。
- 中新网抓取代码仍在，默认关闭；人民网/新华网/新浪 RSS 长期不更新，不要作主源。

### 2. `build_script.py` 写稿

- `naming.publish_day(报纸日)` 取发布日（通常次日；运行当天晚于报纸日时取当天），片头、天气、标题、简介首行都用这一天。
- 片头：`各位听众，早上好。今天是YYYY年M月D日，星期X。`；片尾用 `naming.album_name(cfg)`。
- 不区分国内/国际栏目；先取非短讯（最多 15 条），剩余名额给「很短很新鲜」，短讯保持报纸原序、固定排最后。
- `spoken()` 清洗符号，避免把 `@`、`#` 直接念出来。
- 输出 `data/<date>/script.json` / `script.txt`。

### 3. `synthesize.py` 合成

- 全部段落顺序播出，**不再按目标时长裁剪**（`choose_segments()` 已删除）。
- edge-tts 分段合成 → ffmpeg 重编码拼接（`-c:a libmp3lame -b:a 128k -ar 24000 -ac 1`，不要用 `-c copy`，否则非单调 DTS）。
- 文件名与 MP3 标签（title/artist/album）来自 `naming.py`。
- 输出 `audio/<date>_<专辑名>.mp3` 与 `data/<date>/manifest.json`。
- **缓存规则**：`seg_XXX.mp3` 存在且 >1KB 就跳过。改音色、语速、文案、专辑名后必须删 `data/<date>/segments/`，否则复用旧语音。已上线的音频不会因本地重合成而改变，需重新发布。

### 4. `publish.py` 发布

- `browser` 模式是个人账号唯一实际可用路径；开放平台 API 不向个人开发者开放上传。
- 上传页 iframe `webCenter/upload`，文件输入 `input[type=file][name=file]`，等到「上传成功」。
- 表单：`button[aria-label="选择专辑"]`、`input[placeholder="请输入声音标题"]`、`input[type=radio][value="true"]`（AI 合成）、同意协议、`button[aria-label="确认发布"]`。
- **专辑选择三级回退**：`album_name` → `album_aliases` → 搜索框 `input[placeholder="搜索你想要找的专辑"]`。改名后必须把旧名留在 aliases 里，否则报「专辑下拉里找不到」。
- 单集简介输入框常不可见，脚本会跳过（不影响发布）。
- 提交后 iframe 被销毁是正常现象，不要当成失败；到作品列表复核标题。
- 成功后写 `pending/<date>/status.json`（`status=published`、`verified=true`、`review_status=审核中`）；重跑时若已发布则跳过，避免重复上架。
- 登录失效会跳到 `passport.ximalaya.com`，需重跑 `login_ximalaya.py`。

## 喜马拉雅后台要点

- 创作中心 `https://studio.ximalaya.com/opus`，内容在 iframe `anchor-opus/opus`；专辑列表与「声音」列表是同一页的标签页。
- 专辑编辑页 iframe `albumMgr`（形如 `album/editFree/<album_id>`）：默认只读，需先点「修改」进入编辑态；`#title` 专辑名、`#customTitle` 卖点（**≤20 字**，超了整张表单保存会被拦）、简介是 KindEditor 富文本。
- 封面上传：`input[type=file][accept*="PNG"]`，选图后会有裁剪弹窗，点「确定」，再保存整张表单。
- 单集行尾有「更多」图标按钮（`<use xlink:href="#more">`），里面有「删除」；删除有二次确认。
- 单集编辑页 iframe `sound/edit`，标题是文本输入框，保存按钮实际文字为「保 存」（含空格，匹配前要去掉空格）。
- 专辑名/封面/简介改动会触发审核（约 2 小时），审核期间列表仍可能显示旧名，属正常。

## 维护脚本

| 脚本 | 用途 |
| --- | --- |
| `fix_album_meta.py` / `read_album_meta.py` | 修改、回读专辑名 / 卖点 / 简介 |
| `upload_cover.py` | 上传专辑封面 |
| `delete_tracks.py` / `list_tracks.py` | 删除、查看单集 |
| `rename_one.py` / `rename_episodes.py` | 重命名单集标题 |
| `check_album.py` | 查看专辑管理页 |
| `create_album.py` | 新建专辑（分类、封面、卖点、标签、协议） |

## 定时任务

- 本地任务要求电脑开机且已登录 Windows；云端任务无法访问本机脚本、venv 与 Cookie。
- Windows 计划任务 `DailyNewsPodcast`：每天 06:00 执行 `run_daily_scheduled.bat`（`-StartWhenAvailable`、`-MultipleInstances IgnoreNew`、`-LogonType Interactive`）。
- 排查：`Get-ScheduledTaskInfo -TaskName DailyNewsPodcast` 看 LastResult，并查 `logs/scheduler/scheduler.log` 里当天 06:00 的 `START → END exit=0`。
- 每日 06:10 另有一条检查补跑自动化：核对任务结果、日志与 `pending/<date>/status.json`，异常才在 `PYTHONIOENCODING=utf-8` 下补跑 bat。

## 常见故障

- **`run_daily_scheduled.bat` 必须保持 CRLF**：cmd.exe 不认纯 LF，整份脚本会被当成一行解析，任务显示 Running 却不写日志、python 挂死。仓库已用 `.gitattributes` 锁定 `*.bat eol=crlf`。
- **GBK 编码崩溃**：计划任务 stdout 重定向到文件时 Python 默认 GBK；`run_daily.py` 已强制 UTF-8 + `errors="replace"`，bat 里也有 `chcp 65001` 与 `PYTHONIOENCODING=utf-8`。
- **专辑卖点超 20 字**：页面报「字数过多」，整张表单保存被拦，看起来像改名没生效。
- **KindEditor 简介写不进去**：要操作 iframe 里的 body（或 `KindEditor.instances[0].html()+sync()`），不是普通 textarea。
- **上传页专辑下拉显示旧名**：CDN 缓存，用 aliases 兼容；仍找不到就用搜索框。
- **改稿后语音串段**：清 `data/<date>/segments/` 再跑。
- **提交后误判失败**：iframe detach 正常，去作品列表复核；平台还有「审核中」状态，不是没发布。

## 安全说明

- 不要提交 `config.json`、`config/ximalaya_cookies.json`、`audio/`、`data/`、`logs/`、`pending/`；`.gitignore` 已排除。
- 喜马拉雅个人账号不支持官方开放平台 API 自动上传，本项目用浏览器登录态实现。
