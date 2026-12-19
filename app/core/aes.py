# -*- coding: utf-8 -*-
"""AES 的纯逻辑：密钥生成、摘要派生、密钥文件读写、文字与文件加解密。不 import Qt。

文件格式与原 Tkinter 版一致，两边可以互相读取：
  aes_key_128.aes     16 个可见 ASCII 字符（utf-8，正好 16 字节）
  aes_key_256.aes     32 个可见 ASCII 字符（utf-8，正好 32 字节）
  aes_key_digest.aes  SHA-256 摘要的 32 字节原文
原版把文件内容直接交给 AES.new() 当 key，所以密钥文件必须正好 16 或 32 字节。
"""
import base64
import binascii
import hashlib
import os
import random
from collections import namedtuple
from math import ceil, floor

from Crypto.Cipher import AES

from app.core.encoding import unwrap_cipher, wrap_cipher

# 原版 create_aes_key() 里的字符表：A-Z、a-z，再接 43 个符号，共 95 个。
PUNCTUATION = " ,./;'[]\\`1234567890-=<>?:\"{}|~!@#$%^&*()_+"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz" + PUNCTUATION

KEYS_DIR = "keys"


def length_for(bits):
    """128 位要 16 字节，256 位要 32 字节。"""
    if bits not in (128, 256):
        raise ValueError("只支持 128 位或 256 位密钥")
    return bits // 8


def random_key(bits=128, rng=None):
    """生成密钥的原始字节，内容就是原版那种可见 ASCII 字符串。"""
    rng = rng or random.SystemRandom()
    length = length_for(bits)
    return "".join(rng.choice(ALPHABET) for _ in range(length)).encode("ascii")


def key_text(key):
    """给界面看的字符串。随机密钥一定是 ASCII，读来的文件用替换避免解码报错。"""
    return key.decode("utf-8", "replace")


def hex_text(data):
    return data.hex().upper()


def base64_text(data):
    return base64.b64encode(data).decode("ascii")


def default_key_path(bits):
    """原版保存到 <当前目录>\\keys\\aes_key_128.aes，这里保持同样的命名。"""
    return os.path.join(os.getcwd(), KEYS_DIR, "aes_key_%d.aes" % bits)


def default_digest_path():
    return os.path.join(os.getcwd(), KEYS_DIR, "aes_key_digest.aes")


def save_key(path, data):
    """按原版格式写密钥文件，父目录不存在就建出来（原版也会建 keys）。"""
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(data)
    return path


def read_key(path):
    with open(path, "rb") as stream:
        return stream.read()


def check_key(data):
    """原版把文件内容直接给 AES.new()，长度不对解密时才会炸，这里提前拦。"""
    if len(data) not in (16, 32):
        raise ValueError("密钥文件应该是 16 或 32 字节，实际 %d 字节" % len(data))
    return data


def sha256_of_text(text):
    # 原版 Tk 的 Text.get("1.0", "end") 总带结尾换行，实际摘要的是文字 + "\n"；
    # 这里补上，保证同一段文字派生出与原版相同的密钥。文件模式不带换行，别加。
    return hashlib.sha256((text + "\n").encode("utf-8")).digest()


def sha256_of_file(path, block_size=32 * 1024 * 1024):
    """分块读取，和原版一样按 32 MB 一段，避免大文件占满内存。"""
    hasher = hashlib.sha256()
    with open(path, "rb") as stream:
        block = stream.read(block_size)
        while block:
            hasher.update(block)
            block = stream.read(block_size)
    return hasher.digest()


def key_from_digest(digest):
    """SHA-256 摘要正好 32 字节，取前 32 字节就是 AES-256 密钥。"""
    if len(digest) < 32:
        raise ValueError("摘要不足 32 字节，无法直接作 AES-256 密钥")
    return digest[:32]


def key_from_file(path):
    """密钥文件里的原始 bytes 直接当密钥，原版就是这么交给 AES.new() 的。"""
    return check_key(read_key(path))


HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _decode_base64_key(text):
    """能按 Base64 解出 16 或 32 字节就返回，否则 None。"""
    if not text:
        return None
    padded = text + "=" * (-len(text) % 4)     # 允许省略结尾的 =
    try:
        data = base64.b64decode(padded, validate=True)
    except (binascii.Error, ValueError):
        return None
    return data if len(data) in (16, 32) else None


def parse_manual_key(text):
    """手动输入的密钥：64 位十六进制、Base64 或 16/32 字节文本，自动识别。

    顺序是原样文本、去掉首尾空白、64 位十六进制、Base64：16/32 字节的原文最先
    认出来，不会误伤；64 位十六进制只按十六进制解释，剩下的交给 Base64。
    返回密钥 bytes；都认不出就抛 ValueError，并说清期望 16 或 32 字节。
    """
    value = "" if text is None else str(text)
    if not value.strip():
        raise ValueError("请先输入手动密钥")
    raw = value.encode("utf-8")
    if len(raw) in (16, 32):
        return raw
    trimmed = value.strip().encode("utf-8")     # 从文件里粘进来常带首尾空白
    if len(trimmed) in (16, 32):
        return trimmed
    compact = "".join(value.split())
    if len(compact) == 64 and set(compact) <= HEX_DIGITS:
        return bytes.fromhex(compact)
    decoded = _decode_base64_key(compact)
    if decoded is not None:
        return decoded
    raise ValueError("无法识别的手动密钥：当前 %d 字节，期望 64 位十六进制、Base64，"
                     "或正好 16 / 32 字节的文本" % len(raw))


# ───────────── 文字加解密（对齐原版 aes_word） ─────────────

BLOCK_SIZE = 16
MODES = ("CBC", "ECB")
PADDINGS = ("pkcs7 padding", "iso 10126 padding", "zero padding")
DEFAULT_PADDING = PADDINGS[0]
# 斑马线内部的黑线只有最后一段按用户选的填充处理，其余段落原版用 no padding。
NO_PADDING = "no padding"
DEFAULT_IV_TEXT = "default"

ISO_MARKERS = "123456789ABCDEF"


def iv_for(iv_text=""):
    """原版把偏移量文字算 MD5 当 IV，没填就用 "default" 的 MD5。"""
    return hashlib.md5((iv_text or DEFAULT_IV_TEXT).encode("utf-8")).digest()


def make_cipher(key, mode="CBC", iv_text="", iv=None):
    """iv 给原始 16 字节时直接用，否则按原版把偏移量文字算 MD5。"""
    check_key(key)
    mode = (mode or "").upper()
    if mode == "ECB":
        return AES.new(key, AES.MODE_ECB)
    if mode == "CBC":
        return AES.new(key, AES.MODE_CBC, iv if iv is not None else iv_for(iv_text))
    raise ValueError("不支持的模式：%s" % mode)


def add_to_16(content):
    """原版 add_to_16 的 ZeroPadding：补 0 到 16 的整数倍，整块时不补。"""
    add = (BLOCK_SIZE - len(content) % BLOCK_SIZE) % BLOCK_SIZE
    return content + b"\0" * add


def iso_padding(content, rng=None):
    """原版 iso_padding：随机可见 ASCII，最后一位是 "123456789ABCDEF" 的字符。

    注意原版末位写的是 ASCII 字符（0x31 起），不是标准 ISO 10126 的字节长度；
    去填充按同一个字符表反推，两边自洽，这里保持一致。
    """
    padding_length = BLOCK_SIZE - len(content)
    if not 1 <= padding_length <= 15:
        return content
    rng = rng or random
    body = "".join(rng.choice(ALPHABET) for _ in range(padding_length - 1))
    body += ISO_MARKERS[padding_length - 1]
    return content + body.encode("utf-8")


def pkcs7_padding(content):
    """原版 pkcs7_padding：填充字节都等于长度，整块时不补（原版就是这样）。"""
    padding_length = BLOCK_SIZE - len(content)
    if not 1 <= padding_length <= 15:
        return content
    return content + bytes([padding_length]) * padding_length


def de_iso_padding(de_text):
    if not de_text:
        return de_text
    tail = chr(de_text[-1])
    if tail in ISO_MARKERS:
        return de_text[:BLOCK_SIZE - (ISO_MARKERS.index(tail) + 1)]
    return de_text


def de_pkcs7_padding(de_text):
    """末字节是 n 且最后 n 个字节都等于 n 才去掉，避免误删。"""
    if not de_text:
        return de_text
    count = de_text[-1]
    if 1 <= count <= 15 and de_text[-count:] == bytes([count]) * count:
        return de_text[:-count]
    return de_text


def pad(content, padding=DEFAULT_PADDING):
    if padding == "zero padding":
        return add_to_16(content)
    if padding == "iso 10126 padding":
        return iso_padding(content)
    if padding == "pkcs7 padding":
        return pkcs7_padding(content)
    raise ValueError("不支持的填充方式：%s" % padding)


def de_padding(de_text, padding=DEFAULT_PADDING):
    if padding == NO_PADDING:
        return de_text
    if padding == "zero padding":
        return de_text.rstrip(b"\x00")
    if padding == "iso 10126 padding":
        return de_iso_padding(de_text)
    if padding == "pkcs7 padding":
        return de_pkcs7_padding(de_text)
    raise ValueError("不支持的填充方式：%s" % padding)


def encrypt_bytes(data, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING):
    """按 16 字节分块加密，只有最后一块不满时才填充（原版逐块读文件的等价实现）。"""
    cipher = make_cipher(key, mode, iv_text)
    out = bytearray()
    for offset in range(0, len(data), BLOCK_SIZE):
        block = data[offset:offset + BLOCK_SIZE]
        if len(block) < BLOCK_SIZE:
            block = pad(block, padding)
        out += cipher.encrypt(block)
    return bytes(out)


def decrypt_bytes(data, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING):
    if len(data) % BLOCK_SIZE:
        raise ValueError("密文长度不是 16 的整数倍，可能被删改")
    cipher = make_cipher(key, mode, iv_text)
    out = bytearray()
    total = len(data)
    for offset in range(0, total, BLOCK_SIZE):
        block = cipher.decrypt(data[offset:offset + BLOCK_SIZE])
        if offset + BLOCK_SIZE == total:
            block = de_padding(block, padding)
        out += block
    return bytes(out)


def encrypt_text(text, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                 encoding="Base64"):
    """文字 → UTF-8 字节 → 分块加密 → Base64 密文（或 emoji 映射后的密文）。"""
    raw = encrypt_bytes(text.encode("utf-8"), key, mode, iv_text, padding)
    return wrap_cipher(base64.b64encode(raw).decode("ascii"), encoding)


def decrypt_text(cipher_text, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                 encoding="Base64"):
    """Base64 或 emoji 密文 → 分块解密 → 去填充 → UTF-8 文字。"""
    code = unwrap_cipher((cipher_text or "").strip(), encoding)
    try:
        raw = base64.b64decode(code)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("不是正确的 Base64 密文") from exc
    data = decrypt_bytes(raw, key, mode, iv_text, padding)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("密钥或密文可能不正确，解出的内容不是 UTF-8 文字") from exc


# ───────────── 文件（夹）加解密（对齐原版 aes_file） ─────────────
#
# 原版有两种密文格式，解密时按内容自动识别，不靠扩展名：
#   按块数加密   times|密文块..., 明文尾部      times=0 表示整份文件都加密
#   斑马线       begin 明文, 黑线密文, 白线明文, …, 尾部明文 ||Auto begin|black|white|number|end
# times 是加密了多少个 16 字节块；斑马线的五个参数都是字节数，写在文件末尾。

FULL_FILE = "完整文件"
ZEBRA = "斑马线加密法"
CUSTOM_UNITS = "其他长度"
FILE_SIZE_CHOICES = (FULL_FILE, "1单位", "10单位", "516单位", "5160单位", CUSTOM_UNITS, ZEBRA)

# 原版黑线宽度 = 用户填的宽度 × settings.dll 里的单位数（默认 7）× 16 字节，即 1 单位 = 112 字节。
ZEBRA_UNIT_BYTES = 112

COPY_CHUNK = 1024 * 1024
ENCRYPT_TAG = "_AES_Encrypted"
DECRYPT_TAG = "_AES_Decrypted"
FOLDER_ENCRYPTED = "AES_Encrypted"
FOLDER_DECRYPTED = "AES_Decrypted"

_MAX_PREFIX_DIGITS = 12
_SUFFIX_WINDOW = 4096

ZebraParams = namedtuple("ZebraParams", "begin width number end")
ZebraLayout = namedtuple("ZebraLayout", "begin black_width white_width number end")
FileResult = namedtuple("FileResult", "name output ok detail")
FileReport = namedtuple("FileReport", "out_dir results")


def units_for(size_choice, custom=None):
    """把界面上的「加密大小」换成要加密的块数；0 表示整份文件。"""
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
        raise ValueError("斑马线加密法没有块数参数")
    text = size_choice[:-2] if size_choice.endswith("单位") else size_choice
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
        # 负数代表倒着数，0 代表文件末尾；转正后仍越界的收敛到两端。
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
    """原版 OriginFile.tag 的等价实现：把斑马线参数换算成各段的字节数。"""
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
    black_width = width * ZEBRA_UNIT_BYTES
    if count > 1:
        white_width = floor((end - begin - count * black_width) / (count - 1))
    else:
        white_width = end - begin - black_width
    if white_width < 0:
        # 白线不够放时原版把整条斑马线压成一根黑线，位置按 112 字节向上取整。
        black_width = ceil((end - begin) / ZEBRA_UNIT_BYTES) * ZEBRA_UNIT_BYTES
        count = 1
        white_width = 0
    if black_width < BLOCK_SIZE:
        raise ValueError("起始位置和末尾位置太近，斑马线没有可加密的空间")
    if count > 1:
        tail = size - begin - black_width * count - white_width * (count - 1)
    else:
        tail = size - begin - black_width - white_width
    return ZebraLayout(begin, black_width, white_width, count, max(tail, 0))


def zebra_spans(size, layout):
    """原版写循环真正会读到的加密区间。

    回退成一根黑线时 black_width 按原版向上取整到 112 的倍数，尾部可能为 0，
    而写循环读到文件尾就停。这里把每根黑线裁到文件内，长度不会越过文件尾。
    """
    spans = []
    cursor = layout.begin
    for index in range(layout.number):
        stop = min(cursor + layout.black_width, size)
        if stop > cursor:
            spans.append([cursor, stop - cursor])
        cursor += layout.black_width
        if index + 1 < layout.number:
            cursor += layout.white_width
    return spans


class _BodyReader:
    """只让解密读到密文主体末尾，不把 ``||Auto...`` 参数后缀当成密文块。"""

    def __init__(self, stream, size):
        self._stream = stream
        self._remaining = max(0, int(size))

    def read(self, size=-1):
        if self._remaining <= 0:
            return b""
        if size is None or size < 0 or size > self._remaining:
            size = self._remaining
        chunk = self._stream.read(size)
        self._remaining -= len(chunk)
        return chunk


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


def _encrypt_segment(dst, src, cipher, padding, black_width):
    """加密一根黑线：刚好整块时按原样加密，末尾不满一块才填充。"""
    processed = 0
    while processed < black_width:
        block = src.read(BLOCK_SIZE)
        if not block:
            return
        if len(block) < BLOCK_SIZE:
            dst.write(cipher.encrypt(pad(block, padding)))
            return
        dst.write(cipher.encrypt(block))
        processed += BLOCK_SIZE


def _decrypt_segment(dst, src, cipher, padding, black_width):
    """解密一根黑线，最后一块按 padding 去填充（中间段落传 no padding 时等于不去）。"""
    block = src.read(BLOCK_SIZE)
    if not block:
        raise ValueError("斑马线密文不完整，可能被删改")
    processed = 0
    while block:
        if len(block) < BLOCK_SIZE:
            raise ValueError("斑马线里的密文块不足 16 字节，可能被删改")
        plain = cipher.decrypt(block)
        processed += BLOCK_SIZE
        if processed >= black_width:
            dst.write(de_padding(plain, padding))
            return
        block = src.read(BLOCK_SIZE)
        if not block:
            dst.write(de_padding(plain, padding))
            return
        dst.write(plain)


def encrypt_file(in_path, out_path, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                 units=0, iv=None):
    """流式加密文件：只加密开头 units 个 16 字节块，其余原样复制。"""
    units = int(units or 0)
    if units < 0:
        raise ValueError("加密块数不能为负数")
    cipher = make_cipher(key, mode, iv_text, iv)
    with open(in_path, "rb") as src, open(out_path, "wb") as dst:
        dst.write(("%d|" % units).encode("ascii"))
        count = 0
        while True:
            block = src.read(BLOCK_SIZE)
            if not block:
                break
            count += 1
            if len(block) < BLOCK_SIZE:
                block = pad(block, padding)
            dst.write(cipher.encrypt(block))
            if units and count >= units:
                _copy_stream(src, dst)
                break
    return out_path


def _read_units_prefix(src):
    """读密文开头的「块数|」，读不到就返回 None。"""
    digits = bytearray()
    while len(digits) <= _MAX_PREFIX_DIGITS:
        char = src.read(1)
        if char == b"|":
            return int(digits) if digits else None
        if not char or not char.isdigit():
            return None
        digits += char
    return None


def _zebra_suffix(path):
    """返回 (斑马线布局, 密文主体末尾偏移)；不是斑马线返回 None。"""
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
    if len(values) != 5 or min(values) < 0 or values[3] < 1 or values[1] < BLOCK_SIZE:
        return None
    return ZebraLayout(*values), size - window + marker


def read_zebra_suffix(path):
    """读斑马线密文末尾的 ||Auto begin|black|white|number|end；不是斑马线返回 None。"""
    found = _zebra_suffix(path)
    return found[0] if found is not None else None


def encrypt_zebra_file(in_path, out_path, key, params, mode="CBC", iv_text="",
                       padding=DEFAULT_PADDING, iv=None):
    """按斑马线加密：明文段直出，黑线段逐块加密，末尾写回参数。"""
    layout = zebra_layout(os.path.getsize(in_path), params.begin, params.end,
                          params.width, params.number)
    cipher = make_cipher(key, mode, iv_text, iv)
    with open(in_path, "rb") as src, open(out_path, "wb") as dst:
        _copy_exact(src, dst, layout.begin)
        if layout.number == 1:
            _encrypt_segment(dst, src, cipher, padding, layout.black_width)
            _copy_exact(src, dst, layout.white_width)
        else:
            for index in range(1, 2 * layout.number):
                if index % 2:
                    _encrypt_segment(dst, src, cipher, padding, layout.black_width)
                else:
                    _copy_exact(src, dst, layout.white_width)
        _copy_exact(src, dst, layout.end)
        suffix = "|".join(str(value) for value in layout)
        dst.write(b"||Auto" + suffix.encode("ascii"))
    return layout


def decrypt_zebra_file(in_path, out_path, key, mode="CBC", iv_text="",
                       padding=DEFAULT_PADDING, layout=None, iv=None):
    found = _zebra_suffix(in_path)
    if found is None:
        if layout is None:
            raise ValueError("斑马线参数不完整，可能文件被删改")
        body_size = os.path.getsize(in_path)
    else:
        suffix_layout, body_size = found
        if layout is None:
            layout = suffix_layout
    cipher = make_cipher(key, mode, iv_text, iv)
    with open(in_path, "rb") as raw, open(out_path, "wb") as dst:
        src = _BodyReader(raw, body_size)
        _copy_exact(src, dst, layout.begin)
        if layout.number == 1:
            use_padding = padding if layout.white_width + layout.end == 0 else NO_PADDING
            _decrypt_segment(dst, src, cipher, use_padding, layout.black_width)
            _copy_exact(src, dst, layout.white_width)
        else:
            for index in range(1, 2 * layout.number):
                if index % 2:
                    last = index == 2 * layout.number - 1
                    use_padding = padding if (last and layout.end == 0) else NO_PADDING
                    _decrypt_segment(dst, src, cipher, use_padding, layout.black_width)
                else:
                    _copy_exact(src, dst, layout.white_width)
        _copy_exact(src, dst, layout.end)
    return out_path


def _decrypt_units_stream(src, dst, cipher, padding, units):
    block = src.read(BLOCK_SIZE)
    count = 0
    while block:
        if len(block) < BLOCK_SIZE:
            raise ValueError("密文长度不是 16 的整数倍，可能被删改")
        plain = cipher.decrypt(block)
        count += 1
        following = src.read(BLOCK_SIZE)
        if not following:
            dst.write(de_padding(plain, padding))
            return
        dst.write(plain)
        if units and count >= units:
            dst.write(following)
            _copy_stream(src, dst)
            return
        block = following


def decrypt_file(in_path, out_path, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                 iv=None):
    """先按「块数|」格式解，认不出再看末尾是不是斑马线参数。"""
    with open(in_path, "rb") as src:
        units = _read_units_prefix(src)
        if units is not None:
            cipher = make_cipher(key, mode, iv_text, iv)
            with open(out_path, "wb") as dst:
                _decrypt_units_stream(src, dst, cipher, padding, units)
            return out_path
    layout = read_zebra_suffix(in_path)
    if layout is None:
        raise ValueError("认不出这份密文：开头没有块数，末尾也没有斑马线参数")
    return decrypt_zebra_file(in_path, out_path, key, mode, iv_text, padding, layout, iv)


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


def encrypt_target(target, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                   size_choice=FULL_FILE, custom_units=None, zebra=None,
                   folder=False, delete_origin=False, on_file=None):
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
                encrypt_zebra_file(path, out_path, key, zebra, mode, iv_text, padding)
            else:
                encrypt_file(path, out_path, key, mode, iv_text, padding, units)
        except Exception as exc:      # noqa: BLE001 - 边界处把失败记进结果，继续下一个文件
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


def decrypt_target(target, key, mode="CBC", iv_text="", padding=DEFAULT_PADDING,
                   folder=False, delete_origin=False, on_file=None):
    """解密一个文件或文件夹的第一层文件；失败时删掉半成品，和原版一致。"""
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
            decrypt_file(path, out_path, key, mode, iv_text, padding)
        except Exception as exc:      # noqa: BLE001 - 同上，逐文件记录
            if os.path.isfile(out_path):
                try:
                    os.remove(out_path)
                except OSError:
                    pass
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
