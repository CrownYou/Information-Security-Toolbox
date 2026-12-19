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
import struct
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
FALLBACK_ROOT = os.path.dirname(PROJECT_ROOT)
for _root in (FALLBACK_ROOT, PROJECT_ROOT):
    if _root in sys.path:
        sys.path.remove(_root)
    sys.path.insert(0, _root)

from system_resource import ThresholdCrypto as _tss  # noqa: E402

from app.core import aes as _aes  # noqa: E402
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
FILE_VERSION = _tss.FILE_VERSION
PARTIAL_VERSION = 2
FILE_MAGIC = b"TSSDEC2"
CHUNK_KEYS = ("u", "nonce", "ciphertext", "tag")
UNIT_BYTES = _aes.BLOCK_SIZE
ZEBRA_UNIT_BYTES = _aes.ZEBRA_UNIT_BYTES
FULL_FILE = _aes.FULL_FILE
ZEBRA = _aes.ZEBRA
CUSTOM_UNITS = _aes.CUSTOM_UNITS
FILE_SIZE_CHOICES = _aes.FILE_SIZE_CHOICES
ZebraParams = _aes.ZebraParams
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


def read_signature(path):
    """读 .sign 里的 130 位十六进制签名，允许首尾空白与换行，非法内容抛 ValueError。"""
    try:
        with open(path, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise ValueError("无法读取签名文件：%s" % exc) from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("签名文件不是 UTF-8 文本，可能选错了文件") from exc
    text = "".join(text.split()).lower()
    split_signature(text)
    return text


# ─────────────────────── 门限加解密 ───────────────────────

def threshold_encrypt(group_public_key, plaintext, aad=None):
    return _tss.threshold_encrypt(group_public_key, _as_bytes(plaintext, "明文"), aad=aad)


def threshold_decrypt(package, shares, aad=None):
    return _tss.threshold_decrypt(package, list(shares), aad=aad)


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

def _zebra_plan(size, zebra):
    """按原版 OriginFile.tag 的布局算出文件内真实存在的加密区间。

    回退成一根黑线时 black_width 按原版向上取整到 112 的倍数，可能越过文件尾；
    原版写循环读到 EOF 就停，所以区间只取文件里有的字节，layout 仍保留原版五个数。
    """
    layout = _aes.zebra_layout(size, zebra.begin, zebra.end, zebra.width, zebra.number)
    return _aes.zebra_spans(size, layout), [int(value) for value in layout]


def _v2_plan(size, size_choice, custom_units, zebra):
    """把界面上的加密大小换成 version 2 头部的 mode 与加密区间。"""
    size = int(size)
    if size < 0:
        raise ValueError("文件大小不能是负数")
    choice = FULL_FILE if size_choice in (None, "") else str(size_choice)
    if choice == ZEBRA:
        if zebra is None:
            raise ValueError("斑马线加密法需要起始位置、黑线宽度、根数和末尾位置")
        segments, layout = _zebra_plan(size, zebra)
        return {
            "mode": "zebra",
            "size_choice": choice,
            "segments": segments,
            "zebra": {
                "begin": str(zebra.begin),
                "width": int(zebra.width),
                "number": int(zebra.number),
                "end": str(zebra.end),
            },
            "layout": layout,
        }
    units = _aes.units_for(choice, custom_units)
    length = size if units == 0 else min(size, units * UNIT_BYTES)
    return {
        "mode": "full" if units == 0 else "prefix",
        "size_choice": choice,
        "units": int(units),
        "segments": [[0, length]] if length > 0 else [],
    }


def _gaps(total, segments):
    gaps = []
    position = 0
    for offset, length in segments:
        if offset > position:
            gaps.append((position, offset - position))
        position = offset + length
    if position < total:
        gaps.append((position, total - position))
    return gaps


def _chunk_lengths(segments, chunk_size):
    lengths = []
    for _offset, length in segments:
        remaining = length
        while remaining > 0:
            step = min(chunk_size, remaining)
            lengths.append(step)
            remaining -= step
    return lengths


def _v2_segments(raw, total):
    if not isinstance(raw, list):
        raise ValueError("加密头缺少加密范围 segments")
    segments = []
    position = 0
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("加密头里的加密范围格式无效")
        offset, length = item
        if (not isinstance(offset, int) or isinstance(offset, bool)
                or not isinstance(length, int) or isinstance(length, bool)):
            raise ValueError("加密头里的加密范围必须是整数")
        if length <= 0 or offset < position or offset + length > total:
            raise ValueError("加密头里的加密范围越界或重叠")
        segments.append((offset, length))
        position = offset + length
    return segments


def _v2_header_fields(package):
    if package.get("type") != _tss.FILE_TYPE:
        raise ValueError("数据包类型必须是 %s，当前为 %r"
                         % (_tss.FILE_TYPE, package.get("type")))
    if package.get("curve") != _tss.CURVE_NAME:
        raise ValueError("数据包曲线必须是 %s，当前为 %r"
                         % (_tss.CURVE_NAME, package.get("curve")))
    size = package.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError("数据包的原始大小 size 必须是非负整数")
    chunk_size = package.get("chunk_size")
    if (not isinstance(chunk_size, int) or isinstance(chunk_size, bool)
            or chunk_size <= 0):
        raise ValueError("数据包的分块大小 chunk_size 必须是正整数")
    segments = _v2_segments(package.get("segments"), size)
    if size > 0 and not segments:
        raise ValueError("加密头没有记录任何加密范围")
    return size, chunk_size, segments


def _v2_aad(package):
    payload = {key: value for key, value in package.items()
               if key not in ("chunks", "plain", "name")}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _hex_bytes(value, what):
    try:
        if not isinstance(value, str):
            raise TypeError
        return bytes.fromhex("".join(value.split()))
    except (TypeError, ValueError) as exc:
        raise ValueError("%s不是十六进制" % what) from exc


def _v2_check(package):
    size, chunk_size, segments = _v2_header_fields(package)
    try:
        _tss.compress_point(_tss.decompress_point(package.get("group_public_key")))
    except Exception as exc:
        raise ValueError("数据包的组公钥不合法：%s" % exc) from exc
    chunks = package.get("chunks")
    if not isinstance(chunks, list):
        raise ValueError("数据包的 chunks 必须是列表")
    expected = _chunk_lengths(segments, chunk_size)
    if len(chunks) != len(expected):
        raise ValueError("数据块数量不符：加密范围应有 %d 块，实际 %d 块"
                         % (len(expected), len(chunks)))
    for index, (chunk, want) in enumerate(zip(chunks, expected)):
        if not isinstance(chunk, dict):
            raise ValueError("第 %d 块不是字典（JSON 对象）" % (index + 1))
        for key in CHUNK_KEYS:
            if key not in chunk:
                raise ValueError("第 %d 块缺少字段：%s" % (index + 1, key))
        ciphertext = _hex_bytes(chunk["ciphertext"], "第 %d 块密文" % (index + 1))
        if len(ciphertext) != want:
            raise ValueError("第 %d 块大小不符：应为 %d 字节，实际 %d 字节"
                             % (index + 1, want, len(ciphertext)))
        nonce = _hex_bytes(chunk["nonce"], "第 %d 块 nonce" % (index + 1))
        if len(nonce) != 12:
            raise ValueError("第 %d 块的 nonce 必须是 12 字节（24 个十六进制字符）"
                             % (index + 1))
        tag = _hex_bytes(chunk["tag"], "第 %d 块认证标签" % (index + 1))
        if len(tag) != 16:
            raise ValueError("第 %d 块的认证标签必须是 16 字节（32 个十六进制字符）"
                             % (index + 1))
        _hex_bytes(chunk["u"], "第 %d 块 u" % (index + 1))

    gaps = _gaps(size, segments)
    raw_plain = package.get("plain")
    if raw_plain is None:
        raw_plain = []
    if not isinstance(raw_plain, list):
        raise ValueError("数据包的 plain 必须是列表")
    if len(raw_plain) != len(gaps):
        raise ValueError("未加密区间数量不符：应有 %d 段，实际 %d 段"
                         % (len(gaps), len(raw_plain)))
    plain = []
    for (offset, length), entry in zip(gaps, raw_plain):
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError("未加密区间的格式无效")
        entry_offset, encoded = entry
        if entry_offset != offset:
            raise ValueError("未加密区间的起始位置不符")
        if not isinstance(encoded, str):
            raise ValueError("未加密区间的数据必须是 Base64 文本")
        try:
            data = base64.b64decode(encoded.encode("ascii"), validate=True)
        except (ValueError, UnicodeEncodeError) as exc:
            raise ValueError("未加密区间的数据不是正确的 Base64") from exc
        if len(data) != length:
            raise ValueError("未加密区间的长度不符：应为 %d 字节，实际 %d 字节"
                             % (length, len(data)))
        plain.append((offset, data))
    return size, chunk_size, segments, chunks, plain


def encrypt_data(group_public_key, data, chunk_size=None, size_choice=None,
                 custom_units=None, zebra=None):
    """按块门限加密字节流，返回 tss-file 数据包（默认 1 MiB 一块）。

    完整文件沿用 version 1 的 JSON 数据包；只加密开头一段或斑马线用
    version 2，头部新增 mode、size_choice、segments 与斑马线参数。
    """
    choice = FULL_FILE if size_choice in (None, "") else str(size_choice)
    if choice == FULL_FILE:
        return _tss.encrypt_data(group_public_key, data, chunk_size)
    if not isinstance(data, (bytes, bytearray)):
        return {"ok": False, "error": "待加密数据必须是字节串"}
    if chunk_size is None:
        chunk_size = _tss.DEFAULT_CHUNK_SIZE
    try:
        chunk_size = int(chunk_size)
    except (TypeError, ValueError):
        return {"ok": False, "error": "分块大小 chunk_size 必须是正整数"}
    if chunk_size <= 0:
        return {"ok": False, "error": "分块大小必须大于 0"}
    data = bytes(data)
    try:
        plan = _v2_plan(len(data), choice, custom_units, zebra)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    if plan["mode"] == "full":
        return _tss.encrypt_data(group_public_key, data, chunk_size)
    try:
        pub = _tss.compress_point(_tss.decompress_point(group_public_key))
    except _tss.ThresholdError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": "组公钥解析失败：%s" % exc}

    package = {
        "ok": True,
        "version": PARTIAL_VERSION,
        "type": _tss.FILE_TYPE,
        "curve": _tss.CURVE_NAME,
        "group_public_key": pub,
        "size": len(data),
        "chunk_size": chunk_size,
        "mode": plan["mode"],
        "size_choice": plan["size_choice"],
        "segments": plan["segments"],
    }
    if plan["mode"] == "prefix":
        package["units"] = plan["units"]
    else:
        package["zebra"] = plan["zebra"]
        package["layout"] = plan["layout"]
    aad = _v2_aad(package)
    chunks = []
    for offset, length in plan["segments"]:
        remaining = length
        cursor = offset
        while remaining > 0:
            step = min(chunk_size, remaining)
            encrypted = _tss.threshold_encrypt(pub, data[cursor:cursor + step], aad=aad)
            if not encrypted.get("ok"):
                return {"ok": False, "error": "第 %d 块加密失败：%s"
                        % (len(chunks) + 1, encrypted.get("error", "未知原因"))}
            chunks.append({key: encrypted[key] for key in CHUNK_KEYS})
            cursor += step
            remaining -= step
    plain = []
    for gap_start, gap_length in _gaps(len(data), plan["segments"]):
        plain.append([gap_start, base64.b64encode(
            data[gap_start:gap_start + gap_length]).decode("ascii")])
    package["chunks"] = chunks
    package["plain"] = plain
    return package


def decrypt_data(package, shares):
    """校验 tss-file 结构后逐块解密并拼接，返回 {"ok": True, "data": bytes}。

    version 1（整文件）直接交给原实现；version 2 按头部 segments 还原，
    未加密区间从包里的 plain 取回原文。
    """
    if not isinstance(package, dict):
        return {"ok": False, "error": "密文包必须是字典（JSON 对象）"}
    try:
        version = int(package.get("version", FILE_VERSION))
    except (TypeError, ValueError):
        version = None
    if version != PARTIAL_VERSION:
        return _tss.decrypt_data(package, list(shares))
    try:
        size, chunk_size, segments, chunks, plain = _v2_check(package)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": "数据包格式错误：%s" % exc}
    if size == 0:
        return {"ok": True, "data": b""}
    if not isinstance(shares, (list, tuple)) or not shares:
        return {"ok": False, "error": "至少需要 %d 个份额，当前只有 0 个"
                % _tss.MIN_PARTIES}
    aad = _v2_aad(package)
    expected = _chunk_lengths(segments, chunk_size)
    decrypted = []
    for index, (chunk, want) in enumerate(zip(chunks, expected)):
        try:
            result = _tss.threshold_decrypt(chunk, list(shares), aad=aad)
        except Exception as exc:
            return {"ok": False, "error": "第 %d 块解密失败：%s" % (index + 1, exc)}
        if not result.get("ok"):
            return {"ok": False, "error": "第 %d 块解密失败：%s"
                    % (index + 1, result.get("error", "未知原因"))}
        piece = result["plaintext"]
        if len(piece) != want:
            return {"ok": False, "error": "第 %d 块解密长度不符：应为 %d 字节，实际 %d 字节"
                    % (index + 1, want, len(piece))}
        decrypted.append(piece)

    plain_map = dict(plain)
    pieces = []
    chunk_index = 0
    position = 0
    for offset, length in segments:
        if offset > position:
            pieces.append(plain_map[position])
        remaining = length
        while remaining > 0:
            step = min(chunk_size, remaining)
            pieces.append(decrypted[chunk_index])
            chunk_index += 1
            remaining -= step
        position = offset + length
    if position < size:
        pieces.append(plain_map[position])
    data = b"".join(pieces)
    if len(data) != size:
        return {"ok": False, "error": "解密结果长度与记录的大小不一致（应有 %d 字节，实际 %d 字节）"
                % (size, len(data))}
    return {"ok": True, "data": data}


def package_to_bytes(package):
    """.tdec 写入：version 1 仍是 JSON；version 2 是 TSSDEC2 二进制容器，明文区间原样保存。"""
    if not isinstance(package, dict):
        raise ValueError("密文包必须是字典（JSON 对象）")
    try:
        version = int(package.get("version", FILE_VERSION))
    except (TypeError, ValueError) as exc:
        raise ValueError("数据包的版本号无效") from exc
    if version != PARTIAL_VERSION:
        return json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
    size, chunk_size, segments, chunks, plain = _v2_check(package)
    header = {key: value for key, value in package.items()
              if key not in ("chunks", "plain")}
    header_raw = json.dumps(header, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")
    output = bytearray(FILE_MAGIC)
    output += struct.pack(">I", len(header_raw))
    output += header_raw
    chunk_index = 0
    plain_index = 0
    position = 0
    for offset, length in segments:
        if offset > position:
            output += plain[plain_index][1]
            plain_index += 1
        remaining = length
        while remaining > 0:
            chunk_raw = json.dumps(chunks[chunk_index], ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode("utf-8")
            output += struct.pack(">I", len(chunk_raw))
            output += chunk_raw
            chunk_index += 1
            remaining -= min(chunk_size, remaining)
        position = offset + length
    if position < size:
        output += plain[plain_index][1]
    return bytes(output)


def _v2_from_bytes(raw):
    body = raw[len(FILE_MAGIC):]
    if len(body) < 4:
        raise ValueError("TSS 部分加密文件头已损坏")
    header_len = struct.unpack(">I", body[:4])[0]
    if len(body) < 4 + header_len:
        raise ValueError("TSS 部分加密文件头已损坏")
    try:
        header = json.loads(body[4:4 + header_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("TSS 部分加密文件头已损坏：%s" % exc) from exc
    if not isinstance(header, dict):
        raise ValueError("TSS 部分加密文件头不是 JSON 对象")
    if header.get("version") != PARTIAL_VERSION:
        raise ValueError("TSS 部分加密文件版本号无效：%r" % header.get("version"))
    size, chunk_size, segments = _v2_header_fields(header)
    data = body[4 + header_len:]
    cursor = 0
    chunks = []
    plain = []
    position = 0
    for offset, length in segments:
        if offset > position:
            gap_length = offset - position
            if len(data) - cursor < gap_length:
                raise ValueError("加密文件在未加密区间处截断")
            gap = data[cursor:cursor + gap_length]
            cursor += gap_length
            plain.append([position, base64.b64encode(gap).decode("ascii")])
        remaining = length
        while remaining > 0:
            if len(data) - cursor < 4:
                raise ValueError("加密文件在分块长度处截断")
            chunk_len = struct.unpack(">I", data[cursor:cursor + 4])[0]
            cursor += 4
            if len(data) - cursor < chunk_len:
                raise ValueError("加密文件在分块数据处截断")
            chunk_raw = data[cursor:cursor + chunk_len]
            cursor += chunk_len
            try:
                chunk = json.loads(chunk_raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("第 %d 块的密文头已损坏：%s" % (len(chunks) + 1, exc)) from exc
            if not isinstance(chunk, dict):
                raise ValueError("第 %d 块不是字典（JSON 对象）" % (len(chunks) + 1))
            chunks.append(chunk)
            remaining -= min(chunk_size, remaining)
        position = offset + length
    if position < size:
        gap_length = size - position
        if len(data) - cursor < gap_length:
            raise ValueError("加密文件在末尾未加密区间处截断")
        gap = data[cursor:cursor + gap_length]
        cursor += gap_length
        plain.append([position, base64.b64encode(gap).decode("ascii")])
    if cursor != len(data):
        raise ValueError("加密文件末尾有多余数据，可能被改动")
    package = dict(header)
    package["chunks"] = chunks
    package["plain"] = plain
    return package


def package_from_bytes(raw):
    """.tdec 读取：认出 TSSDEC2 二进制部分加密格式，也照常读旧 JSON 整文件密文。"""
    raw = bytes(raw)
    if raw.startswith(FILE_MAGIC):
        return _v2_from_bytes(raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("密文文件不是 UTF-8 文本，也不是本页导出的部分加密格式") from exc
    try:
        package = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("密文不是合法的 JSON 数据包：%s" % exc) from exc
    if not isinstance(package, dict):
        raise ValueError("密文包的内容必须是 JSON 对象")
    return package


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
