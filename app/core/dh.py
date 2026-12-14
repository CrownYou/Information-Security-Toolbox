# -*- coding: utf-8 -*-
"""DH 密钥交换的纯逻辑：参数生成、交换信息、会话密钥派生。不 import Qt。

参数和格式与原 Tkinter 版一致：
  强度 弱 / 中 / 强 对应 512 / 1024 / 1536 位的素数域，生成元固定为 2；
  发起方发出 {'p': ..., 'g': ..., 'y1': ...}，参与方回复 {'y2': ...}；
  双方各自 exchange 出共享秘密，再用 HKDF-SHA256（info=b"handshake data"）派生
  30 字节，Base64 之后就是界面上的会话密钥文本，两边算出来必然相同。
原版用 eval 读对方发来的信息，这里改成 ast.literal_eval，只接受字面量。
"""
import ast
import base64
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import dh as _dh
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

STRENGTHS = ("弱", "中", "强")
KEY_SIZES = {"弱": 512, "中": 1024, "强": 1536}
KEY_LENGTH = 30
HKDF_INFO = b"handshake data"


@dataclass(frozen=True)
class InitiatorInfo:
    """发起方发来的参数与临时公钥。"""

    p: int
    g: int
    y: int


@dataclass(frozen=True)
class KeyPair:
    """本方在某一组参数上的临时密钥对。"""

    p: int
    g: int
    y: int
    private: object = field(repr=False)


def generate_keypair(strength="中"):
    """按强度生成新参数和本方私钥；弱约 0.2 秒，强要几秒。"""
    size = KEY_SIZES.get(strength)
    if size is None:
        raise ValueError("参数强度只能是：%s" % "、".join(STRENGTHS))
    return _keypair(_dh.generate_parameters(generator=2, key_size=size))


def join_keypair(info):
    """用发起方给的参数生成本方的临时密钥对。"""
    return _keypair(_dh.DHParameterNumbers(info.p, info.g).parameters())


def _keypair(parameters):
    numbers = parameters.parameter_numbers()
    private = parameters.generate_private_key()
    return KeyPair(numbers.p, numbers.g, private.public_key().public_numbers().y, private)


def initiator_info(keypair):
    """发起方要发给对方的文本，和原版 str(dict) 的写法一样。"""
    return repr({"p": keypair.p, "g": keypair.g, "y1": keypair.y})


def participant_info(y):
    """参与方回复的文本。"""
    return repr({"y2": int(y)})


def parse_initiator_info(text):
    info = _literal_dict(text, "会话发起人的信息")
    return InitiatorInfo(_positive_int(info, "p"), _positive_int(info, "g"),
                         _positive_int(info, "y1"))


def parse_participant_info(text):
    info = _literal_dict(text, "会话参与人的回复")
    return _positive_int(info, "y2")


def derive_key(keypair, peer_y):
    """用本方私钥和对方公钥派生会话密钥，返回 Base64 文本。"""
    try:
        peer = _dh.DHPublicNumbers(int(peer_y), _dh.DHParameterNumbers(keypair.p, keypair.g)).public_key()
    except (TypeError, ValueError) as exc:
        raise ValueError("对方公钥和这组参数配不起来，请确认双方交换的是同一份信息") from exc
    shared = keypair.private.exchange(peer)
    derived = HKDF(algorithm=hashes.SHA256(), length=KEY_LENGTH, salt=None,
                   info=HKDF_INFO).derive(shared)
    return base64.b64encode(derived).decode("ascii")


def _literal_dict(text, what):
    try:
        value = ast.literal_eval((text or "").strip())
    except (SyntaxError, ValueError) as exc:
        raise ValueError("%s格式不正确，应该形如 {'p': 1, 'g': 2, 'y1': 3}" % what) from exc
    if not isinstance(value, dict):
        raise ValueError("%s格式不正确，应该是一个字典" % what)
    return value


def _positive_int(info, key):
    value = info.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError("交换信息里缺少正整数 %r" % key)
    return value
