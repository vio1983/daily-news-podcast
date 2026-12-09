#!/usr/bin/env python3
"""播报韵律编排：把平铺的新闻长文加工成有换气、有起伏的主播节奏。

edge-tts 免费接口会把文本 XML 转义并拒绝一切 SSML 标签（实测 <break>/<prosody>/
<emphasis> 均被服务端以 1007 断开），所以这里不注入 SSML，改用三条纯文本手段：

  1. 段落边界换成换行标记，长句在转折/承接连词前补逗号，制造换气点；
  2. 按句末边界把长文切成若干「气息块」，优先在段落边界断开；
  3. 每块给出略有起伏的 rate / pitch（开场慢起、主体流动、收尾放缓下沉），
     由 synthesize.py 分块合成后在块间插入短静音，模拟主播换气。

只作用于「送 TTS 之前」的文本，不改动 script.json / script.txt 的稿面内容；
关闭 config.json 的 prosody.enabled 即可完全回到原来的单次合成。
"""
from __future__ import annotations

import re

# 转折 / 承接连词：长句里在这些词前补一个逗号，让句子有呼吸而不是一口气平读
# 不含单独的「同时」：避免把「与此同时」从中间切成「与此，同时」
CONNECTORS = (
    "不过", "但是", "然而", "另外", "此外", "目前", "其中", "因此",
    "所以", "而且", "并且", "对此", "与此同时", "另一方面", "事实上",
    "相比之下", "值得注意的是", "结果表明", "报道称", "据悉",
)
_SENT_END = "。！？!?；;"
_INNER = "，,、：:；;"
# 中文之间的空格是数字报段落分隔（见 fetch_news.clean_dskb_body），换成换行标记
_PARA_GAP = re.compile(r"(?<=[\u4e00-\u9fff。！？；：，])[ \u3000]+(?=[\u4e00-\u9fff])")

# 块的语速/音高起伏。基准是 config 的 rate=-4%，只做小幅偏移，避免夸张或拼接跳变。
RATE_OPEN = "-7%"     # 开场/标题：慢、清晰
RATE_BODY_A = "-1%"   # 主体：略快， flowing
RATE_BODY_B = "-4%"   # 主体：回到基准
RATE_CLOSE = "-9%"    # 收尾：放慢
PITCH_OPEN = "+1Hz"
PITCH_BODY = "+0Hz"
PITCH_CLOSE = "-1Hz"


def prosody_text(text: str) -> str:
    """只补标点、不改文字；段落边界用换行标记，供分块时优先断开。"""
    text = (text or "").strip()
    text = _PARA_GAP.sub("\n", text)
    # 长句里在连词前补逗号：仅当这半句已连续 20+ 字没有任何句内标点时。
    # 不针对数字/日期做处理——那会把「12月9日」「7:40」拆坏。
    for kw in sorted(CONNECTORS, key=len, reverse=True):
        text = re.sub(
            rf"([^{_INNER}{_SENT_END}\n]{{20,}})({kw})",
            r"\1，\2",
            text,
        )
    text = re.sub(r"，{2,}", "，", text)
    text = re.sub(r"，(?=[。！？])", "", text)
    return text


def split_chunks(text: str, chunk_chars: int = 220, max_chunks: int = 6) -> list[str]:
    """按句末边界切成气息块，字数尽量均衡，优先在段落边界处断开。

    返回纯文本块（换行标记已去掉）。短文本 / 单句返回单块，调用方直接走单次合成。
    """
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    sentences: list[tuple[str, bool]] = []  # (句子, 是否为该段落末句)
    for para in paras:
        ss = [s for s in re.split(r"(?<=[。！？])", para) if s.strip()]
        for i, s in enumerate(ss):
            sentences.append((s, i == len(ss) - 1))
    if not sentences:
        return []

    total = sum(len(s) for s, _ in sentences)
    n = max(1, min(max_chunks, -(-total // max(1, chunk_chars))))
    if n <= 1 or len(sentences) == 1:
        return ["".join(s for s, _ in sentences)]

    target = total / n
    chunks: list[str] = []
    buf: list[str] = []
    cur = 0
    for i, (sent, para_end) in enumerate(sentences):
        buf.append(sent)
        cur += len(sent)
        slots = n - len(chunks) - 1
        if slots <= 0:          # 已是最后一块，收下剩余全部
            continue
        left = len(sentences) - i - 1
        if left <= slots:       # 必须切开，否则后面的块分不到句子
            pass
        elif cur < target * (0.6 if para_end else 1.0):
            continue
        chunks.append("".join(buf))
        buf, cur = [], 0
    if buf:
        chunks.append("".join(buf))
    return [c.strip() for c in chunks if c.strip()]


def block_params(i: int, n: int, base_rate: str, base_pitch: str) -> tuple[str, str]:
    """返回第 i 块的 (rate, pitch)：开场慢起、主体轻微起伏、收尾放缓下沉。"""
    if n <= 1:
        return base_rate, base_pitch
    if i == 0:
        return RATE_OPEN, PITCH_OPEN
    if i == n - 1:
        return RATE_CLOSE, PITCH_CLOSE
    return (RATE_BODY_A if i % 2 else RATE_BODY_B), PITCH_BODY
