# -*- coding: utf-8 -*-
"""Shamir 秘密分享的纯逻辑：密钥、分片、拼凑、份额文件读写。不 import Qt。

沿用原版的 pycryptodome Shamir（GF(2^128) 上的多项式，秘密正好 16 字节）。
份额文件仍是 pickle 的 (序号, 16 字节) 元组，文件名 Shamir_share_<序号>.shamir，
所以原版生成的碎片可以直接拿来拼，本页生成的碎片原版也认。
读别人的碎片用受限 Unpickler，只放行元组、整数、字节，不会执行文件里的对象。
"""
import base64
import os
import pickle
import re
import secrets

from Crypto.Protocol.SecretSharing import Shamir

KEY_BYTES = 16
FOLDER = "Shamir_Shares"
SHARE_PREFIX = "Shamir_share_"
SHARE_SUFFIX = ".shamir"


def new_key_text():
    """生成一把随机的 16 字节会话密钥，返回 Base64 文本。"""
    return key_text(secrets.token_bytes(KEY_BYTES))


def key_text(raw):
    return base64.b64encode(raw).decode("ascii")


def key_bytes(text):
    """解析界面上的 Base64 会话密钥，返回 16 字节原始密钥。"""
    text = (text or "").strip()
    if not text:
        raise ValueError("请先填入或刷新一把会话密钥")
    try:
        raw = base64.b64decode(text, validate=True)
    except ValueError as exc:
        raise ValueError("会话密钥不是合法的 Base64") from exc
    if len(raw) != KEY_BYTES:
        raise ValueError("会话密钥应为 %d 字节，Base64 后正好 24 个字符" % KEY_BYTES)
    return raw


def split(secret, threshold, count):
    """把 16 字节秘密拆成 count 片，任意 threshold 片可拼回，返回 [(序号, 字节)]。"""
    threshold, count = int(threshold), int(count)
    if not 2 <= threshold <= count:
        raise ValueError("门限 t 必须满足 2 ≤ t ≤ n（现在 t=%d，n=%d）" % (threshold, count))
    if len(secret) != KEY_BYTES:
        raise ValueError("只能拆 %d 字节的秘密，当前是 %d 字节" % (KEY_BYTES, len(secret)))
    return Shamir.split(threshold, count, secret)


def combine(shares):
    """拼回秘密。少于门限时也能算，但结果是错的，所以提示至少要两片。"""
    shares = list(shares)
    if len(shares) < 2:
        raise ValueError("至少要两片密钥碎片")
    return Shamir.combine(shares)


def share_filename(index):
    return "%s%d%s" % (SHARE_PREFIX, int(index), SHARE_SUFFIX)


def default_folder():
    """原版把碎片放在程序目录的 Shamir_Shares 里。"""
    return os.path.join(os.getcwd(), FOLDER)


def save_shares(shares, folder):
    """逐片写成 Shamir_share_<序号>.shamir，返回写出的路径列表。"""
    folder = (folder or "").strip()
    if not folder:
        raise ValueError("请先选择保存碎片的文件夹")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise ValueError("无法创建保存碎片的文件夹：%s" % exc) from exc
    paths = []
    for index, share in shares:
        path = os.path.join(folder, share_filename(index))
        with open(path, "wb") as stream:
            pickle.dump((int(index), share), stream)
        paths.append(path)
    return paths


def parse_share_paths(text):
    """把碎片路径拆开：英文逗号、中文逗号、换行都能分隔。"""
    parts = re.split(r"[,，\n]", text or "")
    paths = [part.strip().strip('"') for part in parts if part.strip()]
    if not paths:
        raise ValueError("请先选择或填入至少两片密钥碎片")
    return paths


def load_shares(paths):
    """按顺序读取碎片文件，返回 [(序号, 字节)]；坏文件带上文件名报错。"""
    return [load_share(path) for path in paths]


def load_share(path):
    try:
        with open(path, "rb") as stream:
            value = _ShareUnpickler(stream).load()
    except OSError as exc:
        raise ValueError("读不了碎片文件 %s：%s" % (os.path.basename(path), exc)) from exc
    except Exception as exc:      # noqa: BLE001 - unpickle 抛的异常类型很杂，统一转成边界错误
        raise ValueError("碎片文件内容不正确：%s" % os.path.basename(path)) from exc
    return _check_share(value, path)


class _ShareUnpickler(pickle.Unpickler):
    """只放行基础类型；碎片里如果夹带对象，直接拒绝。"""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("碎片文件里含有不允许的对象：%s.%s" % (module, name))


def _check_share(value, path):
    name = os.path.basename(path)
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError("碎片文件内容不正确：%s" % name)
    index, share = value
    if not isinstance(index, int) or isinstance(index, bool) or not 1 <= index <= 255:
        raise ValueError("碎片编号必须是 1 到 255 的整数：%s" % name)
    if not isinstance(share, bytes) or len(share) != KEY_BYTES:
        raise ValueError("碎片内容必须是 %d 字节：%s" % (KEY_BYTES, name))
    return index, share
