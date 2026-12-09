#!/usr/bin/env python3
"""Azure Speech 试听：用新闻播报风格 + 完整 SSML 生成「主播味」播报，与 edge-tts 基线对比。

为什么值得试：edge-tts 的免费端点会转义并拒绝一切 SSML 标签（实测 <break>/<prosody>/
<mstts:express-as> 全部返回 close code 1007），只有纯文本可用；Azure Speech 则完整支持
express-as 风格、styledegree、<break>、<prosody contour>（语调曲线）与嵌套 prosody，
能在一次合成里做出真正的抑扬顿挫，无需分块拼接。

凭据（二选一，都不要提交）：
  1) 环境变量 SPEECH_KEY / SPEECH_REGION
  2) config.json 的 azure_speech: {"key": "...", "region": "<资源所在区域>"}
Azure Speech 免费层 F0 每月 50 万字符，本流水线每期约 1 万字，足够用。

用法：
  python azure_tts.py --dry-run          # 不联网，只导出/预览将要发送的 SSML
  python azure_tts.py                    # 生成 D1~D4 四个试听样本到 audio/
  python azure_tts.py --list-voices      # 有凭据时列出 zh-CN 可用音色与风格
  python azure_tts.py --text "..."       # 自定义文本
  python azure_tts.py --only D2          # 只跑指定组合
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
from xml.sax.saxutils import escape as xml_escape

ROOT = pathlib.Path(__file__).resolve().parent
SAMPLE_FILE = ROOT / "data" / "azure_sample.txt"   # 与 preview_A/B/C 同一条真实新闻

DEFAULT_TEXT = (
    "各位听众，早上好。今天是12月9日，星期三。先来看一条教育新闻。"
    "上周日，都市快报报道了杭州上城区初中学校陆续发通知，周一开始不再统一要求7:40前到校的消息。"
    "杭州市建兰中学、杭州中学、钱江外国语实验学校等学校，上周日就已经全校通知，从周一早上开始实行。"
    "昨天一早，有正式推迟上学的学校老师观察到，学校的到校高峰比以往延迟了10到15分钟，连校门口的交通情况都好了不少。"
    "不过也有家长担心，通知发了会不会还是老样子。关于推迟到校，很多杭州家长还在等好消息。"
    "目前，其他城区表示还在商量、研判中。"
)

# (输出名, 音色, express-as 风格, styledegree, 是否启用逐句 prosody/contour)
# 风格均按 Microsoft Learn「voice styles and roles」表中对应音色实际支持的值选取。
PRESETS = [
    ("D1_yunyang_newscast_casual", "zh-CN-YunyangNeural", "newscast-casual", 1.3, False),
    ("D2_yunyang_full_prosody", "zh-CN-YunyangNeural", "newscast-casual", 1.3, True),
    ("D3_xiaoxiao_newscast", "zh-CN-XiaoxiaoNeural", "newscast", 1.2, True),
    ("D4_yunze_documentary", "zh-CN-YunzeNeural", "documentary-narration", 1.1, True),
]


def load_credentials() -> tuple[str, str]:
    key = os.environ.get("SPEECH_KEY", "").strip()
    region = os.environ.get("SPEECH_REGION", "").strip()
    try:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        local = cfg.get("azure_speech", {})
    except Exception:
        local = {}
    key = key or str(local.get("key", "")).strip()
    region = region or str(local.get("region", "")).strip()
    return key, region


def load_text(explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    if SAMPLE_FILE.exists():
        return SAMPLE_FILE.read_text(encoding="utf-8").strip()
    return DEFAULT_TEXT


def build_ssml(text: str, voice: str, style: str, degree: float, prosody_on: bool) -> str:
    """构造 Azure SSML。prosody_on 时逐句给 rate + contour，并插入精确停顿。"""
    if not prosody_on:
        body = f"<s>{xml_escape(text)}</s>"
    else:
        raw = [s for s in re.split(r"(?<=[。！？])", text) if s.strip()]
        sents: list[str] = []
        for s in raw:
            # 合并「？。」这类连续标点产生的孤立标点片段，避免切出只含句号的空句
            if sents and all(ch in "。！？，、；：" for ch in s.strip()):
                sents[-1] += s
            else:
                sents.append(s)
        n = len(sents)
        parts: list[str] = []
        for i, s in enumerate(sents):
            if i == 0:                       # 片头/标题：慢起、微微上扬
                rate, contour = "-8%", "(0%,+1Hz) (50%,+2Hz) (100%,+0Hz)"
            elif i == n - 1:                 # 收尾：放缓、下沉
                rate, contour = "-9%", "(0%,+0Hz) (100%,-3Hz)"
            else:                            # 主体：轻微流动
                rate = "-2%" if i % 2 else "-4%"
                contour = "(0%,+0Hz) (40%,+1Hz) (100%,-1Hz)"
            # <break> 不能嵌在 <prosody> 内（Azure 对 prosody 子元素有约束），
            # 因此让逐句 <prosody> 与 <break> 平级放在 express-as 下。
            parts.append(f'<s><prosody rate="{rate}" contour="{contour}">'
                         f'{xml_escape(s)}</prosody></s>')
            if i == 0:
                parts.append('<break time="380ms"/>')     # 报完题目换气
            elif i % 3 == 0:
                parts.append('<break time="260ms"/>')     # 段落间换气
        body = "".join(parts)
    # Azure WebSocket SSML 端点只认小写 .../synthesis；W3C 标准的大写
    # .../Synthesis 会被 1007 拒绝并提示 "Please provide default namespace"。
    # 引号单双无关，与 mstts 标签无关。实测 2026-12-09。
    return (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
        "xmlns:mstts='https://www.w3.org/2001/mstts' xml:lang='zh-CN'>"
        f"<voice name='{voice}'>"
        f"<mstts:express-as style='{style}' styledegree='{degree}'>"
        f"{body}"
        "</mstts:express-as></voice></speak>"
    )


def synthesize(ssml: str, out_mp3: pathlib.Path, key: str, region: str) -> int:
    import azure.cognitiveservices.speech as speechsdk

    cfg = speechsdk.SpeechConfig(subscription=key, region=region)
    cfg.set_speech_synthesis_output_format(
        speechsdk.SpeechSynthesisOutputFormat.Audio24Khz48KBitRateMonoMp3
    )
    synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
    result = synth.speak_ssml_async(ssml).get()
    if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
        out_mp3.write_bytes(result.audio_data)
        return len(result.audio_data)
    detail = result.cancellation_details
    raise RuntimeError(
        f"合成失败 reason={result.reason}, cancel={detail.reason}, {detail.error_details}"
    )


def normalize(src: pathlib.Path, dst: pathlib.Path) -> None:
    """统一到项目音频规格 128kbps / 24kHz / 单声道，便于与 A/B/C 直接对比。"""
    import imageio_ffmpeg

    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src),
         "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "24000", "-ac", "1", str(dst)],
        check=True,
    )


def list_voices(key: str, region: str) -> None:
    import azure.cognitiveservices.speech as speechsdk

    cfg = speechsdk.SpeechConfig(subscription=key, region=region)
    synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
    result = synth.get_voices_async("zh-CN").get()
    print(f"zh-CN 音色共 {len(result.voices)} 个，以下是支持风格的部分：")
    for v in result.voices:
        styles = getattr(v, "style_list", None) or []
        if styles:
            print(f"  {v.short_name:<42} {', '.join(styles)}")


CREDENTIAL_HINT = """
缺少 Azure Speech 凭据。任选一种方式（密钥不要写进任何会提交的文件）：

  A. 环境变量（当前会话临时生效）
     set SPEECH_KEY=<你的密钥>
     set SPEECH_REGION=<资源所在区域>

  B. config.json 的 azure_speech 段（该文件已被 .gitignore 排除，不会提交）
     "azure_speech": {"key": "<你的密钥>", "region": "<资源所在区域>"}

重要：SPEECH_REGION 必须与资源「密钥和终结点」页的「位置/区域」完全一致
（如 australiaeast、eastasia）。密钥按区域签发，填错会返回 401。

获取密钥（有免费额度，约 2 分钟）：
  1. 登录 https://portal.azure.com → 创建资源「语音 / Speech」（发布者 Microsoft）
  2. 定价层选 Free F0（每月 50 万字符免费）；中文播报建议区域选 eastasia
  3. 资源页「密钥和终结点」复制 Key 1 与 Location/Region

填好后重跑： .venv\\Scripts\\python.exe azure_tts.py
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只导出 SSML，不调用服务")
    ap.add_argument("--list-voices", action="store_true")
    ap.add_argument("--text", help="自定义文本，默认用与 A/B/C 相同的真实新闻")
    ap.add_argument("--only", help="只跑一个组合，如 D2")
    args = ap.parse_args()

    text = load_text(args.text)
    key, region = load_credentials()
    print(f"[azure] 文本 {len(text)} 字 | 凭据: {'已配置' if key and region else '未配置'}")

    if args.dry_run or not (key and region):
        for name, voice, style, degree, prosody_on in PRESETS:
            ssml = build_ssml(text, voice, style, degree, prosody_on)
            print(f"\n--- {name} | {voice} | style={style} degree={degree} | prosody={prosody_on} ---")
            print(ssml[:420] + (" ..." if len(ssml) > 420 else ""))
        preview = ROOT / "data" / "azure_ssml_preview.xml"
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_text(
            build_ssml(text, *PRESETS[1][1:4], True), encoding="utf-8"
        )
        print(f"\n[azure] 完整 SSML 样例已写入 {preview}")
        if not (key and region):
            print(CREDENTIAL_HINT)
            return 2
        return 0

    if args.list_voices:
        list_voices(key, region)
        return 0

    out_dir = ROOT / "audio"
    out_dir.mkdir(exist_ok=True)
    for name, voice, style, degree, prosody_on in PRESETS:
        if args.only and not name.startswith(args.only):
            continue
        ssml = build_ssml(text, voice, style, degree, prosody_on)
        raw = out_dir / f"_{name}_raw.mp3"
        final = out_dir / f"preview_{name}.mp3"
        try:
            size = synthesize(ssml, raw, key, region)
            normalize(raw, final)
            raw.unlink(missing_ok=True)
            print(f"[azure] {name}: {len(ssml)} 字符 SSML -> {size} bytes -> {final.name}")
        except Exception as exc:
            print(f"[azure] {name} 失败: {exc}", file=sys.stderr)
            if "401" in str(exc) or "Authentication" in str(exc):
                print(CREDENTIAL_HINT, file=sys.stderr)
                return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
