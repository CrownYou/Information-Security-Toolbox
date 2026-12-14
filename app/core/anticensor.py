# -*- coding: utf-8 -*-
"""抗关键字审核的纯逻辑：零宽字符、近形字、文字纵向排列。不 import Qt。

零宽字符部分对齐原版 against_duplicate_check() 左半：
在 jieba 切出的词之间每隔 interval 个词插入 count 个特殊字符，三种字符表
（零宽度、窄宽空格、混合）与原版逐字一致；去除时把八种字符全部删掉。

近形字部分对齐原版 unvcode.unvcode 调用：候选表在 unvcode_table.py，
按 Unicode NFKC 分组、按字形像素方差升序排列，阈值 = 1 - 用户输入的相似性。
原版用 dont_replace.txt 保护若干字，这里对应 protect 参数。

纵向排列对齐原版 vertical_text()：换行先换成 4 个空格，按每行 per_line 个字
切成方块、补空格、转置，再用分隔符连接；英文、数字、空格后面补一个空格对齐。
还原需要相同的 per_line、方向与分隔符，并可选传入原文字数来去掉补位空格。
"""
import math
import random
import re

from app.core.unvcode_table import CANDIDATES as NEAR_FORM_TABLE
from app.core.unvcode_table import REVERSE as _NEAR_FORM_REVERSE

# 默认还原只处理“原字不是 ASCII”的候选，避免把原文里本来就有的全角逗号、
# 全角字母也一起改成半角；替换过 ASCII 字符时再显式放开。
_NEAR_FORM_REVERSE_TEXT = {
    candidate: key for candidate, key in _NEAR_FORM_REVERSE.items() if ord(key) >= 128}

# 原版 zero_width_list、half_width_list、mixed_list
ZERO_WIDTH = ("\u200e", "\u200f", "\u200c", "\u200d", "\u200b", "\ufeff")
HALF_WIDTH = ("\u200a", "\u00a0")
MIXED = ZERO_WIDTH + HALF_WIDTH
REMOVABLE = frozenset(MIXED)
KINDS = ("mix", "zero", "half")

# 原版 system_resource/dont_replace.txt 的默认内容
DEFAULT_PROTECT = "6中3上u1四Oo0S九丙《lc左七ej五天fak[82丁地三下》甲角9右"

_VERTICAL_PLACEHOLDER = "\3"


def _cut_words(text):
    """原版用 jieba.lcut；jieba 缺失时退化为逐字切分，插入位置仍然可用。"""
    global _jieba
    if _jieba is None:
        try:
            import logging

            import jieba

            jieba.setLogLevel(logging.WARNING)
            _jieba = jieba
        except Exception:               # noqa: BLE001 - 缺依赖时不该让页面打不开
            _jieba = False
    if _jieba:
        return _jieba.lcut(text)
    return list(text)


_jieba = None


def insert_special(text, interval=5, count=1, kind="mix", rng=None):
    """在词与词之间插入零宽字符/窄宽空格。"""
    text = str(text).rstrip("\n")
    try:
        interval = int(interval)
        count = int(count)
    except (TypeError, ValueError) as exc:
        raise ValueError("插入间隔和每处个数应为正整数") from exc
    if interval <= 0 or count <= 0:
        raise ValueError("插入间隔和每处个数应为正整数")
    if kind not in KINDS:
        raise ValueError("特殊字符种类只能是 mix、zero 或 half")
    if not text:
        return ""

    source = {"zero": ZERO_WIDTH, "half": HALF_WIDTH, "mix": MIXED}[kind]
    rng = rng or random.Random()
    words = _cut_words(text)
    if not words:
        return ""

    result = words[0]
    since = 0
    for word in words[1:]:
        since += 1
        if since == interval:
            connector = "".join(rng.choice(source) for _ in range(count))
            result = connector.join((result, word))
            since = 0
        else:
            result += word
    return result


def remove_special(text):
    """去掉零宽字符与窄宽空格，还原成肉眼看到的文字。"""
    return "".join(ch for ch in str(text).rstrip("\n") if ch not in REMOVABLE)


def count_special(text):
    return sum(1 for ch in str(text) if ch in REMOVABLE)


# ───────────── 近形字 ─────────────

def near_form_candidates(ch):
    """某个字的近形候选，按方差升序排列；没有候选返回空元组。"""
    return NEAR_FORM_TABLE.get(ch, ())


def replace_near_form(text, similarity=0.9, skip_ascii=True, protect=""):
    """逐字替换近形字，返回 (结果, 替换处数)。

    similarity 与原文一致，是“相似性”（0~1，越大越像）；内部阈值 = 1 - similarity。
    protect 里的字不替换，对应原版 dont_replace.txt 的用途。
    """
    text = str(text).rstrip("\n")
    try:
        similarity = float(similarity)
    except (TypeError, ValueError) as exc:
        raise ValueError("相似性应为 0 到 1 之间的小数") from exc
    if not 0 < similarity < 1:
        raise ValueError("相似性应在 0 和 1 之间（不含 0 和 1）")
    threshold = 1.0 - similarity
    protected = set(str(protect or ""))

    result = []
    replaced = 0
    for ch in text:
        if ch in protected or (skip_ascii and ord(ch) < 128):
            result.append(ch)
            continue
        candidates = NEAR_FORM_TABLE.get(ch)
        if not candidates:
            result.append(ch)
            continue
        candidate, difference = candidates[0]
        if difference > threshold:
            result.append(ch)
            continue
        result.append(candidate)
        replaced += 1
    return "".join(result), replaced


def restore_near_form(text, skip_ascii=True):
    """把近形字换回原字。候选表里没有的字符原样保留。

    skip_ascii=True 时只还原非 ASCII 的原字，和 replace_near_form 的默认行为对应；
    替换过 ASCII 字符（skip_ascii=False）时这里也要传 False，才能把全角字母、
    数字还原成半角。

    注意：这是按字符的逆向映射，不是加密解密。原文里本来就有的兼容字/全角字
    也会被换成对应的规范字，所以只在“替换后立刻还原”的语义下是精确的。
    """
    table = _NEAR_FORM_REVERSE_TEXT if skip_ascii else _NEAR_FORM_REVERSE
    return "".join(table.get(ch, ch) for ch in str(text))


# ───────────── 文字纵向排列 ─────────────

def arrange_vertical(text, per_line, right_to_left=False, separator="|"):
    """按原版规则把文字纵向排列。separator 为空表示不加分隔符。"""
    try:
        per_line = int(per_line)
    except (TypeError, ValueError) as exc:
        raise ValueError("每一行文字的长度应为正整数") from exc
    if per_line <= 0:
        raise ValueError("每一行文字的长度应为正整数")

    words = str(text).rstrip("\n").replace("\n", "    ")
    length = len(words)
    columns = int(math.ceil(length / float(per_line)))
    if length < columns * per_line and columns >= 1:
        words += " " * (columns * per_line - length)

    lines = []
    for j in range(columns):
        row = [words[i * columns + j] for i in range(per_line)]
        line = _VERTICAL_PLACEHOLDER.join(row)
        if right_to_left:
            line = line[::-1]
        lines.append(line)

    result = re.sub(r"([a-zA-Z0-9 ])", r"\1 ", "\n".join(lines))
    return result.replace(_VERTICAL_PLACEHOLDER, str(separator))


def _strip_alignment_space(cell):
    """去掉排列时给 ASCII 字母、数字、空格补的那个空格。"""
    if len(cell) == 2 and cell[1] == " " and re.match(r"[A-Za-z0-9 ]", cell[0]):
        return cell[0]
    return cell


def restore_vertical(text, per_line, right_to_left=False, separator="|", length=None):
    """还原纵向排列。length 是原文字数，用来去掉末尾补的空格。"""
    try:
        per_line = int(per_line)
    except (TypeError, ValueError) as exc:
        raise ValueError("每一行文字的长度应为正整数") from exc
    if per_line <= 0:
        raise ValueError("每一行文字的长度应为正整数")
    separator = str(separator)
    if not separator or separator.strip() == "":
        raise ValueError("没有分隔符（或分隔符是空格）时无法可靠还原，请换 | 或 I 等可见符号")

    text = str(text).rstrip("\n")
    if not text:
        if length not in (None, 0, "0"):
            raise ValueError("原文是空的，但填写了原文字数")
        return ""

    lines = text.split("\n")
    columns = len(lines)
    cells = []
    for index, line in enumerate(lines, 1):
        parts = line.split(separator)
        if len(parts) != per_line:
            raise ValueError(
                "第 %d 行切出 %d 段，与每行 %d 个字对不上，分隔符或每行字数可能填错了"
                % (index, len(parts), per_line))
        parts = [_strip_alignment_space(part) for part in parts]
        if right_to_left:
            parts.reverse()
        cells.append(parts)

    result = "".join(
        "".join(cells[j][i] for j in range(columns)) for i in range(per_line))
    if length is not None and str(length) != "":
        try:
            length = int(length)
        except (TypeError, ValueError) as exc:
            raise ValueError("原文字数应为非负整数") from exc
        if length < 0 or length > len(result):
            raise ValueError("原文字数与排列结果对不上，应为 0~%d" % len(result))
        result = result[:length]
    else:
        result = result.rstrip(" ")
    return result
