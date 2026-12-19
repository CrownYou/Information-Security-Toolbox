# -*- coding: utf-8 -*-
"""格密码教学：LWE 密钥生成、逐比特加解密、KEM 混合加密与二维格约减。

只依赖 numpy 与 pycryptodome，不 import Qt。这里的参数与实现都面向教学演示：
没有常数时间保证，密钥是明文保存的，不能用于真实安全场景。
"""
import base64
import binascii
import hashlib
import io
import json
import math
import os
import secrets
import string
import struct
import tempfile
import zipfile
from dataclasses import dataclass

import numpy as np
from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

from app.core import aes as _aes

Q_CHOICES = (8191, 12289, 65537)
DEFAULT_N = 128
DEFAULT_M = 256
DEFAULT_Q = 12289
DEFAULT_SIGMA = 3.2
MIN_N, MAX_N = 128, 512
MIN_SIGMA = 0.5
MAX_SIGMA = 2000.0
RECOMMENDED_SIGMA_MAX = 50.0

PUBLIC_EXT = ".lwepub"
SECRET_EXT = ".lwepk"
LEGACY_EXT = ".lwekey"
KEM_KEY_BYTES = 32
CHUNK_SIZE = 8 * 1024 * 1024
UNIT_BYTES = _aes.BLOCK_SIZE
ZEBRA_UNIT_BYTES = _aes.ZEBRA_UNIT_BYTES
FULL_FILE = _aes.FULL_FILE
ZEBRA = _aes.ZEBRA
CUSTOM_UNITS = _aes.CUSTOM_UNITS
FILE_SIZE_CHOICES = _aes.FILE_SIZE_CHOICES
ZebraParams = _aes.ZebraParams
_COPY_CHUNK = 1024 * 1024

_MAGIC = b"LWE1"
_KEM_MAGIC = b"LWEF1"
_HEADER = struct.Struct(">4sBBHHIIf")
SECRET_BEGIN = b"-----BEGIN LWE PRIVATE KEY-----"
SECRET_END = b"-----END LWE PRIVATE KEY-----"
ENCRYPTED_MARK = b"Encrypted:"
KEY_IV = b"1234567890abcdef"


@dataclass(frozen=True)
class LweParams:
    """LWE 教学参数。sigma 上限放宽到 2000，用来演示噪声过大导致解密失败。"""

    n: int
    m: int
    q: int
    sigma: float = DEFAULT_SIGMA

    def __post_init__(self):
        if not isinstance(self.n, int) or isinstance(self.n, bool) \
                or not MIN_N <= self.n <= MAX_N:
            raise ValueError("n 必须是 %d 到 %d 之间的整数（收到 %r）"
                             % (MIN_N, MAX_N, self.n))
        if not isinstance(self.m, int) or isinstance(self.m, bool) \
                or not 2 * self.n <= self.m <= 4 * self.n:
            raise ValueError("m 必须满足 2n ≤ m ≤ 4n；n=%d 时合法范围是 %d 到 %d（收到 %r）"
                             % (self.n, 2 * self.n, 4 * self.n, self.m))
        if self.q not in Q_CHOICES:
            raise ValueError("q 只支持 %s 这三个教学参数（收到 %r）"
                             % ("、".join(str(value) for value in Q_CHOICES), self.q))
        if not isinstance(self.sigma, (int, float)) or isinstance(self.sigma, bool) \
                or not math.isfinite(float(self.sigma)) \
                or not MIN_SIGMA <= float(self.sigma) <= MAX_SIGMA:
            raise ValueError("sigma 必须是 %g 到 %g 之间的数字（常用 0.5–50，收到 %r）"
                             % (MIN_SIGMA, MAX_SIGMA, self.sigma))
        object.__setattr__(self, "sigma", float(self.sigma))

    @property
    def extreme_noise(self):
        """sigma 超出常用教学范围时返回 True。"""
        return self.sigma > RECOMMENDED_SIGMA_MAX

    def summary(self):
        return "n=%d，m=%d，q=%d，sigma=%g" % (self.n, self.m, self.q, self.sigma)


def _rng(rng):
    return np.random.default_rng() if rng is None else rng


def _gauss(sigma, size, rng):
    """连续高斯抽样后四舍五入取整，不依赖 scipy。"""
    return np.rint(rng.normal(0.0, sigma, size=size)).astype(np.int64)


def keygen(params, rng=None):
    """生成 LWE 公私钥：A 均匀随机，s 均匀随机，e 离散高斯，b = A·s + e (mod q)。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    rng = _rng(rng)
    matrix = rng.integers(0, params.q, size=(params.m, params.n), dtype=np.int64)
    secret = rng.integers(0, params.q, size=params.n, dtype=np.int64)
    error = _gauss(params.sigma, params.m, rng)
    public = (matrix @ secret + error) % params.q
    return {"A": matrix, "b": public, "s": secret}


def _public_parts(params, public):
    try:
        matrix = np.asarray(public["A"], dtype=np.int64)
        vector = np.asarray(public["b"], dtype=np.int64)
    except (KeyError, TypeError) as exc:
        raise ValueError("公钥缺少 A 或 b") from exc
    if matrix.shape != (params.m, params.n) or vector.shape != (params.m,):
        raise ValueError("公钥形状与参数不匹配：A 应为 %d×%d，b 应为 %d 个"
                         % (params.m, params.n, params.m))
    return matrix, vector


def encrypt_bit(params, public, bit, rng=None):
    """加密一个比特：随机取 m/2 行求和，得到 (a, c)。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    if bit not in (0, 1):
        raise ValueError("比特只能是 0 或 1（收到 %r）" % (bit,))
    matrix, vector = _public_parts(params, public)
    rng = _rng(rng)
    chosen = rng.choice(params.m, size=params.m // 2, replace=False)
    a = matrix[chosen].sum(axis=0) % params.q
    c = (int(vector[chosen].sum()) + int(bit) * (params.q // 2)) % params.q
    return a.astype(np.int64), int(c)


def decrypt_bit(params, secret, a, c):
    """解密一个比特，返回 (bit, 余量)；余量是到最近判定中心 0 或 q/2 的距离。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    secret = np.asarray(secret, dtype=np.int64)
    a = np.asarray(a, dtype=np.int64)
    if secret.shape != (params.n,):
        raise ValueError("私钥长度应为 %d（收到 %d）" % (params.n, secret.size))
    if a.shape != (params.n,):
        raise ValueError("密文向量 a 的长度应为 %d（收到 %d）" % (params.n, a.size))
    value = (int(c) - int(np.dot(a, secret))) % params.q
    zero_distance = min(value, params.q - value)
    half_distance = abs(value - params.q // 2)
    bit = 1 if half_distance < zero_distance else 0
    return bit, int(min(zero_distance, half_distance))


def bytes_to_bits(data):
    """按字节高位在前的顺序展开成 0/1 数组。"""
    raw = bytes(data)
    if not raw:
        return np.zeros(0, dtype=np.uint8)
    return np.unpackbits(np.frombuffer(raw, dtype=np.uint8))


def bits_to_bytes(bits, length=None):
    raw = np.packbits(np.asarray(bits, dtype=np.uint8)).tobytes()
    if length is None:
        return raw
    if len(raw) < length:
        raw += b"\x00" * (length - len(raw))
    return raw[:length]


def encrypt_bytes(params, public, data, rng=None):
    """逐比特加密整段字节。返回 (密文列表, 统计)。"""
    raw = bytes(data)
    bits = bytes_to_bits(raw)
    rng = _rng(rng)
    ciphertexts = [encrypt_bit(params, public, int(bit), rng) for bit in bits]
    return ciphertexts, {"bits": int(bits.size), "bytes": len(raw)}


def decrypt_bytes(params, secret, ciphertexts, length=None, expected=None):
    """逐比特解密。expected 给定时统计成功比特数与成功率，否则只给余量统计。"""
    expected = None if expected is None else bytes(expected)
    if length is None:
        length = len(expected) if expected is not None else len(ciphertexts) // 8
    if length < 0:
        raise ValueError("length 不能是负数")
    if len(ciphertexts) != length * 8:
        raise ValueError("密文比特数与明文字节数不匹配：%d 字节需要 %d 个比特，收到 %d 个"
                         % (length, length * 8, len(ciphertexts)))
    decoded = [decrypt_bit(params, secret, a, c) for a, c in ciphertexts]
    bits = np.array([bit for bit, _margin in decoded], dtype=np.uint8)
    margins = np.array([margin for _bit, margin in decoded], dtype=np.int64)
    stats = {
        "bits": int(bits.size),
        "length": int(length),
        "margins": margins.tolist(),
        "avg_margin": float(margins.mean()) if bits.size else 0.0,
        "min_margin": int(margins.min()) if bits.size else 0,
    }
    if expected is not None:
        wanted = bytes_to_bits(expected)[:bits.size]
        success = int(np.sum(bits[:wanted.size] == wanted))
        stats["success_bits"] = success
        stats["success_rate"] = success / float(wanted.size) if wanted.size else 1.0
    else:
        stats["success_bits"] = None
        stats["success_rate"] = None
    return bits_to_bytes(bits, length), stats


def _pack_ints(values, width):
    dtype = ">u2" if width == 2 else ">u4"
    return np.asarray(values, dtype=dtype).tobytes()


def pack_ciphertext(params, ciphertexts, length):
    """把逐比特密文打包成紧凑二进制：头部 + 每比特的 a 与 c。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    length = int(length)
    if length < 0:
        raise ValueError("明文字节数不能是负数")
    if len(ciphertexts) != length * 8:
        raise ValueError("密文比特数与明文字节数不匹配")
    width = 2 if params.q < 65536 else 4
    parts = [_HEADER.pack(_MAGIC, 1, width, params.n, params.m, params.q,
                          length, params.sigma)]
    for a, c in ciphertexts:
        parts.append(_pack_ints(a, width))
        parts.append(_pack_ints([c], width))
    return b"".join(parts)


def unpack_ciphertext(blob):
    """还原 pack_ciphertext 的结果，返回 (params, 密文列表, 明文字节数)。"""
    blob = bytes(blob)
    if len(blob) < _HEADER.size:
        raise ValueError("密文太短，不是本工具生成的 LWE 密文")
    magic, version, width, n, m, q, length, sigma = _HEADER.unpack(blob[:_HEADER.size])
    if magic != _MAGIC:
        raise ValueError("密文头不对，可能不是 LWE 密文或文件已损坏")
    if version != 1:
        raise ValueError("不支持的 LWE 密文版本：%d" % version)
    if width not in (2, 4):
        raise ValueError("密文里的系数宽度无效：%d" % width)
    params = LweParams(n, m, q, round(float(sigma), 3))
    expected_size = _HEADER.size + length * 8 * (n + 1) * width
    if len(blob) != expected_size:
        raise ValueError("密文长度不符：应为 %d 字节，实际 %d 字节"
                         % (expected_size, len(blob)))
    dtype = ">u2" if width == 2 else ">u4"
    step = (n + 1) * width
    ciphertexts = []
    offset = _HEADER.size
    for _index in range(length * 8):
        values = np.frombuffer(blob, dtype=dtype, count=n + 1, offset=offset)
        values = values.astype(np.int64)
        ciphertexts.append((values[:n].copy(), int(values[n])))
        offset += step
    return params, ciphertexts, length


def ciphertext_to_base64(params, ciphertexts, length):
    return base64.b64encode(pack_ciphertext(params, ciphertexts, length)).decode("ascii")


def ciphertext_from_base64(text):
    compact = "".join((text or "").split())
    if not compact:
        raise ValueError("密文为空")
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("密文不是有效的 Base64：%s" % exc) from exc
    return unpack_ciphertext(raw)


def default_public_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "keys", "lwe_public" + PUBLIC_EXT)


def default_secret_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "keys", "lwe_secret" + SECRET_EXT)


def _save_path(path, extension):
    """补上密钥扩展名；写成另一个密钥扩展名时换成当前这一种。"""
    path = os.fspath(path)
    stem, current = os.path.splitext(path)
    if current.lower() in (PUBLIC_EXT, SECRET_EXT, LEGACY_EXT):
        return stem + extension
    if current.lower() != extension:
        return path + extension
    return path


def _npz_bytes(fields):
    buffer = io.BytesIO()
    np.savez(buffer, **fields)
    return buffer.getvalue()


def _write_bytes(path, data):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(data)
    return path


def _write_npz(path, fields):
    return _write_bytes(path, _npz_bytes(fields))


def _read_npz_bytes(raw):
    try:
        with np.load(io.BytesIO(raw)) as data:
            return {name: np.array(data[name]) for name in data.files}
    except (OSError, EOFError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc


def _read_npz(path):
    try:
        with open(path, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc
    return _read_npz_bytes(raw)


def password_digest(password):
    return hashlib.sha256((password or "").encode("utf-8")).digest()


def check_password_pair(password, confirmation):
    """保存或修改口令前确认两次输入一致。"""
    if (password or "") != (confirmation or ""):
        raise ValueError("两次输入的口令不一致")


def _pad_last(block):
    missing = AES.block_size - len(block)
    if 1 <= missing <= AES.block_size - 1:
        return block + bytes([missing]) * missing
    return block


def _unpad_last(block):
    if not block:
        return block
    count = block[-1]
    if 1 <= count <= AES.block_size - 1 and block[-count:] == bytes([count]) * count:
        return block[:-count]
    return block


def _secret_lines(raw):
    return [line.strip() for line in bytes(raw).replace(b"\r\n", b"\n").split(b"\n")
            if line.strip()]


def _encrypted_secret(raw):
    return _secret_lines(raw)[:2] == [SECRET_BEGIN, ENCRYPTED_MARK]


def _encrypt_secret(raw, password):
    digest = password_digest(password)
    prefix = "".join(secrets.choice(string.ascii_lowercase) for _ in range(6)).encode("ascii")
    plain = prefix + digest + bytes(raw)
    cipher = AES.new(digest, AES.MODE_CBC, KEY_IV)
    encrypted = b"".join(cipher.encrypt(_pad_last(plain[offset:offset + AES.block_size]))
                         for offset in range(0, len(plain), AES.block_size))
    return b"\n".join([SECRET_BEGIN + b"\n" + ENCRYPTED_MARK,
                       base64.b64encode(encrypted), SECRET_END])


def _decrypt_secret(raw, password):
    if not password:
        raise ValueError("这个 LWE 私钥带口令，请输入私钥口令")
    lines = _secret_lines(raw)
    try:
        start = lines.index(SECRET_BEGIN)
        end = len(lines) - 1 - lines[::-1].index(SECRET_END)
    except ValueError as exc:
        raise ValueError("LWE 私钥文件的起止行不完整") from exc
    if start + 1 >= end or lines[start + 1] != ENCRYPTED_MARK:
        raise ValueError("LWE 私钥文件的 Encrypted: 标记不完整")
    payload = b"".join(lines[start + 2:end])
    try:
        encrypted = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("LWE 私钥里的密文不是正确的 Base64") from exc
    if not encrypted or len(encrypted) % AES.block_size:
        raise ValueError("LWE 私钥里的密文长度不对，可能被删改")
    cipher = AES.new(password_digest(password), AES.MODE_CBC, KEY_IV)
    chunks = [cipher.decrypt(encrypted[offset:offset + AES.block_size])
              for offset in range(0, len(encrypted), AES.block_size)]
    plain = _unpad_last(b"".join(chunks))
    if plain[6:38] != password_digest(password):
        raise ValueError("LWE 私钥口令错误")
    return plain[38:]


def _read_params(data):
    meta = np.asarray(data["params"]).astype(np.int64).ravel()
    if meta.size != 3:
        raise ValueError("参数块长度应为 3")
    return LweParams(int(meta[0]), int(meta[1]), int(meta[2]), float(data["sigma"]))


def save_public(path, params, keys):
    """只把参数与 A、b 写进 .lwepub；keys 里即使有 s 也不会写进去。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    matrix, vector = _public_parts(params, keys)
    target = _save_path(path, PUBLIC_EXT)
    _write_npz(target, {
        "params": np.array([params.n, params.m, params.q], dtype=np.int64),
        "sigma": np.float64(params.sigma),
        "A": matrix.astype(np.int32),
        "b": vector.astype(np.int32),
    })
    return target


def save_secret(path, params, keys, password=""):
    """只把参数、sigma 与 s 写进 .lwepk；带口令时改用 Encrypted: 文本容器。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    try:
        secret = np.asarray(keys["s"], dtype=np.int64) if "s" in keys else None
    except (KeyError, TypeError):
        secret = None
    if secret is None or secret.shape != (params.n,):
        size = 0 if secret is None else secret.size
        raise ValueError("私钥长度应为 %d（收到 %d）" % (params.n, size))
    password = "" if password is None else str(password)
    if password and not password.strip():
        raise ValueError("口令不能为空")
    raw = _npz_bytes({
        "params": np.array([params.n, params.m, params.q], dtype=np.int64),
        "sigma": np.float64(params.sigma),
        "s": secret.astype(np.int32),
    })
    if password:
        raw = _encrypt_secret(raw, password)
    target = _save_path(path, SECRET_EXT)
    _write_bytes(target, raw)
    return target


def load_public(path):
    """读公钥，返回 (params, {"A","b","legacy"})。

    .lwepub 是正常格式；旧 .lwekey 也能读，但 s 一律丢弃，所以返回的公钥里
    永远没有私钥。legacy 为 True 表示这是旧格式，页面应提示重新导出。
    """
    extension = os.path.splitext(os.fspath(path))[1].lower()
    if extension == SECRET_EXT:
        raise ValueError("这是私钥文件（.lwepk），加密只需要公钥，请选择 .lwepub")
    if extension not in (PUBLIC_EXT, LEGACY_EXT):
        raise ValueError("公钥文件必须是 .lwepub（旧格式 .lwekey 也兼容）")
    data = _read_npz(path)
    if "A" not in data or "b" not in data:
        if "s" in data:
            raise ValueError("这是私钥文件（只有 s），加密只需要公钥")
        raise ValueError("读取密钥文件失败：公钥缺少 A 或 b")
    try:
        params = _read_params(data)
        keys = {
            "A": np.asarray(data["A"], dtype=np.int64),
            "b": np.asarray(data["b"], dtype=np.int64),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc
    _public_parts(params, keys)
    keys["legacy"] = extension == LEGACY_EXT or "s" in data
    return params, keys


def secret_is_encrypted(path):
    """只读文件头判断 .lwepk 是否带口令，不解密内容。"""
    extension = os.path.splitext(os.fspath(path))[1].lower()
    if extension == PUBLIC_EXT:
        raise ValueError("这是公钥文件（.lwepub），口令页需要私钥 .lwepk")
    if extension != SECRET_EXT:
        raise ValueError("私钥文件必须是 .lwepk")
    try:
        with open(path, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc
    return _encrypted_secret(raw)


def load_secret(path, password=""):
    """读 .lwepk，返回 (params, {"s"})。带口令的私钥要给出正确口令。"""
    extension = os.path.splitext(os.fspath(path))[1].lower()
    if extension == PUBLIC_EXT:
        raise ValueError("这是公钥文件（.lwepub），解密需要私钥，请选择 .lwepk")
    if extension == LEGACY_EXT:
        raise ValueError("旧格式 .lwekey 同时含公钥和私钥，不再作为私钥载入；"
                         "请重新生成密钥并分别导出 .lwepub 与 .lwepk")
    if extension != SECRET_EXT:
        raise ValueError("私钥文件必须是 .lwepk")
    try:
        with open(path, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc
    if _encrypted_secret(raw):
        raw = _decrypt_secret(raw, "" if password is None else str(password))
    elif _secret_lines(raw)[:1] == [SECRET_BEGIN]:
        raise ValueError("读取密钥文件失败：LWE 私钥文件的 Encrypted: 标记不完整")
    data = _read_npz_bytes(raw)
    if "s" not in data:
        raise ValueError("读取密钥文件失败：私钥缺少 s")
    try:
        params = _read_params(data)
        secret = np.asarray(data["s"], dtype=np.int64)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("读取密钥文件失败：%s" % exc) from exc
    if secret.shape != (params.n,):
        raise ValueError("读取密钥文件失败：私钥长度应为 %d（收到 %d）"
                         % (params.n, secret.size))
    return params, {"s": secret}


def _header_params(header):
    try:
        return LweParams(int(header["n"]), int(header["m"]), int(header["q"]),
                         float(header["sigma"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("加密头里的参数无效：%s" % exc) from exc


def _encapsulate_key(params, public, rng):
    session_key = get_random_bytes(KEM_KEY_BYTES)
    ciphertexts, _info = encrypt_bytes(params, public, session_key, rng)
    blob = pack_ciphertext(params, ciphertexts, KEM_KEY_BYTES)
    return session_key, blob, get_random_bytes(12)


def _decapsulate_key(secret, kem_blob):
    params, ciphertexts, length = unpack_ciphertext(kem_blob)
    if length != KEM_KEY_BYTES:
        raise ValueError("KEM 会话密钥应为 %d 字节（收到 %d 字节）"
                         % (KEM_KEY_BYTES, length))
    key, _stats = decrypt_bytes(params, secret, ciphertexts, length=length)
    return key, params


def kem_encapsulate(params, public, data, rng=None):
    """用 LWE 封装 32 字节会话密钥，再用 AES-256-GCM 加密数据。"""
    if not isinstance(params, LweParams):
        raise TypeError("params 必须是 LweParams")
    session_key, kem_blob, nonce = _encapsulate_key(params, public, _rng(rng))
    cipher = AES.new(session_key, AES.MODE_GCM, nonce=nonce)
    ciphertext, tag = cipher.encrypt_and_digest(bytes(data))
    header = {
        "scheme": "LWE-KEM+AES-256-GCM",
        "version": 1,
        "n": params.n,
        "m": params.m,
        "q": params.q,
        "sigma": float(params.sigma),
        "kem_bits": KEM_KEY_BYTES * 8,
        "chunk_size": CHUNK_SIZE,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }
    return {"header": header, "kem": kem_blob, "ciphertext": bytes(ciphertext)}


def kem_decapsulate(secret, envelope):
    """解开 KEM 会话密钥并用 AES-256-GCM 校验、解密数据。"""
    try:
        header = envelope["header"]
        kem_blob = envelope["kem"]
        payload = envelope["ciphertext"]
        nonce = base64.b64decode(header["nonce"])
        tag = base64.b64decode(header["tag"])
    except (KeyError, TypeError, binascii.Error) as exc:
        raise ValueError("加密数据结构不完整：%s" % exc) from exc
    if header.get("scheme") != "LWE-KEM+AES-256-GCM":
        raise ValueError("不支持的混合加密方案：%r" % header.get("scheme"))
    params = _header_params(header)
    session_key, kem_params = _decapsulate_key(secret, kem_blob)
    if (kem_params.n, kem_params.q) != (params.n, params.q):
        raise ValueError("KEM 参数与加密头不一致")
    try:
        cipher = AES.new(session_key, AES.MODE_GCM, nonce=nonce)
        return cipher.decrypt_and_verify(bytes(payload), tag)
    except ValueError as exc:
        raise ValueError("AES-GCM 校验失败：私钥与密文不匹配，或数据被改动") from exc


def _chunk_nonce(base, index):
    if len(base) != 12:
        raise ValueError("AES-GCM 的 nonce 应为 12 字节（收到 %d 字节）" % len(base))
    nonce = bytearray(base)
    counter = int(index).to_bytes(8, "big")
    for offset in range(8):
        nonce[4 + offset] ^= counter[offset]
    return bytes(nonce)


def encryption_plan(size, size_choice=FULL_FILE, custom_units=None, zebra=None):
    """把「加密大小」换成要加密的明文区间列表。

    1 单位 = 16 字节，黑线宽度 1 单位 = 112 字节，与 AES 文件页完全一致。
    返回值里的 segments 是 [起始字节, 长度] 的列表，按起始位置递增。
    """
    size = int(size)
    if size < 0:
        raise ValueError("文件大小不能是负数")
    choice = FULL_FILE if size_choice in (None, "") else str(size_choice)
    if choice == ZEBRA:
        if zebra is None:
            raise ValueError("斑马线加密法需要起始位置、黑线宽度、根数和末尾位置")
        layout = _aes.zebra_layout(size, zebra.begin, zebra.end, zebra.width, zebra.number)
        segments = _aes.zebra_spans(size, layout)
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
            "layout": [int(value) for value in layout],
        }
    units = _aes.units_for(choice, custom_units)
    length = size if units == 0 else min(size, units * UNIT_BYTES)
    return {
        "mode": "full" if units == 0 else "prefix",
        "size_choice": choice,
        "units": int(units),
        "segments": [[0, length]] if length > 0 else [],
    }


def _v2_segments(header, total):
    raw = header.get("segments")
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
        if offset < position or length <= 0 or offset + length > total:
            raise ValueError("加密头里的加密范围越界或重叠")
        segments.append((offset, length))
        position = offset + length
    return segments


def _v2_aad(header):
    payload = {key: value for key, value in header.items() if key != "nonce"}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _copy_plain(source, target, length):
    remaining = int(length)
    while remaining > 0:
        block = source.read(min(_COPY_CHUNK, remaining))
        if not block:
            raise ValueError("加密文件在明文段处截断")
        target.write(block)
        remaining -= len(block)


def kem_encrypt_file(params, public, in_path, out_path, chunk_size=None,
                     size_choice=FULL_FILE, custom_units=None, zebra=None):
    """按 8 MiB 分块做 KEM + AES-GCM 文件加密，返回写出的信息。

    完整文件沿用 LWEF1 version 1 格式；只加密开头一段或斑马线用 version 2，
    新增的 segments 与参数写进 JSON 头，未加密的部分原样保留。
    """
    chunk_size = CHUNK_SIZE if chunk_size is None else int(chunk_size)
    if chunk_size <= 0:
        raise ValueError("分块大小必须大于 0")
    session_key, kem_blob, nonce = _encapsulate_key(params, public, None)
    total = os.path.getsize(in_path)
    plan = encryption_plan(total, size_choice, custom_units, zebra)
    full = plan["mode"] == "full"
    header = {
        "scheme": "LWE-KEM+AES-256-GCM",
        "version": 1 if full else 2,
        "n": params.n,
        "m": params.m,
        "q": params.q,
        "sigma": float(params.sigma),
        "chunk_size": chunk_size,
        "bytes": total,
        "nonce": base64.b64encode(nonce).decode("ascii"),
    }
    if not full:
        header.update({
            "mode": plan["mode"],
            "size_choice": plan["size_choice"],
            "segments": plan["segments"],
        })
        if plan["mode"] == "prefix":
            header["units"] = plan["units"]
        else:
            header["zebra"] = plan["zebra"]
            header["layout"] = plan["layout"]
    header_raw = json.dumps(header, ensure_ascii=False).encode("utf-8")
    folder = os.path.dirname(os.path.abspath(out_path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    chunks = 0
    with open(in_path, "rb") as source, open(out_path, "wb") as target:
        target.write(_KEM_MAGIC)
        target.write(struct.pack(">I", len(header_raw)))
        target.write(header_raw)
        target.write(struct.pack(">I", len(kem_blob)))
        target.write(kem_blob)
        if full:
            while True:
                block = source.read(chunk_size)
                if not block:
                    break
                cipher = AES.new(session_key, AES.MODE_GCM,
                                 nonce=_chunk_nonce(nonce, chunks))
                body, tag = cipher.encrypt_and_digest(block)
                target.write(struct.pack(">I", len(body)))
                target.write(body)
                target.write(tag)
                chunks += 1
        else:
            aad = _v2_aad(header)
            position = 0
            for offset, length in plan["segments"]:
                _copy_plain(source, target, offset - position)
                remaining = length
                while remaining > 0:
                    block = source.read(min(chunk_size, remaining))
                    if not block:
                        raise ValueError("加密文件在加密范围处截断")
                    cipher = AES.new(session_key, AES.MODE_GCM,
                                     nonce=_chunk_nonce(nonce, chunks))
                    cipher.update(aad)
                    body, tag = cipher.encrypt_and_digest(block)
                    target.write(struct.pack(">I", len(body)))
                    target.write(body)
                    target.write(tag)
                    chunks += 1
                    remaining -= len(block)
                position = offset + length
            _copy_plain(source, target, total - position)
    return {"path": out_path, "header": header, "chunks": chunks, "bytes": total}


def _decrypt_v1_body(source, temp_path, session_key, nonce, header):
    written = 0
    index = 0
    with open(temp_path, "wb") as target:
        while True:
            size_raw = source.read(4)
            if not size_raw:
                break
            if len(size_raw) != 4:
                raise ValueError("加密文件在分块长度处截断")
            size = struct.unpack(">I", size_raw)[0]
            body = source.read(size)
            tag = source.read(16)
            if len(body) != size or len(tag) != 16:
                raise ValueError("加密文件在分块数据处截断")
            cipher = AES.new(session_key, AES.MODE_GCM,
                             nonce=_chunk_nonce(nonce, index))
            try:
                block = cipher.decrypt_and_verify(body, tag)
            except ValueError as exc:
                raise ValueError("AES-GCM 校验失败：私钥不匹配或文件被改动") from exc
            target.write(block)
            written += len(block)
            index += 1
    return written


def _decrypt_v2_body(source, temp_path, session_key, nonce, header):
    total = header.get("bytes")
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        raise ValueError("加密头里的原始字节数无效")
    mode = header.get("mode")
    if mode not in ("prefix", "zebra"):
        raise ValueError("加密头里的加密方式无效：%r" % mode)
    segments = _v2_segments(header, total)
    if total > 0 and not segments:
        raise ValueError("加密头没有记录任何加密范围")
    aad = _v2_aad(header)
    written = 0
    index = 0
    with open(temp_path, "wb") as target:
        position = 0
        for offset, length in segments:
            _copy_plain(source, target, offset - position)
            written += offset - position
            remaining = length
            while remaining > 0:
                size_raw = source.read(4)
                if not size_raw:
                    raise ValueError("加密文件在分块长度处截断")
                if len(size_raw) != 4:
                    raise ValueError("加密文件在分块长度处截断")
                size = struct.unpack(">I", size_raw)[0]
                body = source.read(size)
                tag = source.read(16)
                if len(body) != size or len(tag) != 16:
                    raise ValueError("加密文件在分块数据处截断")
                cipher = AES.new(session_key, AES.MODE_GCM,
                                 nonce=_chunk_nonce(nonce, index))
                cipher.update(aad)
                try:
                    block = cipher.decrypt_and_verify(body, tag)
                except ValueError as exc:
                    raise ValueError("AES-GCM 校验失败：私钥不匹配或文件被改动") from exc
                if len(block) > remaining:
                    raise ValueError("加密分块超出加密范围，可能被改动")
                target.write(block)
                written += len(block)
                remaining -= len(block)
                index += 1
            position = offset + length
        _copy_plain(source, target, total - position)
        written += total - position
        if source.read(1):
            raise ValueError("加密文件末尾有多余数据，可能被改动")
    return written


def kem_decrypt_file(secret, in_path, out_path):
    """解密 kem_encrypt_file 写出的文件，返回写出的字节数。

    version 1 的整文件密文照旧支持；version 2 按头部的 segments 逐段还原，
    未加密的段落从密文里原样复制。全部校验通过后才用临时文件替换输出，
    出错时不会留下半份明文。
    """
    folder = os.path.dirname(os.path.abspath(out_path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        delete=False, dir=folder or None,
        prefix=os.path.basename(out_path) + ".", suffix=".tmp")
    temp_path = handle.name
    handle.close()
    try:
        with open(in_path, "rb") as source:
            if source.read(len(_KEM_MAGIC)) != _KEM_MAGIC:
                raise ValueError("不是本工具生成的 LWE 加密文件")
            try:
                header_len = struct.unpack(">I", source.read(4))[0]
                header = json.loads(source.read(header_len).decode("utf-8"))
                kem_len = struct.unpack(">I", source.read(4))[0]
                kem_blob = source.read(kem_len)
            except (struct.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("加密文件头已损坏：%s" % exc) from exc
            if len(kem_blob) != kem_len:
                raise ValueError("加密文件在 KEM 数据处截断")
            if not isinstance(header, dict):
                raise ValueError("加密文件头不是 JSON 对象")
            if header.get("scheme") != "LWE-KEM+AES-256-GCM":
                raise ValueError("不支持的混合加密方案：%r" % header.get("scheme"))
            params = _header_params(header)
            session_key, kem_params = _decapsulate_key(secret, kem_blob)
            if (kem_params.n, kem_params.q) != (params.n, params.q):
                raise ValueError("KEM 参数与加密头不一致")
            try:
                nonce = base64.b64decode(header["nonce"])
            except (KeyError, binascii.Error) as exc:
                raise ValueError("加密文件缺少有效的 nonce") from exc
            try:
                version = int(header.get("version", 1))
            except (TypeError, ValueError) as exc:
                raise ValueError("加密文件的版本号无效") from exc
            if version == 1:
                written = _decrypt_v1_body(source, temp_path, session_key,
                                           nonce, header)
            elif version == 2:
                written = _decrypt_v2_body(source, temp_path, session_key,
                                           nonce, header)
            else:
                raise ValueError("不支持的加密文件版本：%d" % version)
        expected = int(header.get("bytes", written))
        if written != expected:
            raise ValueError("解密后字节数不符：应为 %d，实际 %d" % (expected, written))
        os.replace(temp_path, out_path)
    except BaseException:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise
    return written


def _as_basis(basis):
    array = np.asarray(basis, dtype=np.int64)
    if array.shape != (2, 2):
        raise ValueError("basis 必须是 2×2 的整数基，两行各是一个基向量")
    determinant = int(array[0, 0] * array[1, 1] - array[0, 1] * array[1, 0])
    if determinant == 0:
        raise ValueError("基的行列式为 0，两个向量共线，不能张成二维格")
    return array


def gauss_reduce(basis):
    """二维整数格的高斯约减（拉格朗日算法），返回约减后的基。"""
    first, second = _as_basis(basis).copy()
    for _step in range(1000):
        if int(second @ second) < int(first @ first):
            first, second = second, first
        denominator = int(first @ first)
        multiplier = int(round(int(first @ second) / denominator))
        if multiplier == 0:
            break
        second = second - multiplier * first
    else:
        raise ValueError("高斯约减在 1000 步内没有收敛，基可能有问题")
    return np.array([first, second], dtype=np.int64)


def babai_closest(basis, target):
    """用把实数系数四舍五入的 Babai 方法，求二维格中离 target 最近的点。"""
    base = _as_basis(basis)
    point = np.asarray(target, dtype=float)
    if point.shape != (2,):
        raise ValueError("target 必须是二维向量")
    determinant = int(base[0, 0] * base[1, 1] - base[0, 1] * base[1, 0])
    inverse = np.array([[base[1, 1], -base[0, 1]],
                        [-base[1, 0], base[0, 0]]], dtype=float) / determinant
    coefficients = np.rint(point @ inverse).astype(np.int64)
    return coefficients @ base
