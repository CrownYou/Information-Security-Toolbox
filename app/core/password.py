# -*- coding: utf-8 -*-
"""强密码生成：字符集选择、排除字符、长度、一次生成 5 条。"""
import random

DIGITS = "0123456789"
UPPER_EN = "QWERTYUIOPASDFGHJKLZXCVBNM"
LOWER_EN = "qwertyuiopasdfghjklzxcvbnm"
UPPER_GREEK = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
LOWER_GREEK = "αβγδεζηθικλμνξοπρστυφχψω"
UPPER_RUSSIAN = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЫЭЮЯ"
LOWER_RUSSIAN = "абвгдеёжзийклмнопрстуфхцчшщыэюя"
SPECIALS = "`~!@#$%^&*()-=_+[]{}\\|;:'\",.<>/?"

GROUPS = (
    ("digits", "数字", DIGITS),
    ("upper_en", "大写英文字母", UPPER_EN),
    ("lower_en", "小写英文字母", LOWER_EN),
    ("upper_greek", "大写希腊字母", UPPER_GREEK),
    ("lower_greek", "小写希腊字母", LOWER_GREEK),
    ("upper_ru", "大写俄语字母", UPPER_RUSSIAN),
    ("lower_ru", "小写俄语字母", LOWER_RUSSIAN),
    ("specials", "特殊符号", SPECIALS),
)


def build_charset(selected, custom="", exclude=""):
    """按选中的字符集拼出候选字符，去掉重复与排除字符。"""
    chars = []
    for key, _label, table in GROUPS:
        if selected.get(key):
            chars.append(table)
    if selected.get("custom"):
        chars.append(custom or "")
    pool = set("".join(chars))
    drop = set(exclude or "")
    return "".join(sorted(pool - drop))


def generate(charset, length, count=5, rng=None):
    if not isinstance(length, int) or length < 1:
        raise ValueError("字符串的长度应为正整数")
    rng = rng or random.SystemRandom()
    if not charset:
        return ["" for _ in range(count)]
    return ["".join(rng.choice(charset) for _ in range(length)) for _ in range(count)]
