# -*- coding: utf-8 -*-
"""Base64 与 emoji 编码。规则与原版一致。"""
import ast
import base64

B64_TO_EMOJI = {
    'A': '😃', 'B': '😄', 'C': '😆', 'D': '😅', 'E': '🤣', 'F': '😂', 'G': '🙂', 'H': '🙃',
    'I': '😉', 'J': '😊', 'K': '🐵', 'L': '😍', 'M': '🐒', 'N': '😘', 'O': '😇', 'P': '😚',
    'Q': '🐶', 'R': '😋', 'S': '😜', 'T': '🤗', 'U': '🐱', 'V': '🦁', 'W': '🤔', 'X': '😴',
    'Y': '😷', 'Z': '🤒', 'a': '🤕', 'b': '🤢', 'c': '🐴', 'd': '🤧', 'e': '🐮', 'f': '🐷',
    'g': '😵', 'h': '🐭', 'i': '😎', 'j': '🤓', 'k': '🐧', 'l': '😟', 'm': '😯', 'n': '😳',
    'o': '😲', 'p': '🐸', 'q': '🍋', 'r': '😧', 's': '😥', 't': '😢', 'u': '😭', 'v': '😱',
    'w': '😖', 'x': '😣', 'y': '😓', 'z': '🌶', '0': '👻', '1': '💖', '2': '💌', '3': '💔',
    '4': '👰', '5': '🍖', '6': '🎅', '7': '💇', '8': '🚶', '9': '🏇', '+': '🛀', '/': '🛌',
    '=': '💏',
}
EMOJI_TO_B64 = {emoji: char for char, emoji in B64_TO_EMOJI.items()}


def to_emoji(b64_text: str) -> str:
    return "".join(B64_TO_EMOJI.get(char, char) for char in b64_text)


def from_emoji(emoji_text: str) -> str:
    return "".join(EMOJI_TO_B64.get(char, "?") for char in emoji_text)


# 密文编码：页面下拉框直接显示这两个名字，内部统一成小写比较。
CIPHER_ENCODINGS = ("Base64", "emoji")


def cipher_name(value="Base64") -> str:
    """把界面上的密文编码换成内部名，不在表里就抛 ValueError。"""
    name = str(value or CIPHER_ENCODINGS[0]).strip().lower()
    if name not in ("base64", "emoji"):
        raise ValueError("不支持的密文编码：%s" % value)
    return name


def wrap_cipher(b64_text: str, value="Base64") -> str:
    """Base64 密文按选择输出：emoji 时逐字符映射，Base64 时原样返回。"""
    return to_emoji(b64_text) if cipher_name(value) == "emoji" else b64_text


def unwrap_cipher(text: str, value="Base64") -> str:
    """解密前把密文还原成 Base64；emoji 里有认不出的字符说明编码选错了。"""
    if cipher_name(value) != "emoji":
        return text
    restored = from_emoji(text)
    if "?" in restored:
        raise ValueError("密文里混有无法识别的 emoji，请确认密文编码选对了")
    return restored


def _to_bytes(text: str, encoding: str) -> bytes:
    if encoding == "字节码":
        value = ast.literal_eval(text.strip())
        if not isinstance(value, (bytes, bytearray)):
            raise ValueError("字节码模式下请输入 b'…' 形式的字节串")
        return bytes(value)
    if encoding == "gbk":
        return text.encode("gbk")
    return text.encode("utf-8")


def encode(text: str, encoding="utf-8", emoji=False) -> str:
    b64_text = base64.b64encode(_to_bytes(text, encoding)).decode("utf-8")
    return to_emoji(b64_text) if emoji else b64_text


def decode(text: str, encoding="utf-8", emoji=False) -> str:
    b64_text = from_emoji(text) if emoji else text
    raw = base64.b64decode(b64_text)
    if encoding == "字节码":
        return str(raw)
    if encoding == "gbk":
        return raw.decode("gbk")
    return raw.decode("utf-8")
