# -*- coding: utf-8 -*-
"""RSA 的纯逻辑：密钥生成、PEM 读写、私钥口令加密、文字加解密。不 import Qt。

文件格式与原 Tkinter 版一致，两边可以互相读取：
  私钥  PEM "BEGIN RSA PRIVATE KEY"（pycryptodome exportKey 的默认格式）
  公钥  PEM "BEGIN PUBLIC KEY"（SubjectPublicKeyInfo）
  带口令私钥
        -----BEGIN RSA PRIVATE KEY-----
        Encrypted:
        <base64 密文>
        -----END RSA PRIVATE KEY-----
        密文 = AES-256-CBC(口令的 SHA-256, 固定 IV "1234567890abcdef")，
        明文 = 6 个随机小写字母 + 口令摘要 + 私钥正文，末块 PKCS#7 填充。
  文字密文  0|<单块密文长度>|<RSA 密文块>...
        正文每 112 字节一段，PKCS#1 v1.5 加密；0 表示整段文字都加密。
  文件密文  <次数>|<单块密文长度>|<RSA 密文块>...<剩余明文>
        明文每 112 字节一段加密；次数为 0 表示整份文件都加密，否则只加密开头几段。
  斑马线密文  明文段, 密文段, 明文段, …, ||Auto<begin>|<黑线密文长>|<白线长>|<根数>|<尾长>|<单块密文长>
        与 AES 斑马线只差末尾多一个单块密文长度。
  签名     base64(PKCS#1 v1.5 对 SHA-384 摘要的签名)；文字先去掉结尾换行，文件直接摘要原文。
"""
import base64
import binascii
import hashlib
import os
import secrets
import string
from collections import namedtuple
from math import ceil, floor

from Crypto.Cipher import AES, PKCS1_v1_5
from Crypto.Hash import SHA384
from Crypto.PublicKey import RSA
from Crypto.Signature import PKCS1_v1_5 as PKCS1_signature

from app.core.encoding import from_emoji, to_emoji

BITS_CHOICES = (1024, 2048, 3072, 4096)
MIN_BITS = 1024
DEFAULT_BITS = 1024

ENCODINGS = ("base64", "emoji")
DEFAULT_ENCODING = ENCODINGS[0]

BLOCK_SIZE = 112
KEYS_DIR = "keys"

PRIVATE_BEGIN = b"-----BEGIN RSA PRIVATE KEY-----"
PRIVATE_END = b"-----END RSA PRIVATE KEY-----"
PUBLIC_BEGIN = b"-----BEGIN PUBLIC KEY-----"
ENCRYPTED_MARK = b"Encrypted:"
KEY_IV = b"1234567890abcdef"
# pycryptodome 的 None 哨兵遇到填充错误时返回 b"" 而不是 None；换成 bytes 哨兵才分辨得出失败。
# 0xFF 不是合法 UTF-8 字节，正常文字块不可能等于它。
DECRYPT_SENTINEL = b"\xff" * 16

KeyPair = namedtuple("KeyPair", "bits public_pem private_pem")


def _as_bytes(data):
    return data.encode("utf-8") if isinstance(data, str) else bytes(data)


def check_bits(bits):
    try:
        value = int(bits)
    except (TypeError, ValueError) as exc:
        raise ValueError("密钥长度应为整数") from exc
    if value < MIN_BITS:
        raise ValueError("密钥长度至少 %d 位" % MIN_BITS)
    return value


def generate_key_pair(bits=DEFAULT_BITS):
    """生成一对 PEM 密钥，格式与 RSA.generate().exportKey() 相同。"""
    bits = check_bits(bits)
    key = RSA.generate(bits)
    return KeyPair(bits, key.publickey().exportKey(), key.exportKey())


def default_public_path(bits):
    return os.path.join(os.getcwd(), KEYS_DIR, "RSA_public_key_%d.pem" % check_bits(bits))


def default_private_path(bits):
    return os.path.join(os.getcwd(), KEYS_DIR, "RSA_private_key_%d.pem" % check_bits(bits))


def save_key(path, data):
    """按原版格式写 PEM 文件，父目录不存在就建出来。"""
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(data)
    return path


def read_key(path):
    with open(path, "rb") as stream:
        return stream.read()


def check_public(data):
    data = _as_bytes(data)
    if PUBLIC_BEGIN not in data:
        raise ValueError("这不是 RSA 公钥（缺少 BEGIN PUBLIC KEY）")
    return data


def check_private(data):
    data = _as_bytes(data)
    if PRIVATE_BEGIN not in data:
        raise ValueError("这不是 RSA 私钥（缺少 BEGIN RSA PRIVATE KEY）")
    if PUBLIC_BEGIN in data:
        raise ValueError("这是公钥，不是私钥")
    return data


def read_public(path):
    return check_public(read_key(path))


def read_private(path):
    return check_private(read_key(path))


def is_encrypted(data):
    return ENCRYPTED_MARK in _as_bytes(data)


def password_digest(password):
    return hashlib.sha256((password or "").encode("utf-8")).digest()


def _private_body(pem):
    lines = pem.replace(b"\r\n", b"\n").strip(b"\n").split(b"\n")
    if len(lines) < 3 or lines[0].strip() != PRIVATE_BEGIN or lines[-1].strip() != PRIVATE_END:
        raise ValueError("私钥 PEM 的起止行不完整")
    body = b"\n".join(line.strip() for line in lines[1:-1] if line.strip())
    if not body:
        raise ValueError("私钥 PEM 里没有正文")
    return body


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


def encrypt_private(private_pem, password):
    """把私钥正文加密成原版的 "Encrypted:" PEM，口令经 SHA-256 派生 AES-256 密钥。"""
    private_pem = check_private(private_pem)
    if is_encrypted(private_pem):
        raise ValueError("这把私钥已经加过口令，不能重复加密")
    password = password or ""
    if not password.strip():
        raise ValueError("口令不能为空")
    body = _private_body(private_pem)
    digest = password_digest(password)
    prefix = "".join(secrets.choice(string.ascii_lowercase) for _ in range(6)).encode("ascii")
    plain = prefix + digest + body
    cipher = AES.new(digest, AES.MODE_CBC, KEY_IV)
    encrypted = b"".join(cipher.encrypt(_pad_last(plain[offset:offset + AES.block_size]))
                         for offset in range(0, len(plain), AES.block_size))
    return b"\n".join([PRIVATE_BEGIN + b"\n" + ENCRYPTED_MARK,
                       base64.b64encode(encrypted), PRIVATE_END])


def decrypt_private(encrypted_pem, password):
    """去掉口令，还原成普通 PEM。口令错误时抛 ValueError。"""
    encrypted_pem = check_private(encrypted_pem)
    if not is_encrypted(encrypted_pem):
        raise ValueError("这把私钥没有口令，不需要解密")
    lines = [line.strip() for line in encrypted_pem.replace(b"\r\n", b"\n").split(b"\n")]
    try:
        start = lines.index(PRIVATE_BEGIN)
        end = len(lines) - 1 - lines[::-1].index(PRIVATE_END)
    except ValueError as exc:
        raise ValueError("私钥 PEM 的起止行不完整") from exc
    if start + 1 >= end or lines[start + 1] != ENCRYPTED_MARK:
        raise ValueError("私钥 PEM 的 Encrypted: 标记不完整")
    payload = b"".join(line for line in lines[start + 2:end] if line)
    try:
        encrypted = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("私钥里的密文不是正确的 Base64") from exc
    if not encrypted or len(encrypted) % AES.block_size:
        raise ValueError("私钥里的密文长度不对，可能被删改")
    cipher = AES.new(password_digest(password), AES.MODE_CBC, KEY_IV)
    chunks = [cipher.decrypt(encrypted[offset:offset + AES.block_size])
              for offset in range(0, len(encrypted), AES.block_size)]
    plain = _unpad_last(b"".join(chunks))
    if plain[6:38] != password_digest(password):
        raise ValueError("私钥口令错误")
    return b"\n".join([PRIVATE_BEGIN, plain[38:], PRIVATE_END])


def load_public(data):
    data = check_public(data)
    try:
        return RSA.importKey(data)
    except (ValueError, IndexError, TypeError) as exc:
        raise ValueError("公钥内容无法解析") from exc


def load_private(data, password=""):
    data = check_private(data)
    if is_encrypted(data):
        data = decrypt_private(data, password)
    try:
        return RSA.importKey(data)
    except (ValueError, IndexError, TypeError) as exc:
        raise ValueError("私钥内容无法解析") from exc


def _read_int_field(data, position):
    end = data.find(b"|", position)
    if end < 0:
        raise ValueError("密文开头缺少分段信息，可能不是 RSA 文字密文")
    field = data[position:end]
    if not field or not field.isdigit() or len(field) > 10:
        raise ValueError("密文开头的分段信息不正确")
    return int(field), end + 1


def encrypt_container(text, public_pem):
    """把文字按 112 字节切块加密，返回原版的 0|长度|密文块 容器。"""
    if not text:
        raise ValueError("明文不能为空")
    cipher = PKCS1_v1_5.new(load_public(public_pem))
    raw = text.encode("utf-8")
    blocks = []
    for offset in range(0, len(raw), BLOCK_SIZE):
        try:
            blocks.append(cipher.encrypt(raw[offset:offset + BLOCK_SIZE]))
        except ValueError as exc:
            raise ValueError("公钥长度不足，无法加密这一段文字") from exc
    return ("0|%d|" % len(blocks[0])).encode("ascii") + b"".join(blocks)


def decrypt_container(payload, private_pem, password=""):
    payload = _as_bytes(payload)
    if not payload:
        raise ValueError("密文是空的")
    times, position = _read_int_field(payload, 0)
    length, position = _read_int_field(payload, position)
    if length < 16:
        raise ValueError("密文的分段长度不对，可能被删改")
    cipher = PKCS1_v1_5.new(load_private(private_pem, password))
    rest = payload[position:]
    if not rest:
        raise ValueError("密文里没有加密块")
    out = bytearray()
    count = 0
    while rest and (times == 0 or count < times):
        if len(rest) < length:
            raise ValueError("密文最后一段不完整，可能被删改")
        block, rest = rest[:length], rest[length:]
        try:
            plain = cipher.decrypt(block, DECRYPT_SENTINEL)
        except ValueError as exc:
            raise ValueError("私钥与密文不匹配，解密失败") from exc
        if not plain or plain == DECRYPT_SENTINEL:
            raise ValueError("私钥与密文不匹配，解密失败")
        out += plain
        count += 1
    out += rest
    return bytes(out)


def _encoding_name(encoding):
    name = (encoding or DEFAULT_ENCODING).strip().lower()
    if name not in ENCODINGS:
        raise ValueError("不支持的密文编码：%s" % encoding)
    return name


def encode_cipher(payload, encoding=DEFAULT_ENCODING):
    name = _encoding_name(encoding)
    text = base64.b64encode(payload).decode("ascii")
    return to_emoji(text) if name == "emoji" else text


def decode_cipher(cipher_text, encoding=DEFAULT_ENCODING):
    name = _encoding_name(encoding)
    text = "".join((cipher_text or "").split())
    if not text:
        raise ValueError("密文是空的")
    if name == "emoji":
        text = from_emoji(text)
        if "?" in text:
            raise ValueError("密文里混有无法识别的 emoji，请确认编码方式选对了")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("不是正确的 Base64 密文") from exc


def encrypt_text(text, public_pem, encoding=DEFAULT_ENCODING):
    return encode_cipher(encrypt_container(text, public_pem), encoding)


def decrypt_text(cipher_text, private_pem, password="", encoding=DEFAULT_ENCODING):
    payload = decode_cipher(cipher_text, encoding)
    plain = decrypt_container(payload, private_pem, password)
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("解密出的内容不是 UTF-8 文字，私钥可能不对") from exc


# ───────────── 文件（夹）加解密（对齐原版 rsa_file） ─────────────
#
# 原版把明文按 112 字节一段切开，每段单独 PKCS#1 v1.5 加密；密文块长度等于密钥
# 字节数（1024 位是 128 字节），所以写在开头的「次数|块长|」里只要一个块长。
#   times != 0  只加密开头 times 段，其余明文原样跟在密文块后面
#   times == 0  整份文件都加密
# 斑马线密文在末尾写 ||Auto 加六个参数，最后一个是一单位明文对应的密文长度。

FULL_FILE = "完整文件"
ZEBRA = "斑马线加密法"
CUSTOM_UNITS = "其他长度"
FILE_SIZE_CHOICES = (FULL_FILE, "1单位", "10单位", "516单位", "5160单位", CUSTOM_UNITS, ZEBRA)
UNITS_SUFFIX = "单位"

COPY_CHUNK = 1024 * 1024
ENCRYPT_TAG = "_RSA_Encrypted"
DECRYPT_TAG = "_RSA_Decrypted"
FOLDER_ENCRYPTED = "RSA_Encrypted"
FOLDER_DECRYPTED = "RSA_Decrypted"
SIGN_SUFFIX = ".sign"
HASH_BLOCK = 32 * 1024 * 1024

_MAX_PREFIX_DIGITS = 12
_SUFFIX_WINDOW = 4096

ZebraParams = namedtuple("ZebraParams", "begin width number end")
ZebraLayout = namedtuple("ZebraLayout", "begin black_width white_width number end")
ZebraFileLayout = namedtuple("ZebraFileLayout",
                             "begin black_width white_width number end unit_cipher")
FileResult = namedtuple("FileResult", "name output ok detail")
FileReport = namedtuple("FileReport", "out_dir results")
SignedFile = namedtuple("SignedFile", "signature path")


def units_for(size_choice, custom=None):
    """把界面上的「加密大小」换成要加密的 112 字节段数；0 表示整份文件。"""
    if size_choice in (None, "", FULL_FILE):
        return 0
    if size_choice == CUSTOM_UNITS:
        try:
            units = int(str(custom).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError("自定义加密长度应为正整数") from exc
        if units < 1:
            raise ValueError("自定义加密长度应为正整数")
        return units
    if size_choice == ZEBRA:
        raise ValueError("斑马线加密法没有段数参数")
    text = str(size_choice)
    if text.endswith(UNITS_SUFFIX):
        text = text[:-len(UNITS_SUFFIX)]
    try:
        units = int(text)
    except ValueError as exc:
        raise ValueError("无法识别的加密大小：%s" % size_choice) from exc
    if units < 0:
        raise ValueError("加密大小不能为负数")
    return units


def _zebra_positions(begin_text, end_text, size):
    """百分比或 KB 位置转成字节偏移，含原版的互换、取反与边界收敛。"""
    begin_text = str(begin_text).strip()
    end_text = str(end_text).strip()
    begin_pct = begin_text.endswith("%")
    end_pct = end_text.endswith("%")
    if begin_pct != end_pct:
        raise ValueError("起始位置和末尾位置要么都用百分比，要么都用 KB")
    if begin_pct:
        try:
            begin_value = float(begin_text[:-1])
            end_value = float(end_text[:-1])
        except ValueError as exc:
            raise ValueError("百分比位置应写成 0% 到 100% 的数字") from exc
        if not (0 <= begin_value <= 100 and 0 <= end_value <= 100):
            raise ValueError("百分比位置应在 0 到 100 之间")
        begin = round(begin_value / 100 * size)
        end = round(end_value / 100 * size)
    else:
        try:
            begin_value = float(begin_text)
            end_value = float(end_text)
        except ValueError as exc:
            raise ValueError("绝对位置应写成 KB 数，如 0、512、-10") from exc
        begin = round(1024 * begin_value)
        end = round(1024 * end_value)
        begin = begin if begin >= 0 else size + begin
        end = end if end > 0 else size + end
        begin = max(begin, 0)
        end = max(end, 0)
    if begin > end:
        begin, end = end, begin
    begin = begin if begin < size else 0
    end = end if end <= size else size
    return begin, end


def zebra_layout(size, begin_text, end_text, width, number):
    """原版 OriginFile.tag 的 RSA 版：一单位 112 字节，换算各段字节数。"""
    try:
        width = int(width)
        count = int(number)
    except (TypeError, ValueError) as exc:
        raise ValueError("黑线宽度和根数应为正整数") from exc
    if width < 1 or count < 1:
        raise ValueError("黑线宽度和根数至少为 1")
    if size <= 0:
        raise ValueError("空文件不能做斑马线加密")
    begin, end = _zebra_positions(begin_text, end_text, size)
    black_width = width * BLOCK_SIZE
    if count > 1:
        white_width = floor((end - begin - count * black_width) / (count - 1))
    else:
        white_width = end - begin - black_width
    if white_width < 0:
        # 白线不够放时原版把整条斑马线压成一根黑线。
        black_width = ceil((end - begin) / BLOCK_SIZE) * BLOCK_SIZE
        count = 1
        white_width = 0
    if black_width < BLOCK_SIZE:
        raise ValueError("起始位置和末尾位置太近，斑马线没有可加密的空间")
    if count > 1:
        tail = size - begin - black_width * count - white_width * (count - 1)
    else:
        tail = size - begin - black_width - white_width
    return ZebraLayout(begin, black_width, white_width, count, max(tail, 0))


def _copy_exact(src, dst, length):
    remaining = length
    while remaining > 0:
        chunk = src.read(min(COPY_CHUNK, remaining))
        if not chunk:
            break
        dst.write(chunk)
        remaining -= len(chunk)
    return length - remaining


def _copy_stream(src, dst):
    while True:
        chunk = src.read(COPY_CHUNK)
        if not chunk:
            return
        dst.write(chunk)


def _make_cipher(public_pem):
    key = load_public(public_pem)
    return PKCS1_v1_5.new(key), key.size_in_bytes()


def _make_decipher(private_pem, password):
    key = load_private(private_pem, password)
    return PKCS1_v1_5.new(key), key.size_in_bytes()


def _encrypt_block(cipher, block):
    try:
        return cipher.encrypt(block)
    except ValueError as exc:
        raise ValueError("公钥长度不足，无法加密这一段文件") from exc


def _decrypt_block(cipher, block, length):
    if len(block) != length:
        raise ValueError("密文最后一段不完整，可能被删改")
    try:
        plain = cipher.decrypt(block, DECRYPT_SENTINEL)
    except ValueError as exc:
        raise ValueError("私钥与密文不匹配，解密失败") from exc
    if not plain or plain == DECRYPT_SENTINEL:
        raise ValueError("私钥与密文不匹配，解密失败")
    return plain


def _ensure_output(path):
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise ValueError("解密结果为空，私钥或密文可能不正确")


def encrypt_file(in_path, out_path, public_pem, units=0):
    """流式加密文件：只加密开头 units 段，其余原样复制。"""
    units = int(units or 0)
    if units < 0:
        raise ValueError("加密段数不能为负数")
    cipher, _ = _make_cipher(public_pem)
    with open(in_path, "rb") as src, open(out_path, "wb") as dst:
        block = src.read(BLOCK_SIZE)
        if not block:
            raise ValueError("空文件没有可加密的内容")
        count = 0
        while block:
            count += 1
            encrypted = _encrypt_block(cipher, block)
            if count == 1:
                dst.write(("%d|%d|" % (units, len(encrypted))).encode("ascii"))
            dst.write(encrypted)
            block = src.read(BLOCK_SIZE)
            if units and count >= units:
                while block:
                    dst.write(block)
                    block = src.read(COPY_CHUNK)
                break
    return out_path


def _read_prefix_field(src):
    """读密文开头的十进制字段与后面的「|」，读不到返回 None。"""
    digits = bytearray()
    while len(digits) <= _MAX_PREFIX_DIGITS:
        char = src.read(1)
        if char == b"|":
            return int(digits) if digits else None
        if not char or not char.isdigit():
            return None
        digits += char
    return None


def _decrypt_units_stream(src, dst, cipher, length, times):
    count = 0
    if times:
        # 原版允许「次数」大于文件实际段数（小文件选了 5160 单位），读到文件尾就结束，
        # 不能按缺少加密块报错，否则会把这种合法密文判成损坏。
        while count < times:
            block = src.read(length)
            if not block:
                break
            dst.write(_decrypt_block(cipher, block, length))
            count += 1
        _copy_stream(src, dst)
        return
    while True:
        block = src.read(length)
        if not block:
            break
        dst.write(_decrypt_block(cipher, block, length))
        count += 1
    if count == 0:
        raise ValueError("密文里没有加密块")


def read_zebra_suffix(path):
    """读斑马线密文末尾的 ||Auto 六元组；不是 RSA 斑马线返回 None。"""
    size = os.path.getsize(path)
    window = min(size, _SUFFIX_WINDOW)
    with open(path, "rb") as stream:
        stream.seek(size - window)
        tail = stream.read()
    marker = tail.rfind(b"||")
    if marker < 0:
        return None
    payload = tail[marker + 2:]
    if not payload.startswith(b"Auto"):
        return None
    try:
        values = tuple(int(part) for part in payload[4:].decode("ascii").split("|"))
    except (UnicodeDecodeError, ValueError):
        return None
    if len(values) != 6 or min(values) < 0 or values[3] < 1:
        return None
    if values[1] < 16 or values[5] < 16:
        return None
    return ZebraFileLayout(*values)


def _encrypt_rsa_segment(dst, src, cipher, plain_width):
    """加密一根黑线，返回写出的密文字节数。"""
    processed = 0
    written = 0
    while processed < plain_width:
        block = src.read(BLOCK_SIZE)
        if not block:
            break
        encrypted = _encrypt_block(cipher, block)
        dst.write(encrypted)
        written += len(encrypted)
        processed += len(block)
    return written


def _decrypt_rsa_segment(dst, src, cipher, cipher_width, length):
    processed = 0
    while processed < cipher_width:
        block = src.read(length)
        if not block:
            break
        dst.write(_decrypt_block(cipher, block, length))
        processed += length


def encrypt_zebra_file(in_path, out_path, public_pem, params):
    """按斑马线加密：明文段直出，黑线段逐块加密，末尾写回六个参数。"""
    layout = zebra_layout(os.path.getsize(in_path), params.begin, params.end,
                          params.width, params.number)
    cipher, unit_cipher = _make_cipher(public_pem)
    with open(in_path, "rb") as src, open(out_path, "wb") as dst:
        _copy_exact(src, dst, layout.begin)
        black_cipher_width = 0
        if layout.number == 1:
            black_cipher_width = _encrypt_rsa_segment(dst, src, cipher, layout.black_width)
            _copy_exact(src, dst, layout.white_width)
        else:
            for index in range(1, 2 * layout.number):
                if index % 2:
                    width = _encrypt_rsa_segment(dst, src, cipher, layout.black_width)
                    if index == 1:
                        black_cipher_width = width
                else:
                    _copy_exact(src, dst, layout.white_width)
        _copy_exact(src, dst, layout.end)
        suffix = "|".join(str(value) for value in (
            layout.begin, black_cipher_width, layout.white_width,
            layout.number, layout.end, unit_cipher))
        dst.write(b"||Auto" + suffix.encode("ascii"))
    return layout


def decrypt_zebra_file(in_path, out_path, private_pem, password="", layout=None):
    if layout is None:
        layout = read_zebra_suffix(in_path)
    if layout is None:
        raise ValueError("斑马线参数不完整，可能文件被删改")
    cipher, unit_cipher = _make_decipher(private_pem, password)
    if layout.unit_cipher != unit_cipher:
        raise ValueError("斑马线里的单块密文长度与私钥不匹配，可能不是这把私钥")
    with open(in_path, "rb") as src, open(out_path, "wb") as dst:
        _copy_exact(src, dst, layout.begin)
        if layout.number == 1:
            _decrypt_rsa_segment(dst, src, cipher, layout.black_width, layout.unit_cipher)
            _copy_exact(src, dst, layout.white_width)
        else:
            for index in range(1, 2 * layout.number):
                if index % 2:
                    _decrypt_rsa_segment(dst, src, cipher, layout.black_width,
                                         layout.unit_cipher)
                else:
                    _copy_exact(src, dst, layout.white_width)
        _copy_exact(src, dst, layout.end)
    return out_path


def decrypt_file(in_path, out_path, private_pem, password=""):
    """先按「次数|块长|」格式解，认不出再看末尾是不是斑马线参数。"""
    times = length = None
    with open(in_path, "rb") as src:
        times = _read_prefix_field(src)
        if times is not None:
            length = _read_prefix_field(src)
            header = src.tell()
    if times is not None and length is not None:
        if length < 16:
            raise ValueError("密文的分块长度不对，可能被删改")
        cipher, unit_cipher = _make_decipher(private_pem, password)
        if length != unit_cipher:
            raise ValueError("密文块长与私钥不匹配，可能不是这把私钥")
        with open(in_path, "rb") as src, open(out_path, "wb") as dst:
            src.seek(header)
            _decrypt_units_stream(src, dst, cipher, length, times)
        _ensure_output(out_path)
        return out_path
    layout = read_zebra_suffix(in_path)
    if layout is None:
        raise ValueError("认不出这份密文：开头没有次数和块长，末尾也没有斑马线参数")
    decrypt_zebra_file(in_path, out_path, private_pem, password, layout)
    _ensure_output(out_path)
    return out_path


def _target_files(target, folder):
    if folder:
        if not os.path.isdir(target):
            raise ValueError("找不到文件夹：%s" % target)
        paths = [os.path.join(target, name) for name in sorted(os.listdir(target))]
        return [path for path in paths if os.path.isfile(path)], os.path.abspath(target)
    if not os.path.isfile(target):
        raise ValueError("找不到文件：%s" % target)
    return [target], os.path.dirname(os.path.abspath(target))


def _output_path(source, folder, out_dir, tag):
    if folder:
        return os.path.join(out_dir, os.path.basename(source))
    base, suffix = os.path.splitext(os.path.abspath(source))
    return base + tag + suffix


def _remove_quietly(path):
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def encrypt_target(target, public_pem, size_choice=FULL_FILE, custom_units=None,
                   zebra=None, folder=False, delete_origin=False, on_file=None):
    """加密一个文件或文件夹的第一层文件，逐文件收集结果，单个失败不影响其余。"""
    files, base_dir = _target_files(target, folder)
    if not files:
        raise ValueError("文件夹里没有可加密的文件")
    if size_choice == ZEBRA:
        if zebra is None:
            raise ValueError("斑马线加密法需要起始位置、黑线宽度、根数和末尾位置")
        units = None
    else:
        units = units_for(size_choice, custom_units)
    out_dir = os.path.join(base_dir, FOLDER_ENCRYPTED) if folder else base_dir
    if folder:
        os.makedirs(out_dir, exist_ok=True)

    results = []
    for index, path in enumerate(files):
        if on_file is not None:
            on_file(index, len(files), os.path.basename(path))
        out_path = _output_path(path, folder, out_dir, ENCRYPT_TAG)
        try:
            if units is None:
                encrypt_zebra_file(path, out_path, public_pem, zebra)
            else:
                encrypt_file(path, out_path, public_pem, units)
        except Exception as exc:      # noqa: BLE001 - 边界处把失败记进结果，继续下一个文件
            _remove_quietly(out_path)
            results.append(FileResult(os.path.basename(path), out_path, False, str(exc)))
            continue
        detail = ""
        if delete_origin:
            try:
                os.remove(path)
            except OSError as exc:
                detail = "原文件删除失败：%s" % exc
        results.append(FileResult(os.path.basename(path), out_path, True, detail))
    return FileReport(out_dir, results)


def decrypt_target(target, private_pem, password="", folder=False,
                   delete_origin=False, on_file=None):
    """解密一个文件或文件夹的第一层文件；失败时删掉半成品。"""
    files, base_dir = _target_files(target, folder)
    if not files:
        raise ValueError("文件夹里没有可解密的文件")
    out_dir = os.path.join(base_dir, FOLDER_DECRYPTED) if folder else base_dir
    if folder:
        os.makedirs(out_dir, exist_ok=True)

    results = []
    for index, path in enumerate(files):
        if on_file is not None:
            on_file(index, len(files), os.path.basename(path))
        out_path = _output_path(path, folder, out_dir, DECRYPT_TAG)
        try:
            decrypt_file(path, out_path, private_pem, password)
        except Exception as exc:      # noqa: BLE001 - 同上，逐文件记录
            _remove_quietly(out_path)
            results.append(FileResult(os.path.basename(path), out_path, False, str(exc)))
            continue
        detail = ""
        if delete_origin:
            try:
                os.remove(path)
            except OSError as exc:
                detail = "密文删除失败：%s" % exc
        results.append(FileResult(os.path.basename(path), out_path, True, detail))
    return FileReport(out_dir, results)


# ───────────── 数字签名与验签（对齐原版 rsa_sign_and_verify） ─────────────
#
# 原版先用 SHA-384 摘要，再用 PKCS#1 v1.5 私钥签名，结果 Base64 编码。
# 文字模式在摘要前会执行 .rstrip("\n")，因为原版 Tk 的 Text 总带结尾换行；
# 文件模式直接对文件字节分块做摘要，签名写到 <文件名>.sign。

def signature_path(path):
    return path + SIGN_SUFFIX


def _text_hasher(text):
    return SHA384.new((text or "").rstrip("\n").encode("utf-8"))


def _file_hasher(path):
    hasher = SHA384.new()
    with open(path, "rb") as stream:
        chunk = stream.read(HASH_BLOCK)
        while chunk:
            hasher.update(chunk)
            chunk = stream.read(HASH_BLOCK)
    return hasher


def _signature_bytes(signature):
    compact = "".join((signature or "").split())
    if not compact:
        raise ValueError("数字签名是空的")
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("数字签名不是正确的 Base64") from exc
    if not raw:
        raise ValueError("数字签名是空的")
    return raw


def _verify_hasher(hasher, signature, public_pem):
    raw = _signature_bytes(signature)
    key = load_public(public_pem)      # 公钥格式错误要报出来，不能混成「验签不通过」
    try:
        return bool(PKCS1_signature.new(key).verify(hasher, raw))
    except (ValueError, TypeError):
        return False


def sign_text(text, private_pem, password=""):
    """对文字做 SHA-384 摘要并签名，返回 Base64 字符串。"""
    key = load_private(private_pem, password)
    return base64.b64encode(PKCS1_signature.new(key).sign(_text_hasher(text))).decode("ascii")


def verify_text(text, signature, public_pem):
    """验签文字；签名被改动、公钥不对都返回 False。"""
    return _verify_hasher(_text_hasher(text), signature, public_pem)


def read_signature(path):
    """读 .sign 文件里的 Base64 签名文本。"""
    try:
        with open(path, "rb") as stream:
            text = stream.read().decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise ValueError("签名文件不是 ASCII 文本，可能选错了文件") from exc
    if not text:
        raise ValueError("签名文件是空的")
    return text


def signature_for_file(path, private_pem, password=""):
    """对文件做 SHA-384 摘要并签名，返回 Base64 签名，不写文件。"""
    hasher = _file_hasher(path)
    key = load_private(private_pem, password)
    return base64.b64encode(PKCS1_signature.new(key).sign(hasher)).decode("ascii")


def sign_file(path, private_pem, password="", out_path=None):
    """对文件做 SHA-384 摘要并签名，默认把 Base64 签名写到 <文件名>.sign。"""
    signature = signature_for_file(path, private_pem, password)
    target = out_path or signature_path(path)
    folder = os.path.dirname(os.path.abspath(target))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(target, "wb") as stream:
        stream.write(signature.encode("ascii"))
    return SignedFile(signature, target)


def verify_file(path, signature, public_pem):
    """验签文件；文件被改动、签名不对、公钥不对都返回 False。"""
    return _verify_hasher(_file_hasher(path), signature, public_pem)
