# -*- coding: utf-8 -*-
"""哈希计算。输出格式与原 Tkinter 版逐条对齐。"""
import binascii
import hashlib
import zlib

from Crypto.Hash import MD4, RIPEMD160

ALGORITHMS = ["CRC32", "MD4", "MD5", "SHA-1", "SHA-256", "SHA-384", "SHA-512", "SHA-224", "BLAKE2B", "RipeMD160"]

# 原程序界面上的 SHA-224 实际调用的是 sha3_224，这里保持一致
SHA224_IS_SHA3 = True


def _new_hasher(algorithm):
    if algorithm == "MD4":
        return MD4.new()
    if algorithm == "RipeMD160":
        return RIPEMD160.new()
    factories = {
        "MD5": hashlib.md5,
        "SHA-1": hashlib.sha1,
        "SHA-256": hashlib.sha256,
        "SHA-384": hashlib.sha384,
        "SHA-512": hashlib.sha512,
        "SHA-224": hashlib.sha3_224,
        "BLAKE2B": hashlib.blake2b,
    }
    if algorithm not in factories:
        raise ValueError("未知算法：%s" % algorithm)
    return factories[algorithm]()


def digest(algorithm, data: bytes) -> bytes:
    if algorithm == "CRC32":
        return binascii.crc32(data).to_bytes(4, "big")
    hasher = _new_hasher(algorithm)
    hasher.update(data)
    return hasher.digest()


def variants_for(algorithm):
    if algorithm == "CRC32":
        return ["十六进制", "十进制", "二进制"]
    if algorithm == "MD5":
        return ["32位", "16位"]
    return []


def _format_crc32(value, variant):
    if variant == "十进制":
        return str(value)
    if variant == "二进制":
        # 原程序用 lstrip("0b")，值为 0 时会得到空串，这里照抄
        return str(bin(value)).lstrip("0b")
    return str(hex(value)).lstrip("0x")


def format_digest(algorithm, data: bytes, uppercase=True, variant=None) -> str:
    """按原程序的界面选项产出显示用的字符串。"""
    if algorithm == "CRC32":
        text = _format_crc32(binascii.crc32(data), variant or "十六进制")
    else:
        text = digest(algorithm, data).hex()
        if algorithm == "MD5" and variant == "16位":
            text = text[8:-8]
    return text.upper() if uppercase else text


def encode_text(text: str, encoding="utf-8") -> bytes:
    if encoding == "gbk":
        return text.encode("gbk")
    return text.encode("utf-8")


def format_file_digest(path, algorithm, uppercase=True, variant=None):
    """分块读取文件计算摘要，避免大文件整块读进内存。"""
    if algorithm == "CRC32":
        crc = 0
        with open(path, "rb") as stream:
            while True:
                block = stream.read(8 * 1024 * 1024)
                if not block:
                    break
                crc = zlib.crc32(block, crc)
        text = _format_crc32(crc, variant or "十六进制")
    else:
        hasher = _new_hasher(algorithm)
        with open(path, "rb") as stream:
            while True:
                block = stream.read(32 * 1024 * 1024)
                if not block:
                    break
                hasher.update(block)
        text = hasher.hexdigest()
        if algorithm == "MD5" and variant == "16位":
            text = text[8:-8]
    return text.upper() if uppercase else text
