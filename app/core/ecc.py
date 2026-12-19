# -*- coding: utf-8 -*-
"""ECC 的纯逻辑：密钥生成、PEM 读写、私钥口令、ECDH 派生、文字/文件加解密、签名。不 import Qt。

格式与原 Tkinter 版一致，两边可以互相读取：
  公钥  PEM "BEGIN PUBLIC KEY"（SubjectPublicKeyInfo，曲线 SECP256K1）
  私钥  PEM "BEGIN EC PRIVATE KEY"（TraditionalOpenSSL），本体固定用口令 b"1234" 加密，
        原版 generate_private_key(BestAvailableEncryption(b'1234')) 就是这样写的。
  带口令私钥
        -----BEGIN EC PRIVATE KEY-----
        Encrypted:
        <base64 密文>
        -----END EC PRIVATE KEY-----
        密文 = AES-256-CBC(口令的 SHA-256, 固定 IV "1234567890abcdef")，
        明文 = 6 个随机小写字母 + 口令摘要 + 原私钥正文，末块 PKCS#7 填充。
        这是加在「本体已带 1234 口令」外面的一层，原版叫「私钥的使用密码」。
  会话密钥  ECDH(自己的私钥, 对方的公钥) 的 x 坐标（SECP256K1 是 32 字节）。
  文字密文  上面的会话密钥做 AES-256-CBC（固定 IV "0123456789abcdef"）PKCS#7，
        再按 Base64 或 emoji 编码。
  文件密文  与 AES 文件页相同的格式：<次数>|<密文块…><剩余明文>，
        斑马线密文末尾写 ||Auto 加五个字节数参数。
  签名     base64(ECDSA-secp256k1 对 SHA-384 摘要的签名)；摘要本身用 SHA-384，
        签名时原版又交给 ECDSA(SHA384) 再摘要一次，这里保持一致（相当于双重 SHA-384）。
"""
import base64
import binascii
import hashlib
import os
import secrets
import string
from collections import namedtuple

from Crypto.Cipher import AES
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core import aes as aes_format
from app.core.encoding import from_emoji, to_emoji

CURVES = ("SECP256K1",)
DEFAULT_CURVE = CURVES[0]
_CURVES = {"SECP256K1": ec.SECP256K1}

KEYS_DIR = "keys"
# 原版生成的 EC 私钥本体固定用 b'1234' 加密，读取时也固定传 b'1234'。
BUILTIN_PASSWORD = b"1234"

PRIVATE_BEGIN = b"-----BEGIN EC PRIVATE KEY-----"
PRIVATE_END = b"-----END EC PRIVATE KEY-----"
PUBLIC_BEGIN = b"-----BEGIN PUBLIC KEY-----"
ENCRYPTED_MARK = b"Encrypted:"
KEY_IV = b"1234567890abcdef"
ECDH_IV = b"0123456789abcdef"

BLOCK_SIZE = 16
ENCODINGS = ("base64", "emoji")
DEFAULT_ENCODING = ENCODINGS[0]

# 文件格式与 AES 文件页相同，只是外层命名带 ECC。
FILE_SIZE_CHOICES = aes_format.FILE_SIZE_CHOICES
FULL_FILE = aes_format.FULL_FILE
ZEBRA = aes_format.ZEBRA
CUSTOM_UNITS = aes_format.CUSTOM_UNITS
ZebraParams = aes_format.ZebraParams
ZebraLayout = aes_format.ZebraLayout
FileResult = aes_format.FileResult
FileReport = aes_format.FileReport

ENCRYPT_TAG = "_ECC_Encrypted"
DECRYPT_TAG = "_ECC_Decrypted"
FOLDER_ENCRYPTED = "ECC_Encrypted"
FOLDER_DECRYPTED = "ECC_Decrypted"
SIGN_SUFFIX = ".sign"
HASH_BLOCK = 32 * 1024 * 1024

KeyPair = namedtuple("KeyPair", "curve public_pem private_pem")
SignedFile = namedtuple("SignedFile", "signature path")


def _as_bytes(data):
    return data.encode("utf-8") if isinstance(data, str) else bytes(data)


def check_curve(curve):
    name = str(curve or DEFAULT_CURVE).strip().upper()
    if name not in CURVES:
        raise ValueError("只支持 %s 曲线" % "、".join(CURVES))
    return name


def generate_key_pair(curve=DEFAULT_CURVE):
    """生成一对 PEM 密钥，私钥本体和原版一样用 b'1234' 加密。"""
    curve = check_curve(curve)
    key = ec.generate_private_key(_CURVES[curve](), default_backend())
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.BestAvailableEncryption(BUILTIN_PASSWORD))
    return KeyPair(curve, public_pem, private_pem)


def default_public_path(curve=DEFAULT_CURVE):
    return os.path.join(os.getcwd(), KEYS_DIR,
                        "ECC_public_key_%s.pem" % check_curve(curve))


def default_private_path(curve=DEFAULT_CURVE):
    return os.path.join(os.getcwd(), KEYS_DIR,
                        "ECC_private_key_%s.pem" % check_curve(curve))


def save_key(path, data):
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
        raise ValueError("这不是 ECC 公钥（缺少 BEGIN PUBLIC KEY）")
    if PRIVATE_BEGIN in data:
        raise ValueError("这是私钥，不是公钥")
    return data


def check_private(data):
    data = _as_bytes(data)
    if PRIVATE_BEGIN not in data:
        raise ValueError("这不是 ECC 私钥（缺少 BEGIN EC PRIVATE KEY）")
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
    # EC 私钥正文里有 "Proc-Type / DEK-Info / 空行" 三行头部，空行必须原样保留，
    # 否则还原出来的 PEM 会少掉分隔空行，cryptography 读不了。
    lines = pem.replace(b"\r\n", b"\n").strip(b"\n").split(b"\n")
    if len(lines) < 3 or lines[0].strip() != PRIVATE_BEGIN or lines[-1].strip() != PRIVATE_END:
        raise ValueError("私钥 PEM 的起止行不完整")
    body = b"\n".join(lines[1:-1])
    if not body.strip():
        raise ValueError("私钥 PEM 里没有正文")
    return body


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
    encrypted = b"".join(
        cipher.encrypt(aes_format.pkcs7_padding(plain[offset:offset + BLOCK_SIZE]))
        for offset in range(0, len(plain), BLOCK_SIZE))
    return b"\n".join([PRIVATE_BEGIN + b"\n" + ENCRYPTED_MARK,
                       base64.b64encode(encrypted), PRIVATE_END])


def decrypt_private(encrypted_pem, password):
    """去掉外层口令，还原成「本体仍带 1234 口令」的普通 PEM。口令错误时抛 ValueError。"""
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
    if not encrypted or len(encrypted) % BLOCK_SIZE:
        raise ValueError("私钥里的密文长度不对，可能被删改")
    cipher = AES.new(password_digest(password), AES.MODE_CBC, KEY_IV)
    chunks = [cipher.decrypt(encrypted[offset:offset + BLOCK_SIZE])
              for offset in range(0, len(encrypted), BLOCK_SIZE)]
    plain = aes_format.de_pkcs7_padding(b"".join(chunks))
    if plain[6:38] != password_digest(password):
        raise ValueError("私钥口令错误")
    # 原版加密时把 END 行也算进正文，解开后会多出一条 END；这里顺手去掉，
    # 还原成一条干净的 PEM，原版仍然可以读。
    lines = plain[38:].replace(b"\r\n", b"\n").rstrip(b"\n").split(b"\n")
    while lines and lines[-1].strip() == PRIVATE_END:
        lines.pop()
    return b"\n".join([PRIVATE_BEGIN, b"\n".join(lines), PRIVATE_END])


def load_public(data):
    data = check_public(data)
    try:
        key = serialization.load_pem_public_key(data, default_backend())
    except (ValueError, TypeError) as exc:
        raise ValueError("公钥内容无法解析") from exc
    if not isinstance(key, ec.EllipticCurvePublicKey):
        raise ValueError("这不是 ECC 公钥")
    return key


def load_private(data, password=""):
    data = check_private(data)
    if is_encrypted(data):
        data = decrypt_private(data, password)
    try:
        key = serialization.load_pem_private_key(data, BUILTIN_PASSWORD, default_backend())
    except TypeError:
        # 本体没有带 1234 口令的私钥（例如别处导出的 PEM）也能读。
        try:
            key = serialization.load_pem_private_key(data, None, default_backend())
        except (ValueError, TypeError) as exc:
            raise ValueError("私钥内容无法解析，可能被改过") from exc
    except ValueError as exc:
        raise ValueError("私钥内容无法解析（本体口令不是 1234，或内容被改过）") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise ValueError("这不是 ECC 私钥")
    return key


def shared_key(public_pem, private_pem, password=""):
    """ECDH 协商出的会话密钥；双方各用自己的私钥配对方公钥，得到同一个 32 字节值。"""
    peer = load_public(public_pem)
    own = load_private(private_pem, password)
    try:
        return own.exchange(ec.ECDH(), peer)
    except ValueError as exc:
        raise ValueError("两把密钥不是同一条曲线，无法协商会话密钥") from exc


def _cipher(key):
    key = bytes(key)
    if len(key) not in (16, 32):
        raise ValueError("协商出的会话密钥长度不对")
    return AES.new(key, AES.MODE_CBC, ECDH_IV)


# ───────────── 文字加解密 ─────────────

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


def _encrypt_blocks(raw, cipher):
    out = bytearray()
    for offset in range(0, len(raw), BLOCK_SIZE):
        block = raw[offset:offset + BLOCK_SIZE]
        if len(block) < BLOCK_SIZE:
            block = aes_format.pkcs7_padding(block)
        out += cipher.encrypt(block)
    return bytes(out)


def _decrypt_blocks(data, cipher):
    if not data:
        raise ValueError("密文是空的")
    if len(data) % BLOCK_SIZE:
        raise ValueError("密文长度不是 16 的整数倍，可能被删改")
    out = bytearray()
    total = len(data)
    for offset in range(0, total, BLOCK_SIZE):
        block = cipher.decrypt(data[offset:offset + BLOCK_SIZE])
        if offset + BLOCK_SIZE == total:
            block = aes_format.de_pkcs7_padding(block)
        out += block
    return bytes(out)


def encrypt_text(text, public_pem, private_pem, password="", encoding=DEFAULT_ENCODING):
    """用「对方公钥 + 自己私钥」协商出的密钥加密文字。"""
    raw = (text or "").encode("utf-8")
    if not raw:
        raise ValueError("明文不能为空")
    cipher = _cipher(shared_key(public_pem, private_pem, password))
    return encode_cipher(_encrypt_blocks(raw, cipher), encoding)


def decrypt_text(cipher_text, public_pem, private_pem, password="", encoding=DEFAULT_ENCODING):
    """用「对方公钥 + 自己私钥」协商出的密钥解密文字。"""
    payload = decode_cipher(cipher_text, encoding)
    cipher = _cipher(shared_key(public_pem, private_pem, password))
    plain = _decrypt_blocks(payload, cipher)
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("解密出的内容不是 UTF-8 文字，密钥或密文可能不对") from exc


# ───────────── 文件（夹）加解密 ─────────────
#
# 字节格式直接复用 AES 文件页的实现，只把 IV 固定成 ECDH_IV：
#   times|密文块…  明文尾部       times=0 表示整份文件都加密
#   斑马线         明文段、黑线密文、白线明文 … ||Auto begin|black|white|number|end

def encrypt_file(in_path, out_path, key, units=0):
    return aes_format.encrypt_file(in_path, out_path, key, iv=ECDH_IV, units=units)


def decrypt_file(in_path, out_path, key):
    return aes_format.decrypt_file(in_path, out_path, key, iv=ECDH_IV)


def encrypt_zebra_file(in_path, out_path, key, params):
    return aes_format.encrypt_zebra_file(in_path, out_path, key, params, iv=ECDH_IV)


def decrypt_zebra_file(in_path, out_path, key, layout=None):
    return aes_format.decrypt_zebra_file(in_path, out_path, key, iv=ECDH_IV, layout=layout)


read_zebra_suffix = aes_format.read_zebra_suffix
zebra_layout = aes_format.zebra_layout
units_for = aes_format.units_for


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


def encrypt_target(target, public_pem, private_pem, password="", size_choice=FULL_FILE,
                   custom_units=None, zebra=None, folder=False, delete_origin=False,
                   on_file=None):
    """加密一个文件或文件夹的第一层文件，逐文件收集结果，单个失败不影响其余。"""
    key = shared_key(public_pem, private_pem, password)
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
                encrypt_zebra_file(path, out_path, key, zebra)
            else:
                encrypt_file(path, out_path, key, units)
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


def decrypt_target(target, public_pem, private_pem, password="", folder=False,
                   delete_origin=False, on_file=None):
    """解密一个文件或文件夹的第一层文件；失败时删掉半成品。"""
    key = shared_key(public_pem, private_pem, password)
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
            decrypt_file(path, out_path, key)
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


# ───────────── 数字签名与验签（对齐原版 ecc_sign_and_verify） ─────────────
#
# 原版先手算 SHA-384 摘要，再 key.sign(摘要, ec.ECDSA(SHA384()))：ECDSA 会把摘要当消息
# 再摘要一次，所以实际是双重 SHA-384。文字摘要前会 rstrip("\n")，文件直接摘要字节；
# 签名是 DER 编码的 base64，文件签名写到 <文件名>.sign。

def signature_path(path):
    return path + SIGN_SUFFIX


def _text_digest(text):
    return hashlib.sha384((text or "").rstrip("\n").encode("utf-8")).digest()


def _file_digest(path):
    hasher = hashlib.sha384()
    with open(path, "rb") as stream:
        chunk = stream.read(HASH_BLOCK)
        while chunk:
            hasher.update(chunk)
            chunk = stream.read(HASH_BLOCK)
    return hasher.digest()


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


def _sign(digest, private_pem, password=""):
    key = load_private(private_pem, password)
    return base64.b64encode(key.sign(digest, ec.ECDSA(hashes.SHA384()))).decode("ascii")


def _verify(digest, signature, public_pem):
    raw = _signature_bytes(signature)
    key = load_public(public_pem)      # 公钥格式错误要报出来，不能混成「验签不通过」
    try:
        key.verify(raw, digest, ec.ECDSA(hashes.SHA384()))
    except InvalidSignature:
        return False
    except (ValueError, TypeError):
        return False
    return True


def sign_text(text, private_pem, password=""):
    """对文字做 SHA-384 摘要并签名，返回 Base64 字符串。"""
    return _sign(_text_digest(text), private_pem, password)


def verify_text(text, signature, public_pem):
    """验签文字；签名被改动、公钥不对都返回 False。"""
    return _verify(_text_digest(text), signature, public_pem)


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
    return _sign(_file_digest(path), private_pem, password)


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
    return _verify(_file_digest(path), signature, public_pem)
