# 流水线细节与排错

## 目录约定

脚本所在目录为项目根目录：

- `data/<date>/`：候选新闻、播报稿、分段音频、manifest。
- `audio/`：最终 MP3。
- `logs/`：每日日志和失败页面 dump。
- `pending/<date>/`：降级待发布音频与状态。
- `config/`：浏览器登录态文件。
- `assets/`：封面资源。

## 新闻源结论

实测结论（2026-12）：

- 可用：中国新闻网滚动页 `https://www.chinanews.com.cn/scroll-news/news{page}.html`，以及 `china.xml`、`world.xml`、`finance.xml`、`society.xml`、`importnews.xml`。
- 不可用：人民网 RSS 最新停留在 2025，新华网 RSS 停留在 2022，新浪 RSS 停留在 2018，Google News 与 BBC 中文 RSS 在当前网络不可达。
- 抓取滚动页最多 45 页；遇到早于目标日期的条目且当前页无目标日期条目时停止。

## 时长控制

- 中文播报约 300 字/分钟（云扬 +8% 附近）。
- `synthesize.py` 会先合成所有候选分段，测量每段真实时长，再按国内/国际预算选择条目。
- 默认目标 10 分钟，容差 45 秒；试跑结果为 626 秒（10 分 26 秒）。
- 段落间静音由 ffmpeg 生成，默认 0.6 秒。
- 最终输出 128kbps；低于 128kbps 时喜马拉雅页面会提示“音质较低”。

## 缓存规则

- `synthesize.py` 会跳过已存在且大于 1KB 的 `seg_XXX.mp3`。
- 修改 `voice`、`rate`、播报文案后必须删除 `data/<date>/segments/`，否则仍使用旧音频。
- 已发布的喜马拉雅声音不会因本地重新合成而改变；需要手动编辑或重新发布。

## 常见故障

- `audioop`/`pyaudioop` 错误：Python 3.13 移除了 `audioop`，不要依赖 pydub；本技能改用 ffmpeg 直接拼接。
- ffmpeg 拼接出现非单调 DTS：使用重编码参数 `-c:a libmp3lame -b:a 128k -ar 24000 -ac 1`，不要用 `-c copy`。
- `mutagen.id3.error: an ID3 tag already exists`：先判断 `tags.tags is None` 再 `add_tags()`。
- 选择循环卡死：国内/国际预算都耗尽时循环必须退出，否则会空转。
- 发布误判失败：提交后 iframe detach 属正常；应去作品列表复核标题。
- 登录态失效：上传页跳到 `passport.ximalaya.com`；重新运行 `login_ximalaya.py`。
