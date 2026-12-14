# -*- coding: utf-8 -*-
"""零宽度字符隐写。封装 zero_width_lib，并复刻原程序的"保护"模式与解析重试逻辑。"""
import zero_width_lib as zwlib

ZERO_WIDTH = ["\u200c", "\u200d", "\u200b", "\ufeff", "\u200e", "\u200f"]
DEFAULT_INTERVAL = 5


def encode(visible: str, hidden: str) -> str:
    """隐写：把 hidden 编成零宽字符插进 visible。"""
    return zwlib.encode(visible or "", hidden or "")


def encode_protect(visible: str, hidden: str, interval: int = DEFAULT_INTERVAL) -> str:
    """保护模式：按词分组，把零宽串插在每组的接缝里，降低被整体清除的概率。"""
    import jieba

    separator = zwlib.t2z(hidden or "")
    words = jieba.lcut(visible or "")
    groups = []
    start = 0
    while True:
        group = words[start:start + interval]
        if not group:
            break
        groups.append("".join(group))
        start += interval
    if not groups:
        return separator
    if len(groups) > 1:
        return separator.join(groups)
    return groups[0] + separator


def decode(text: str) -> str:
    """解析：去掉开头残留的零宽字符，再逐个字符右移重试，直到能解出内容。"""
    text = (text or "").rstrip("\n") + "a"
    for index, char in enumerate(text):
        if char not in ZERO_WIDTH:
            text = text[index:]
            break
    while True:
        try:
            decoded = zwlib.decode(text)
            assert len(decoded)
        except Exception:      # noqa: BLE001 - 库在解不出时抛各种异常，统一按失败处理
            text = text[1:]
            if not text:
                return "未发现隐写信息"
        else:
            return decoded
