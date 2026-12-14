# -*- coding: utf-8 -*-
"""CKKS 同态加密的纯逻辑：密钥生成、读写、口令、加解密与同态运算。不 import Qt。

文件格式与原 Tkinter 版一致，两边可以互相读取：
  对称密钥   -----BEGIN CKKS KEY-----
             <base85 Context.serialize(公钥+私钥+Galois+重线性化)>
             -----END CKKS KEY-----
  公钥       -----BEGIN CKKS PUBLIC KEY-----，正文只存公钥
  私钥       -----BEGIN CKKS PRIVATE KEY-----，正文只存私钥
  带口令私钥 -----BEGIN CKKS PRIVATE KEY-----
             Encrypted:
             <base85(AES-256-CBC)>
             -----END CKKS PRIVATE KEY-----
             明文 = 6 个随机小写字母 + 口令的 SHA-256 + 私钥正文，
             口令摘要当 AES-256 密钥、固定 IV "1234567890abcdef"，末块 PKCS#7 填充。
  密文       base85(ckks_vector.serialize())，原版直接把它写进 .txt 文件。

CKKS 是近似加密，解密结果带约 1e-6 的误差，显示前要四舍五入。
加密时把上下文 global_scale 固定成 2^40：原版默认 2^30 只够做加法，TenSEAL 0.3.x
的密文乘法要 2^40 才能解回正确数量级（本机实测，见 tests/test_logic.py）。
密钥文件里仍然记录生成时选的缩放因子，原版照样读得懂。这样生成的密文原版能解密，
两个这样的密文也能在原版里相加；但把原版 2^30 加密的密文和它放进同一次加法时，
TenSEAL 会直接报 scale mismatch，不会给出错误结果。
"""
import ast
import base64
import binascii
import hashlib
import math
import os
import secrets
import string
from collections import namedtuple

KEYS_DIR = "keys"
VECTORS_DIR = "CKKS_Vectors"

DEFAULT_SCALE_BITS = 30
SCALE_CHOICES = (20, 25, 30, 35, 40)
MIN_SCALE_BITS = 20
MAX_SCALE_BITS = 40
# 加密时使用的缩放因子。原版固定 2^30，只做加法没问题；乘法要 2^40 才解得出正确值。
ENCRYPT_SCALE_BITS = 40

POLY_MODULUS_DEGREE = 8192
COEFF_MOD_BIT_SIZES = (60, 40, 40, 60)

SYMMETRIC_BEGIN = b"-----BEGIN CKKS KEY-----"
SYMMETRIC_END = b"-----END CKKS KEY-----"
PUBLIC_BEGIN = b"-----BEGIN CKKS PUBLIC KEY-----"
PUBLIC_END = b"-----END CKKS PUBLIC KEY-----"
PRIVATE_BEGIN = b"-----BEGIN CKKS PRIVATE KEY-----"
PRIVATE_END = b"-----END CKKS PRIVATE KEY-----"

ENCRYPTED_MARK = b"Encrypted:"
KEY_IV = b"1234567890abcdef"
KEY_BLOCK = 16

INSTALL_HINT = "当前环境没有安装 TenSEAL，CKKS 同态加密要用它。请先运行：pip install tenseal"

KeyFiles = namedtuple("KeyFiles", "scale_bits symmetric public private")

_tenseal = None
_import_error = None


class TenSEALUnavailable(RuntimeError):
    """本机没有 TenSEAL 时抛出，消息里带安装方法。"""


def _load_tenseal():
    global _tenseal, _import_error
    if _tenseal is not None:
        return _tenseal
    if _import_error is not None:
        return None
    try:
        import tenseal as module
    except Exception as exc:          # noqa: BLE001 - 缺 DLL 等安装问题也要变成可读提示
        _import_error = exc
        return None
    _tenseal = module
    return _tenseal


def is_available():
    """TenSEAL 能不能用；不会抛异常。"""
    return _load_tenseal() is not None


def import_error():
    """TenSEAL 缺失时的原始异常，用来在界面上说明原因。"""
    return _import_error


def require_tenseal():
    module = _load_tenseal()
    if module is None:
        reason = str(_import_error) if _import_error else "找不到 tenseal 模块"
        raise TenSEALUnavailable("%s\n（原始错误：%s）" % (INSTALL_HINT, reason))
    return module


def check_scale_bits(bits):
    try:
        value = int(bits)
    except (TypeError, ValueError) as exc:
        raise ValueError("全局缩放因子应为整数") from exc
    if not MIN_SCALE_BITS <= value <= MAX_SCALE_BITS:
        raise ValueError("全局缩放因子应在 2^%d 到 2^%d 之间" % (MIN_SCALE_BITS, MAX_SCALE_BITS))
    return value


def default_symmetric_path(scale_bits):
    return os.path.join(os.getcwd(), KEYS_DIR, "CKKS_key_%d.he" % check_scale_bits(scale_bits))


def default_public_path(scale_bits):
    return os.path.join(os.getcwd(), KEYS_DIR,
                        "CKKS_public_key_%d.hepk" % check_scale_bits(scale_bits))


def default_private_path(scale_bits):
    return os.path.join(os.getcwd(), KEYS_DIR,
                        "CKKS_private_key_%d.hesk" % check_scale_bits(scale_bits))


def default_vector_path(name):
    return os.path.join(os.getcwd(), VECTORS_DIR, name)


def save_key(path, data):
    """按原版格式写密钥或密文，父目录不存在就建出来。"""
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(data)
    return path


def read_key(path):
    with open(path, "rb") as stream:
        return stream.read()


def _as_bytes(data):
    if isinstance(data, str):
        return data.encode("ascii")
    return bytes(data)


def _compact(data):
    return b"".join(_as_bytes(data).split())


def _wrap(begin, end, body):
    return b"\n".join([begin, body, end])


def _body(data, begin, end, label):
    lines = [line.strip() for line in _as_bytes(data).replace(b"\r\n", b"\n").split(b"\n")
             if line.strip()]
    if not lines or lines[0] != begin:
        raise ValueError("这不是 %s（缺少 %s）" % (label, begin.decode("ascii")))
    if lines[-1] != end:
        raise ValueError("%s的结尾标记不完整，文件可能被改动" % label)
    body = b"".join(lines[1:-1])
    if not body:
        raise ValueError("%s里没有正文" % label)
    return body


def _b85decode(body, what):
    try:
        return base64.b85decode(body)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("%s的 Base85 正文无法解码，文件可能被改动" % what) from exc


def _b85encode(raw):
    return base64.b85encode(raw)


def is_encrypted_key(data):
    """按原版的行结构判断私钥有没有口令，避免 Base85 正文里碰巧出现 Encrypted:。"""
    lines = [line.strip() for line in _as_bytes(data).replace(b"\r\n", b"\n").split(b"\n")
             if line.strip()]
    return len(lines) >= 2 and lines[0] == PRIVATE_BEGIN and lines[1] == ENCRYPTED_MARK


def encrypt_private_key(data, password):
    """给 .hesk 私钥加口令，输出原版的 Encrypted: 格式。不依赖 TenSEAL。"""
    data = _as_bytes(data)
    if is_encrypted_key(data):
        raise ValueError("这个私钥已经加过口令，不能重复加密")
    body = _body(data, PRIVATE_BEGIN, PRIVATE_END, "CKKS 私钥")
    password = password or ""
    if not password.strip():
        raise ValueError("口令不能为空")
    digest = password_digest(password)
    prefix = "".join(secrets.choice(string.ascii_lowercase) for _ in range(6)).encode("ascii")
    plain = prefix + digest + body
    cipher = _aes(digest)
    encrypted = b"".join(cipher.encrypt(_pad_last(plain[offset:offset + KEY_BLOCK]))
                         for offset in range(0, len(plain), KEY_BLOCK))
    return b"\n".join([PRIVATE_BEGIN + b"\n" + ENCRYPTED_MARK,
                       _b85encode(encrypted), PRIVATE_END])


def decrypt_private_key(data, password):
    """去掉 .hesk 私钥口令，还原成原版明文格式；口令错误抛 ValueError。不依赖 TenSEAL。"""
    data = _as_bytes(data)
    lines = [line.strip() for line in data.replace(b"\r\n", b"\n").split(b"\n")]
    lines = [line for line in lines if line]
    if not lines or lines[0] != PRIVATE_BEGIN:
        raise ValueError("这不是 CKKS 私钥（缺少 BEGIN CKKS PRIVATE KEY）")
    if lines[-1] != PRIVATE_END:
        raise ValueError("CKKS 私钥的结尾标记不完整，文件可能被改动")
    if not is_encrypted_key(data):
        raise ValueError("这个私钥没有口令，不需要解密")
    if len(lines) < 4 or lines[1] != ENCRYPTED_MARK:
        raise ValueError("私钥的 Encrypted: 标记不完整")
    encrypted = _b85decode(b"".join(lines[2:-1]), "私钥")
    if not encrypted or len(encrypted) % KEY_BLOCK:
        raise ValueError("私钥里的密文长度不对，可能被删改")
    digest = password_digest(password or "")
    cipher = _aes(digest)
    plain = _unpad_last(b"".join(
        cipher.decrypt(encrypted[offset:offset + KEY_BLOCK])
        for offset in range(0, len(encrypted), KEY_BLOCK)))
    if plain[6:38] != digest:
        raise ValueError("私钥的使用密码错误")
    return b"\n".join([PRIVATE_BEGIN, plain[38:], PRIVATE_END])


def password_digest(password):
    return hashlib.sha256((password or "").encode("utf-8")).digest()


def _aes(key):
    from Crypto.Cipher import AES
    return AES.new(key, AES.MODE_CBC, KEY_IV)


def _pad_last(block):
    missing = KEY_BLOCK - len(block)
    if 1 <= missing <= KEY_BLOCK - 1:
        return block + bytes([missing]) * missing
    return block


def _unpad_last(block):
    if not block:
        return block
    count = block[-1]
    if 1 <= count <= KEY_BLOCK - 1 and block[-count:] == bytes([count]) * count:
        return block[:-count]
    return block


def _context_from(data, begin, end, label):
    ts = require_tenseal()
    body = _body(data, begin, end, label)
    raw = _b85decode(body, label)
    try:
        context = ts.Context.load(raw)
    except Exception as exc:          # noqa: BLE001 - 底层异常类型不稳定，统一转中文
        raise ValueError("读取到的%s内容无法解析，可能不是 CKKS 密钥" % label) from exc
    context.global_scale = 2 ** ENCRYPT_SCALE_BITS
    return context


def load_symmetric_context(data):
    """读 .he 对称密钥，返回可直接加解密的 Context。"""
    context = _context_from(data, SYMMETRIC_BEGIN, SYMMETRIC_END, "CKKS 对称密钥")
    if not context.has_secret_key():
        raise ValueError("这个对称密钥里没有私钥，无法解密")
    return context


def load_public_context(data):
    """读 .hepk 公钥，返回只能加密的 Context。"""
    return _context_from(data, PUBLIC_BEGIN, PUBLIC_END, "CKKS 公钥")


def load_private_context(data, password=""):
    """读 .hesk 私钥（可以带口令），返回 (Context, SecretKey)。"""
    data = _as_bytes(data)
    if is_encrypted_key(data):
        data = decrypt_private_key(data, password)
    context = _context_from(data, PRIVATE_BEGIN, PRIVATE_END, "CKKS 私钥")
    try:
        secret_key = context.secret_key()
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("这个私钥文件里没有私钥，无法解密") from exc
    return context, secret_key


def generate_keys(scale_bits=DEFAULT_SCALE_BITS):
    """生成一套 CKKS 密钥，按原版格式给出三种文件内容。"""
    ts = require_tenseal()
    bits = check_scale_bits(scale_bits)
    context = ts.context(ts.SCHEME_TYPE.CKKS, poly_modulus_degree=POLY_MODULUS_DEGREE,
                         coeff_mod_bit_sizes=list(COEFF_MOD_BIT_SIZES))
    context.generate_galois_keys()
    context.generate_relin_keys()
    context.global_scale = 2 ** bits
    symmetric = _wrap(SYMMETRIC_BEGIN, SYMMETRIC_END, _b85encode(context.serialize(
        save_public_key=True, save_secret_key=True,
        save_galois_keys=True, save_relin_keys=True)))
    public = _wrap(PUBLIC_BEGIN, PUBLIC_END, _b85encode(context.serialize(
        save_public_key=True, save_secret_key=False,
        save_galois_keys=True, save_relin_keys=True)))
    private = _wrap(PRIVATE_BEGIN, PRIVATE_END, _b85encode(context.serialize(
        save_public_key=False, save_secret_key=True,
        save_galois_keys=True, save_relin_keys=True)))
    return KeyFiles(bits, symmetric, public, private)


def _numbers(values, what):
    try:
        numbers = [float(value) for value in values]
    except (TypeError, ValueError) as exc:
        raise ValueError("%s里只能有数字" % what) from exc
    if not numbers:
        raise ValueError("%s不能为空" % what)
    if not all(math.isfinite(value) for value in numbers):
        raise ValueError("%s里有不是有限数的值" % what)
    return numbers


def encrypt_vector(values, context):
    """把一组数字加密成原版密文（Base85 字节，可直接写 .txt）。"""
    ts = require_tenseal()
    numbers = _numbers(values, "明文向量")
    if context is None:
        raise ValueError("还没有可用的 CKKS 密钥")
    context.global_scale = 2 ** ENCRYPT_SCALE_BITS
    try:
        vector = ts.ckks_vector(context, numbers)
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("无法用这把密钥加密，密钥或向量可能不对：%s" % exc) from exc
    return _b85encode(vector.serialize())


def load_cipher(payload, context):
    ts = require_tenseal()
    body = _compact(payload)
    if not body:
        raise ValueError("密文是空的")
    raw = _b85decode(body, "密文")
    try:
        return ts.CKKSVector.load(context, raw)
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("密文与这把密钥不匹配，或密文文件已损坏") from exc


def decrypt_vector(payload, context, secret_key=None):
    """解密成浮点列表；CKKS 有误差，显示前请四舍五入。"""
    vector = load_cipher(payload, context)
    if secret_key is None and not context.has_secret_key():
        raise ValueError("这把密钥没有私钥，无法解密")
    try:
        values = vector.decrypt(secret_key) if secret_key is not None else vector.decrypt()
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("私钥与密文不匹配，解密失败") from exc
    return [float(value) for value in values]


def _combine(left, right, context, operation, label):
    first = load_cipher(left, context)
    second = load_cipher(right, context)
    try:
        result = operation(first, second)
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("两个密文无法%s，可能是长度不一致或密钥不同：%s" % (label, exc)) from exc
    return _b85encode(result.serialize())


def add(left, right, context):
    return _combine(left, right, context, lambda a, b: a + b, "相加")


def subtract(left, right, context):
    return _combine(left, right, context, lambda a, b: a - b, "相减")


def multiply(payload, factor, context):
    """密文乘以标量或同长度的明文向量。"""
    vector = load_cipher(payload, context)
    operand = factor if isinstance(factor, (int, float)) else _numbers(factor, "乘数")
    try:
        result = vector * operand
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("密文无法乘以这个乘数：%s" % exc) from exc
    return _b85encode(result.serialize())


def dot(payload, vector, context):
    """密文与明文向量做点积，得到一个元素的密文。"""
    cipher = load_cipher(payload, context)
    try:
        result = cipher.dot(_numbers(vector, "向量"))
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("密文与向量无法做点积：%s" % exc) from exc
    return _b85encode(result.serialize())


def matmul(payload, matrix, context):
    """密文乘以明文矩阵（行优先的二维列表，如 [[1, 0], [0, 1]]）。"""
    cipher = load_cipher(payload, context)
    if not matrix or not all(isinstance(row, (list, tuple)) for row in matrix):
        raise ValueError("矩阵应为二维列表，如 [[1, 0], [0, 1]]")
    try:
        rows = [_numbers(row, "矩阵的每一行") for row in matrix]
        if len({len(row) for row in rows}) != 1:
            raise ValueError("矩阵每行的列数要一致")
        result = cipher.mm(rows)
    except ValueError:
        raise
    except Exception as exc:          # noqa: BLE001 - 统一成中文错误
        raise ValueError("密文无法乘以这个矩阵：%s" % exc) from exc
    return _b85encode(result.serialize())


def round_vector(values):
    return [int(round(float(value))) for value in values]


def format_vector(values):
    return "[" + ", ".join(str(int(round(float(value)))) for value in values) + "]"


def text_to_vector(text):
    """文字转原版的 33 个整数向量：先 Base32，再把字符映射到 [-16, 16]。"""
    if not text:
        raise ValueError("明文不能为空")
    encoded = base64.b32encode(text.encode("utf-8")).decode("ascii")
    values = []
    for char in encoded:
        if "A" <= char <= "Z":
            values.append(ord(char) - 81)
        elif "2" <= char <= "7":
            values.append(ord(char) - 40)
        elif char == "=":
            values.append(16)
    return values


def vector_to_text(values):
    """把 [-16, 16] 的整数向量还原成文字；范围外抛 ValueError。"""
    if not values:
        raise ValueError("向量是空的，无法还原成文字")
    encoded = []
    for value in values:
        number = int(round(float(value)))
        if -16 <= number <= 9:
            encoded.append(chr(number + 81))
        elif 10 <= number <= 15:
            encoded.append(chr(number + 40))
        elif number == 16:
            encoded.append("=")
        else:
            raise ValueError("向量里有超出文字编码范围的值（%d），无法还原成文字" % number)
    try:
        return base64.b32decode("".join(encoded).encode("ascii")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("这个向量不能还原成文字，可能运算结果不对") from exc


def parse_plain_vector(text):
    """把界面上的 [1, 2, 3]（或 1,2,3、中文逗号）安全地解析成数字列表。"""
    raw = (text or "").strip().replace("，", ",").replace("；", ",").replace("\n", ",")
    if not raw:
        raise ValueError("请先输入向量")
    items = None
    try:
        items = ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        items = [part for part in raw.strip("[]() ").split(",") if part.strip()]
    if not isinstance(items, (list, tuple)) or not items:
        raise ValueError("向量格式应为 [1, 2, 3] 这样的数字列表")
    numbers = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            try:
                numbers.append(float(str(item).strip()))
            except ValueError as exc:
                raise ValueError("向量里只能有数字") from exc
        else:
            numbers.append(float(item))
    if not all(math.isfinite(value) for value in numbers):
        raise ValueError("向量里有不是有限数的值")
    return numbers
