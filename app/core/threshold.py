# -*- coding: utf-8 -*-
"""t-of-n 门限签名 / 门限解密的 Qt 层封装，不 import Qt。

算法、份额格式、文件分包全部在 system_resource/ThresholdCrypto.py，这里只做：
1. 优先把仓库根目录加进 sys.path，让本仓库的 system_resource 被导入；
   本地缺失时再回退上一级目录的副本；
2. 把散落的字节/十六进制/Base64/JSON 转换收成页面直接可用的函数；
3. 放四个页面共享的模块级会话缓存，对应原 Tkinter 版的 session['group']。

份额文件 .tshare 是明文 JSON，字段见 system_resource/ThresholdCrypto.py；
文件密文 .tdec 是 encrypt_data() 的 JSON 数据包，额外带一个 name 字段记录原文件名。
"""
import base64
import hashlib
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
FALLBACK_ROOT = os.path.dirname(PROJECT_ROOT)
for _root in (FALLBACK_ROOT, PROJECT_ROOT):
    if _root in sys.path:
        sys.path.remove(_root)
    sys.path.insert(0, _root)

from system_resource import ThresholdCrypto as _tss  # noqa: E402

from app.core.encoding import unwrap_cipher, wrap_cipher  # noqa: E402

MIN_PARTIES = _tss.MIN_PARTIES
MAX_PARTIES = _tss.MAX_PARTIES
DEFAULT_T = 3
DEFAULT_N = 5
SHARE_SUFFIX = ".tshare"
PACKAGE_SUFFIX = ".tdec"
SIGN_SUFFIX = ".sign"
SIGNATURE_LENGTH = 130
DIGEST_CHUNK = 8 * 1024 * 1024
KEYS_DIR = "keys"
ThresholdError = _tss.ThresholdError

session = {"group": None}


# ─────────────────────── 密钥与份额 ───────────────────────

def generate_dealer_key(t, n):
    """生成 t-of-n 的组公钥与 n 份份额，返回 {"t","n","group_public_key","commitments","shares"}。"""
    return _tss.generate_dealer_key(t, n)


def verify_share(share):
    """用承诺自校验一份份额，结构不合法或份额被改都返回 False。"""
    return bool(_tss.verify_share(share))


def share_filename(index, n):
    return "share_%d_of_%d%s" % (index, n, SHARE_SUFFIX)


def save_share(path, share):
    _tss.save_share(path, share)
    return path


def load_share(path):
    return _tss.load_share(path)


def load_shares(paths):
    """读取一批 .tshare，返回 {index: share}；跨组、超量或单份损坏都抛 ThresholdError。"""
    paths = list(paths)
    if not paths:
        raise ThresholdError("没有选择份额文件")
    if len(paths) > MAX_PARTIES:
        raise ThresholdError("一次最多只能选择 %d 个份额文件" % MAX_PARTIES)
    loaded = {}
    for path in paths:
        try:
            share = _tss.load_share(path)
        except ThresholdError as exc:
            raise ThresholdError("%s：%s" % (os.path.basename(path), exc))
        loaded[share["index"]] = share
    _check_same_group(loaded.values())
    return loaded


def merge_shares(current, loaded):
    """把新导入的份额并进已有份额（同编号以新文件为准），跨组或超过 n 上限时报错。"""
    merged = dict(current)
    merged.update(loaded)
    if len(merged) > MAX_PARTIES:
        raise ThresholdError("最多只能同时使用 %d 个份额" % MAX_PARTIES)
    _check_same_group(merged.values())
    return merged


def default_export_folder():
    """份额默认导出到程序目录下的 keys，目录不存在就建出来。"""
    folder = os.path.join(PROJECT_ROOT, KEYS_DIR)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass        # 预填失败不该让页面打不开，真正导出时还会报具体原因
    return folder


def export_group(folder, group):
    """把整组份额导出成 share_<编号>_of_<n>.tshare，返回写出的路径列表。"""
    folder = (folder or "").strip()
    if not folder:
        raise ThresholdError("请先选择导出份额的文件夹")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise ThresholdError("无法创建导出文件夹：%s" % exc)
    paths = []
    for share in group["shares"]:
        path = os.path.join(folder, share_filename(share["index"], share["n"]))
        _tss.save_share(path, share)
        paths.append(path)
    return paths


def _check_same_group(shares):
    groups = {(share["t"], share["group_public_key"]) for share in shares}
    if len(groups) > 1:
        raise ThresholdError("所选份额不属于同一组（组公钥或 t 不一致）")


# ─────────────────────── 签名与验签 ───────────────────────

def threshold_sign(message, shares):
    """用至少 t 份份额门限签名，成功返回 {"ok": True, "signature": r+z, ...}。"""
    return _tss.threshold_sign(_as_bytes(message, "待签名消息"), list(shares))


def split_signature(signature):
    """把 130 个十六进制字符的 r+z 拆成 (r, z)，不合法抛 ValueError。"""
    text = "".join(str(signature or "").split()).lower()
    if len(text) != SIGNATURE_LENGTH:
        raise ValueError("签名必须是 %d 个十六进制字符（r 66 + z 64），当前 %d 个"
                         % (SIGNATURE_LENGTH, len(text)))
    try:
        int(text, 16)
    except ValueError as exc:
        raise ValueError("签名里有非十六进制字符") from exc
    return text[:66], text[66:]


def threshold_verify(group_public_key, message, signature):
    """独立验签；签名格式不合法、消息或公钥不对都返回 False。"""
    try:
        r, z = split_signature(signature)
    except ValueError:
        return False
    return bool(_tss.verify_signature(group_public_key, _as_bytes(message, "待验证消息"), r, z))


def file_digest(path):
    """对文件内容按 8 MiB 分块算 SHA-384，返回 48 字节原始摘要。"""
    hasher = hashlib.sha384()
    with open(path, "rb") as stream:
        chunk = stream.read(DIGEST_CHUNK)
        while chunk:
            hasher.update(chunk)
            chunk = stream.read(DIGEST_CHUNK)
    return hasher.digest()


def sign_file(path, shares):
    """对文件算 SHA-384，把 48 字节原始摘要当消息做门限签名；结果里附摘要十六进制。"""
    digest = file_digest(path)
    result = threshold_sign(digest, shares)
    result["digest"] = digest.hex()
    return result


def verify_file(group_public_key, path, signature):
    """按与签名侧相同的分块规则重算文件摘要再验签。"""
    return threshold_verify(group_public_key, file_digest(path), signature)


def signature_path(path):
    return path + SIGN_SUFFIX


def save_signature(path, signature):
    """把 130 个十六进制字符的签名原样写成 .sign，末尾不加换行。"""
    text = str(signature or "").strip()
    split_signature(text)
    with open(path, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)
    return path


# ─────────────────────── 门限加解密 ───────────────────────

def threshold_encrypt(group_public_key, plaintext):
    return _tss.threshold_encrypt(group_public_key, _as_bytes(plaintext, "明文"))


def threshold_decrypt(package, shares):
    return _tss.threshold_decrypt(package, list(shares))


def package_to_text(package, encoding="Base64"):
    """文字密文：门限密文包压成一行 Base64，按选择再套一层 emoji 映射。"""
    raw = json.dumps(package, ensure_ascii=False).encode("utf-8")
    return wrap_cipher(base64.b64encode(raw).decode("ascii"), encoding)


def package_from_text(text, encoding="Base64"):
    """把页面上粘贴的密文（Base64 或 emoji）还原成密文包，格式不对抛 ValueError。"""
    code = "".join(str(text or "").split())
    if not code:
        raise ValueError("请先粘贴要解密的密文")
    code = unwrap_cipher(code, encoding)
    try:
        raw = base64.b64decode(code.encode("ascii"), validate=True)
        package = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("密文不是本页导出的 Base64 数据包，请确认已完整复制") from exc
    if not isinstance(package, dict):
        raise ValueError("密文包的内容必须是 JSON 对象")
    return package


# ─────────────────────── 文件分包 ───────────────────────

def encrypt_data(group_public_key, data, chunk_size=None):
    """按块门限加密字节流，返回 tss-file 数据包（默认 1 MiB 一块）。"""
    return _tss.encrypt_data(group_public_key, data, chunk_size)


def decrypt_data(package, shares):
    """校验 tss-file 结构后逐块解密并拼接，返回 {"ok": True, "data": bytes}。"""
    return _tss.decrypt_data(package, list(shares))


# ─────────────────────── 会话缓存（四个页面共享） ───────────────────────

def remember_group(group):
    session["group"] = group
    return group


def session_group():
    return session.get("group")


def session_shares():
    group = session.get("group")
    return list(group["shares"]) if group else []


def session_summary():
    group = session.get("group")
    if not group:
        return "本次会话尚未生成密钥对（可在「创建密钥对」页生成，或直接导入份额文件）"
    return "本次会话已生成 %d-of-%d，共 %d 份份额（组公钥 %s）" % (
        group["t"], group["n"], len(group["shares"]), short(group["group_public_key"], 12, 8))


# ─────────────────────── 帮助文本 ───────────────────────

def intro_text():
    """帮助页正文；优先读取本仓库 system_resource 里的 INTRO_TEXT。"""
    from system_resource.MyThresholdSignature import INTRO_TEXT

    return INTRO_TEXT


# ─────────────────────── 小工具 ───────────────────────

def short(text, head=12, tail=8):
    text = "" if text is None else str(text)
    if len(text) <= head + tail + 6:
        return text
    return "%s…%s" % (text[:head], text[-tail:])


def _as_bytes(value, what):
    if isinstance(value, str):
        return value.encode("utf-8")
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    raise ThresholdError("%s必须是文字或字节串" % what)
