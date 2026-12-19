# -*- coding: utf-8 -*-
"""ML-DSA 后量子数字签名：封装 pqcrypto 的签名接口、耗时、长度与文本文件格式。"""
import base64
import binascii
import os
import textwrap
import time
from collections import namedtuple


DEFAULT_ALGORITHM = "ML-DSA-65"
ALGORITHMS = ("ML-DSA-44", "ML-DSA-65", "ML-DSA-87")
PUBLIC_SUFFIX = ".mldsapub"
PRIVATE_SUFFIX = ".mldsask"
SIGN_SUFFIX = ".sign"

ParameterSizes = namedtuple("ParameterSizes", "public_bytes secret_bytes signature_bytes")
PARAMETERS = {
    "ML-DSA-44": ParameterSizes(1312, 2560, 2420),
    "ML-DSA-65": ParameterSizes(1952, 4032, 3309),
    "ML-DSA-87": ParameterSizes(2592, 4896, 4627),
}

KeyPair = namedtuple(
    "KeyPair", "algorithm public_key secret_key public_bytes secret_bytes elapsed_ms")
SignatureResult = namedtuple(
    "SignatureResult", "algorithm signature signature_b64 signature_bytes elapsed_ms")
VerificationResult = namedtuple(
    "VerificationResult", "algorithm ok elapsed_ms public_bytes signature_bytes reason")
PublicKey = namedtuple("PublicKey", "algorithm key")
PrivateKey = namedtuple("PrivateKey", "algorithm key")

_BACKEND_MODULES = {
    "ML-DSA-44": "pqcrypto.sign.ml_dsa_44",
    "ML-DSA-65": "pqcrypto.sign.ml_dsa_65",
    "ML-DSA-87": "pqcrypto.sign.ml_dsa_87",
}
_BACKENDS = {}
_BACKEND_ERRORS = {}


class MlDsaUnavailableError(RuntimeError):
    """pqcrypto 未安装，或安装的版本没有对应的 ML-DSA 后端。"""


def refresh_backends():
    """重新探测 pqcrypto 后端；返回至少有一个 ML-DSA 参数集可用。"""
    _BACKENDS.clear()
    _BACKEND_ERRORS.clear()
    for algorithm, module_name in _BACKEND_MODULES.items():
        try:
            module = __import__(module_name, fromlist=["keygen", "sign", "verify"])
            for name in ("keygen", "sign", "verify"):
                getattr(module, name)
        except Exception as exc:            # noqa: BLE001 - 缺依赖时页面仍要能打开
            _BACKEND_ERRORS[algorithm] = str(exc) or type(exc).__name__
        else:
            _BACKENDS[algorithm] = module
    return bool(_BACKENDS)


def _check_algorithm(algorithm):
    if algorithm not in PARAMETERS:
        raise ValueError("不支持的 ML-DSA 参数集：%s；可选 %s"
                         % (algorithm, "、".join(ALGORITHMS)))
    return algorithm


def available(algorithm=DEFAULT_ALGORITHM):
    return algorithm in _BACKENDS


def dependency_error(algorithm=DEFAULT_ALGORITHM):
    """返回中文缺库提示；该参数集可用时返回空字符串。"""
    _check_algorithm(algorithm)
    if algorithm in _BACKENDS:
        return ""
    module_name = _BACKEND_MODULES[algorithm]
    reason = _BACKEND_ERRORS.get(algorithm, "")
    detail = "：%s" % reason if reason else ""
    return ("没有找到 pqcrypto 的 %s（%s）%s。这通常表示 pqcrypto 未安装或缺少该后端；"
            "请先执行 pip install pqcrypto，再重新打开本页。"
            % (algorithm, module_name, detail))


def _require_backend(algorithm):
    _check_algorithm(algorithm)
    backend = _BACKENDS.get(algorithm)
    if backend is None:
        raise MlDsaUnavailableError(dependency_error(algorithm))
    return backend


def _elapsed_ms(started):
    return (time.perf_counter() - started) * 1000.0


def keygen(algorithm=DEFAULT_ALGORITHM):
    """生成密钥对，返回原始公私钥、各自字节数和密钥生成耗时。"""
    _check_algorithm(algorithm)
    backend = _require_backend(algorithm)
    started = time.perf_counter()
    public_key, secret_key = backend.keygen()
    elapsed_ms = _elapsed_ms(started)
    return KeyPair(algorithm, public_key, secret_key,
                   len(public_key), len(secret_key), elapsed_ms)


def sign(secret_key, message, algorithm=DEFAULT_ALGORITHM):
    """对原始字节签名，返回原始签名字节、Base64 文本、长度与签名耗时。"""
    _check_algorithm(algorithm)
    backend = _require_backend(algorithm)
    expected = PARAMETERS[algorithm].secret_bytes
    if len(secret_key) != expected:
        raise ValueError("%s 私钥长度应为 %d 字节，实际 %d 字节"
                         % (algorithm, expected, len(secret_key)))
    if not isinstance(message, (bytes, bytearray, memoryview)):
        raise TypeError("待签名消息必须是字节")
    message = bytes(message)
    started = time.perf_counter()
    raw = backend.sign(secret_key, message)
    elapsed_ms = _elapsed_ms(started)
    signature = bytes(raw)
    return SignatureResult(
        algorithm, signature, base64.b64encode(signature).decode("ascii"),
        len(signature), elapsed_ms)


def verify(public_key, message, signature, algorithm=DEFAULT_ALGORITHM):
    """验签并把 pqcrypto 的异常转为 ok=False；成功时 pqcrypto 返回 None。"""
    _check_algorithm(algorithm)
    backend = _require_backend(algorithm)
    expected = PARAMETERS[algorithm]
    started = time.perf_counter()
    ok = False
    reason = ""
    if len(public_key) != expected.public_bytes:
        reason = "公钥长度应为 %d 字节，实际 %d 字节" % (
            expected.public_bytes, len(public_key))
    elif len(signature) != expected.signature_bytes:
        reason = "签名长度应为 %d 字节，实际 %d 字节" % (
            expected.signature_bytes, len(signature))
    else:
        try:
            returned = backend.verify(public_key, message, signature)
        except ValueError:
            reason = "签名、原文或公钥至少有一项不匹配"
        else:
            ok = returned is None
            if not ok:
                reason = "pqcrypto 验签返回了非预期的结果"
    return VerificationResult(
        algorithm, ok, _elapsed_ms(started), len(public_key), len(signature), reason)


def sign_text(text, secret_key, algorithm=DEFAULT_ALGORITHM):
    """按 UTF-8 编码签名文字，不裁剪换行或空白。"""
    if not isinstance(text, str):
        raise TypeError("待签名文字必须是 str")
    return sign(secret_key, text.encode("utf-8"), algorithm)


def verify_text(text, signature, public_key, algorithm=DEFAULT_ALGORITHM):
    if not isinstance(text, str):
        raise TypeError("待验证文字必须是 str")
    return verify(public_key, text.encode("utf-8"), signature, algorithm)


def sign_file(path, secret_key, algorithm=DEFAULT_ALGORITHM):
    """直接对文件的完整字节签名，不做摘要。"""
    with open(path, "rb") as stream:
        return sign(secret_key, stream.read(), algorithm)


def verify_file(path, signature, public_key, algorithm=DEFAULT_ALGORITHM):
    with open(path, "rb") as stream:
        return verify(public_key, stream.read(), signature, algorithm)


def signature_to_text(signature):
    return base64.b64encode(bytes(signature)).decode("ascii")


def signature_from_text(text):
    compact = "".join((text or "").split())
    if not compact:
        raise ValueError("数字签名是空的")
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("数字签名不是正确的 Base64") from exc
    if not raw:
        raise ValueError("数字签名是空的")
    return raw


def read_signature(path):
    try:
        with open(path, "r", encoding="ascii") as stream:
            text = stream.read()
    except UnicodeDecodeError as exc:
        raise ValueError("签名文件不是 ASCII Base64 文本，可能选错了文件") from exc
    return signature_from_text(text)


def save_signature(path, signature_b64):
    """把 Base64 签名写成无换行的 ASCII .sign 文件，内容与界面复制的一致。"""
    raw = signature_from_text(signature_b64)
    text = base64.b64encode(raw).decode("ascii")
    with open(path, "w", encoding="ascii", newline="") as stream:
        stream.write(text)
    return text


def _format_key(algorithm, raw_key, kind):
    _check_algorithm(algorithm)
    sizes = PARAMETERS[algorithm]
    expected = sizes.public_bytes if kind == "PUBLIC" else sizes.secret_bytes
    label = "公钥" if kind == "PUBLIC" else "私钥"
    if len(raw_key) != expected:
        raise ValueError("%s %s长度应为 %d 字节，实际 %d 字节"
                         % (algorithm, label, expected, len(raw_key)))
    body = base64.b64encode(bytes(raw_key)).decode("ascii")
    return "-----BEGIN %s %s KEY-----\n%s\n-----END %s %s KEY-----\n" % (
        algorithm, kind, "\n".join(textwrap.wrap(body, 64)), algorithm, kind)


def _decode_key(text, kind):
    label = "公钥" if kind == "PUBLIC" else "私钥"
    lines = (text or "").strip().splitlines()
    tail = " %s KEY-----" % kind
    if not lines:
        raise ValueError("%s文本是空的" % label)
    begin = lines[0].strip()
    end = lines[-1].strip()
    if len(lines) < 3 or not begin.startswith("-----BEGIN ") or not begin.endswith(tail):
        raise ValueError("这不是 ML-DSA %s文件（缺少 BEGIN %s KEY 标记）" % (label, kind))
    algorithm = begin[len("-----BEGIN "):-len(tail)]
    if algorithm not in PARAMETERS:
        raise ValueError("无法识别的 ML-DSA 参数集：%s" % algorithm)
    if end != "-----END %s %s KEY-----" % (algorithm, kind):
        raise ValueError("%s文件的 BEGIN 与 END 标记不一致" % label)
    body = "".join(line.strip() for line in lines[1:-1])
    if not body:
        raise ValueError("%s文件里没有 Base64 内容" % label)
    try:
        raw_key = base64.b64decode(body, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("%s文件里的内容不是正确的 Base64" % label) from exc
    sizes = PARAMETERS[algorithm]
    expected = sizes.public_bytes if kind == "PUBLIC" else sizes.secret_bytes
    if len(raw_key) != expected:
        raise ValueError("%s %s长度应为 %d 字节，实际 %d 字节"
                         % (algorithm, label, expected, len(raw_key)))
    return algorithm, raw_key


def format_public_key(algorithm, public_key):
    return _format_key(algorithm, public_key, "PUBLIC")


def format_private_key(algorithm, secret_key):
    return _format_key(algorithm, secret_key, "PRIVATE")


def decode_public_key(text):
    algorithm, raw_key = _decode_key(text, "PUBLIC")
    return PublicKey(algorithm, raw_key)


def decode_private_key(text):
    algorithm, raw_key = _decode_key(text, "PRIVATE")
    return PrivateKey(algorithm, raw_key)


def _read_key_text(path, label):
    try:
        with open(path, "r", encoding="ascii") as stream:
            return stream.read()
    except UnicodeDecodeError as exc:
        raise ValueError("%s文件不是 ASCII 文本，可能选错了文件" % label) from exc


def read_public_key(path):
    return decode_public_key(_read_key_text(path, "公钥"))


def read_private_key(path):
    return decode_private_key(_read_key_text(path, "私钥"))


def save_public_key(path, algorithm, public_key):
    text = format_public_key(algorithm, public_key)
    with open(path, "w", encoding="ascii", newline="\n") as stream:
        stream.write(text)


def save_private_key(path, algorithm, secret_key):
    text = format_private_key(algorithm, secret_key)
    with open(path, "w", encoding="ascii", newline="\n") as stream:
        stream.write(text)


def default_public_path(algorithm=DEFAULT_ALGORITHM):
    _check_algorithm(algorithm)
    return os.path.join(os.getcwd(), "keys", algorithm + "_public" + PUBLIC_SUFFIX)


def default_private_path(algorithm=DEFAULT_ALGORITHM):
    _check_algorithm(algorithm)
    return os.path.join(os.getcwd(), "keys", algorithm + "_private" + PRIVATE_SUFFIX)


refresh_backends()
