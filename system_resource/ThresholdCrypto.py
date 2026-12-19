# -*- coding: utf-8 -*-
"""secp256k1 门限 Schnorr 签名 / 门限解密（纯 Python，仅依赖标准库 + pycryptodome）。

三条教学简化（与契约一致）：
1. 密钥由可信发起方用 Feldman VSS 一次性生成，不是无中心 DKG；
2. nonce 由各参与方单轮随机生成后聚合，没有做 FROST 的两轮承诺；
3. 所有参与方在同一进程内模拟，份额文件里的私密标量是明文十六进制。

内部点运算一律走雅可比坐标，只在对外接口处转成仿射 (x, y) 整数元组。
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets

from Crypto.Cipher import AES

MIN_PARTIES = 2
MAX_PARTIES = 9

# secp256k1 曲线参数
P = 2 ** 256 - 2 ** 32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
G = (GX, GY)

SCHEME = 'schnorr-secp256k1'
CURVE_NAME = 'secp256k1'
SHARE_TYPE = 'tss-share'
SHARE_VERSION = 1

# 雅可比坐标下无穷远点用 Z == 0 表示
_INF = (0, 1, 0)


class ThresholdError(Exception):
    """门限模块的统一异常，消息均为可直接展示给用户的中文。"""


# ─────────────────────── 曲线点运算 ───────────────────────

def _to_jac(point):
    if point is None:
        return _INF
    return (point[0] % P, point[1] % P, 1)


def _from_jac(point):
    X, Y, Z = point
    if Z == 0:
        return None
    zinv = pow(Z, P - 2, P)
    zinv2 = zinv * zinv % P
    return (X * zinv2 % P, Y * zinv2 * zinv % P)


def _jac_double(point):
    X, Y, Z = point
    if Z == 0 or Y == 0:
        return _INF
    # a = 0：M = 3X²，S = 4XY²（dbl-2009-l）
    yy = Y * Y % P
    S = 4 * X * yy % P
    M = 3 * X * X % P
    X3 = (M * M - 2 * S) % P
    Y3 = (M * (S - X3) - 8 * yy * yy) % P
    Z3 = 2 * Y * Z % P
    return (X3, Y3, Z3)


def _jac_add(a, b):
    X1, Y1, Z1 = a
    X2, Y2, Z2 = b
    if Z1 == 0:
        return b
    if Z2 == 0:
        return a
    z1z1 = Z1 * Z1 % P
    z2z2 = Z2 * Z2 % P
    U1 = X1 * z2z2 % P
    U2 = X2 * z1z1 % P
    S1 = Y1 * Z2 * z2z2 % P
    S2 = Y2 * Z1 * z1z1 % P
    if U1 == U2:
        if S1 != S2:
            return _INF
        return _jac_double(a)
    H = (U2 - U1) % P
    R = (S2 - S1) % P
    H2 = H * H % P
    H3 = H * H2 % P
    U1H2 = U1 * H2 % P
    X3 = (R * R - H3 - 2 * U1H2) % P
    Y3 = (R * (U1H2 - X3) - S1 * H3) % P
    Z3 = H * Z1 % P * Z2 % P
    return (X3, Y3, Z3)


def _jac_add_affine(a, q):
    """混合加法：第二个点是仿射，省掉一次模乘与一次平方。"""
    if q is None:
        return a
    X1, Y1, Z1 = a
    x2, y2 = q
    if Z1 == 0:
        return (x2, y2, 1)
    z1z1 = Z1 * Z1 % P
    U2 = x2 * z1z1 % P
    S2 = y2 * Z1 * z1z1 % P
    H = (U2 - X1) % P
    R = (S2 - Y1) % P
    if H == 0:
        if R == 0:
            return _jac_double(a)
        return _INF
    H2 = H * H % P
    H3 = H * H2 % P
    X1H2 = X1 * H2 % P
    X3 = (R * R - H3 - 2 * X1H2) % P
    Y3 = (R * (X1H2 - X3) - Y1 * H3) % P
    Z3 = Z1 * H % P
    return (X3, Y3, Z3)


def _batch_affine(jac_points):
    """一次求逆把整张预计算表转成仿射，避免每个表项单独求逆。"""
    out = [None] * len(jac_points)
    live = [i for i, pt in enumerate(jac_points) if pt[2] != 0]
    if not live:
        return out
    zs = [jac_points[i][2] for i in live]
    prefix = [1] * (len(zs) + 1)
    for k, z in enumerate(zs):
        prefix[k + 1] = prefix[k] * z % P
    inv = pow(prefix[-1], P - 2, P)
    for k in range(len(zs) - 1, -1, -1):
        zinv = inv * prefix[k] % P
        inv = inv * zs[k] % P
        X, Y, _ = jac_points[live[k]]
        zinv2 = zinv * zinv % P
        out[live[k]] = (X * zinv2 % P, Y * zinv2 * zinv % P)
    return out


_WINDOW = 4


def _mul_jac(k, point):
    """k·point 的雅可比结果；4 位固定窗口 + 雅可比坐标。"""
    if point is None:
        return _INF
    k %= N
    if k == 0:
        return _INF
    px, py = point[0] % P, point[1] % P
    if k == 1:
        return (px, py, 1)

    # 小标量（如承诺展开时的 i^j）直接二进制展开，省掉建表与求逆
    if k < 16:
        acc = _INF
        for bit in bin(k)[2:]:
            acc = _jac_double(acc)
            if bit == '1':
                acc = _jac_add_affine(acc, (px, py))
        return acc

    base = (px, py, 1)
    table = [_INF] * 16
    table[1] = base
    for i in range(2, 16):
        table[i] = _jac_add(table[i - 1], base)
    table_aff = _batch_affine(table)

    acc = _INF
    windows = (k.bit_length() + _WINDOW - 1) // _WINDOW
    for w in range(windows - 1, -1, -1):
        if acc[2] != 0:
            for _ in range(_WINDOW):
                acc = _jac_double(acc)
        digit = (k >> (w * _WINDOW)) & 0xF
        if digit:
            acc = _jac_add_affine(acc, table_aff[digit])
    return acc


def point_mul(k, point=None):
    """k·point（point 默认 G），k=0 或无穷远点返回 None。"""
    if point is None:
        point = G
    if isinstance(k, bool) or not isinstance(k, int):
        raise ThresholdError('标量乘法要求整数标量')
    return _from_jac(_mul_jac(k, point))


def point_add(a, b):
    """两点相加，任一为 None 视作无穷远点；结果无穷远时返回 None。"""
    return _from_jac(_jac_add(_to_jac(a), _to_jac(b)))


def point_neg(a):
    if a is None:
        return None
    return (a[0] % P, (-a[1]) % P)


def compress_point(point):
    """33 字节压缩点，返回 66 字符小写十六进制。"""
    if point is None:
        raise ThresholdError('无穷远点没有压缩编码')
    x, y = point
    prefix = '02' if y % 2 == 0 else '03'
    return prefix + format(x, '064x')


def decompress_point(hex_text):
    text = _clean_hex(hex_text, '压缩点')
    if len(text) != 66:
        raise ThresholdError('压缩点必须是 66 个十六进制字符，当前为 %d 个' % len(text))
    prefix = text[:2]
    if prefix not in ('02', '03'):
        raise ThresholdError('压缩点前缀必须是 02 或 03，当前为 %s' % prefix)
    x = int(text[2:], 16)
    if x >= P:
        raise ThresholdError('压缩点的 x 坐标超出 secp256k1 范围')
    alpha = (pow(x, 3, P) + 7) % P
    y = pow(alpha, (P + 1) // 4, P)
    if y * y % P != alpha:
        raise ThresholdError('压缩点不在 secp256k1 曲线上')
    if (y & 1) != (1 if prefix == '03' else 0):
        y = P - y
    return (x, y)


def tagged_hash(tag, msg):
    """BIP340 风格标签哈希：sha256(sha256(tag) || sha256(tag) || msg)。"""
    if isinstance(tag, str):
        tag = tag.encode('utf-8')
    tag_digest = hashlib.sha256(tag).digest()
    return hashlib.sha256(tag_digest + tag_digest + msg).digest()


# ─────────────────────── 校验小工具 ───────────────────────

def _clean_hex(text, what='十六进制'):
    if not isinstance(text, str):
        raise ThresholdError('%s必须是十六进制字符串' % what)
    text = text.strip().lower()
    if not text:
        raise ThresholdError('%s不能为空' % what)
    if len(text) % 2:
        raise ThresholdError('%s长度必须是偶数个十六进制字符' % what)
    try:
        int(text, 16)
    except ValueError:
        raise ThresholdError('%s包含非十六进制字符' % what)
    return text


def _as_int(value, what):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ThresholdError('%s必须是整数' % what)
    return value


def _scalar_hex(value):
    return format(value % N, '064x')


def _require_scalar(hex_text, what):
    text = _clean_hex(hex_text, what)
    if len(text) != 64:
        raise ThresholdError('%s必须是 64 个十六进制字符，当前为 %d 个' % (what, len(text)))
    value = int(text, 16)
    if value >= N:
        raise ThresholdError('%s超出 secp256k1 曲线阶范围' % what)
    return value


# ─────────────────────── 份额结构 ───────────────────────

_SHARE_KEYS = ('version', 'type', 'curve', 't', 'n', 'index',
               'group_public_key', 'commitments', 'share')


def _validate_share(share):
    """把外部份额规整成内部结构；任何不合法都抛 ThresholdError。"""
    if not isinstance(share, dict):
        raise ThresholdError('份额必须是字典（JSON 对象）')
    for key in _SHARE_KEYS:
        if key not in share:
            raise ThresholdError('份额缺少字段：%s' % key)

    version = _as_int(share['version'], '份额版本号 version')
    if version != SHARE_VERSION:
        raise ThresholdError('不支持的份额版本号：%r' % (share['version'],))
    if share['type'] != SHARE_TYPE:
        raise ThresholdError('份额类型必须是 %s，当前为 %r' % (SHARE_TYPE, share['type']))
    if share['curve'] != CURVE_NAME:
        raise ThresholdError('份额曲线必须是 %s，当前为 %r' % (CURVE_NAME, share['curve']))
    if 'scheme' in share and share['scheme'] != SCHEME:
        raise ThresholdError('份额方案必须是 %s，当前为 %r' % (SCHEME, share['scheme']))

    t = _as_int(share['t'], '门限值 t')
    n = _as_int(share['n'], '参与方数量 n')
    if not MIN_PARTIES <= t <= MAX_PARTIES:
        raise ThresholdError('门限值 t 必须在 %d 到 %d 之间，当前为 %d' % (MIN_PARTIES, MAX_PARTIES, t))
    if not MIN_PARTIES <= n <= MAX_PARTIES:
        raise ThresholdError('参与方数量 n 必须在 %d 到 %d 之间，当前为 %d' % (MIN_PARTIES, MAX_PARTIES, n))
    if t > n:
        raise ThresholdError('门限值 t 不能大于参与方数量 n（t=%d，n=%d）' % (t, n))

    index = _as_int(share['index'], '参与方编号 index')
    if not 1 <= index <= n:
        raise ThresholdError('参与方编号 index 必须在 1 到 %d 之间，当前为 %d' % (n, index))

    pub = compress_point(decompress_point(share['group_public_key']))
    commitments = share['commitments']
    if not isinstance(commitments, list):
        raise ThresholdError('承诺 commitments 必须是列表')
    if len(commitments) != t:
        raise ThresholdError('承诺数量必须等于门限值 t（%d），当前为 %d' % (t, len(commitments)))
    normalized_commitments = [compress_point(decompress_point(item)) for item in commitments]
    if normalized_commitments[0] != pub:
        raise ThresholdError('组公钥与第 1 个承诺不一致，份额可能已被篡改')
    scalar = _require_scalar(share['share'], '份额标量 share')
    if scalar == 0:
        raise ThresholdError('份额标量不能为 0')

    label = share.get('label')
    if not isinstance(label, str) or not label.strip():
        label = '参与方 %d' % index

    return {
        'version': SHARE_VERSION,
        'type': SHARE_TYPE,
        'scheme': SCHEME,
        'curve': CURVE_NAME,
        't': t,
        'n': n,
        'index': index,
        'label': label,
        'group_public_key': pub,
        'commitments': normalized_commitments,
        'share': _scalar_hex(scalar),
    }


def share_to_json(share):
    return json.dumps(_validate_share(share), ensure_ascii=False, indent=2)


def share_from_json(text):
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode('utf-8')
        except UnicodeDecodeError:
            raise ThresholdError('份额文件不是合法的 UTF-8 文本')
    if not isinstance(text, str):
        raise ThresholdError('份额内容必须是文本')
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ThresholdError('份额文件不是合法的 JSON：%s' % exc)
    if not isinstance(data, dict):
        raise ThresholdError('份额文件的内容必须是 JSON 对象')
    return _validate_share(data)


def save_share(path, share):
    text = share_to_json(share)
    try:
        with open(path, 'w', encoding='utf-8', newline='\n') as fp:
            fp.write(text + '\n')
    except OSError as exc:
        raise ThresholdError('无法写入份额文件：%s' % exc)


def load_share(path):
    try:
        with open(path, 'r', encoding='utf-8') as fp:
            text = fp.read()
    except OSError as exc:
        raise ThresholdError('无法读取份额文件：%s' % exc)
    return share_from_json(text)


# ─────────────────────── 可信发起方密钥生成 ───────────────────────

def generate_dealer_key(t, n):
    """Feldman VSS：随机 a_0..a_{t-1}，s_i = f(i) mod N，承诺 C_j = a_j·G。"""
    t = _as_int(t, '门限值 t')
    n = _as_int(n, '参与方数量 n')
    if t < MIN_PARTIES:
        raise ThresholdError('门限值 t 至少为 %d，当前为 %d' % (MIN_PARTIES, t))
    if n < MIN_PARTIES:
        raise ThresholdError('参与方数量 n 至少为 %d，当前为 %d' % (MIN_PARTIES, n))
    if t > MAX_PARTIES:
        raise ThresholdError('门限值 t 不能超过 %d，当前为 %d' % (MAX_PARTIES, t))
    if n > MAX_PARTIES:
        raise ThresholdError('参与方数量 n 不能超过 %d，当前为 %d' % (MAX_PARTIES, n))
    if t > n:
        raise ThresholdError('门限值 t 不能大于参与方数量 n（t=%d，n=%d）' % (t, n))

    coeffs = [secrets.randbelow(N - 1) + 1 for _ in range(t)]
    commitments = [compress_point(point_mul(a)) for a in coeffs]
    group_public_key = commitments[0]

    shares = []
    for index in range(1, n + 1):
        value = 0
        power = 1
        for a in coeffs:
            value = (value + a * power) % N
            power = power * index % N
        shares.append({
            'version': SHARE_VERSION,
            'type': SHARE_TYPE,
            'scheme': SCHEME,
            'curve': CURVE_NAME,
            't': t,
            'n': n,
            'index': index,
            'label': '参与方 %d' % index,
            'group_public_key': group_public_key,
            'commitments': list(commitments),
            'share': _scalar_hex(value),
        })

    return {
        't': t,
        'n': n,
        'group_public_key': group_public_key,
        'commitments': list(commitments),
        'shares': shares,
    }


def _commitment_points(commitments):
    try:
        return [decompress_point(item) for item in commitments]
    except ThresholdError:
        raise
    except Exception as exc:
        raise ThresholdError('承诺解析失败：%s' % exc)


def _public_share(index, commitment_points):
    """由承诺算参与方的公钥份额 Y_i = Σ_j i^j·C_j（Horner 形式逐项累加）。"""
    acc = None
    power = 1
    for point in commitment_points:
        acc = point_add(acc, point_mul(power, point))
        power = power * index % N
    return acc


def verify_share(share):
    """s_i·G == Σ_j (i^j · C_j)。结构非法或份额被篡改都返回 False。"""
    try:
        checked = _validate_share(share)
        points = _commitment_points(checked['commitments'])
        expected = _public_share(checked['index'], points)
        actual = point_mul(int(checked['share'], 16))
        return expected is not None and actual is not None and expected == actual
    except Exception:
        return False


# ─────────────────────── 门限签名 ───────────────────────

def _lagrange_coefficients(indices):
    """x=0 处的拉格朗日系数：λ_i = Π_{j≠i} j/(j-i) mod N。"""
    result = []
    for i in indices:
        num = 1
        den = 1
        for j in indices:
            if i == j:
                continue
            num = num * j % N
            den = den * (j - i) % N
        result.append(num * pow(den, N - 2, N) % N)
    return result


def _challenge(r_hex, pub_hex, message):
    """e = H(R || Y || m)，R、Y 用压缩点字节；结果对 N 取模作为标量。"""
    digest = hashlib.sha256(bytes.fromhex(r_hex) + bytes.fromhex(pub_hex) + message).digest()
    return int.from_bytes(digest, 'big') % N


def _unique_shares(shares):
    """按 index 去重，重复份额（同一参与方交了两次）不能算两个人。"""
    seen = set()
    unique = []
    for item in shares:
        if item['index'] in seen:
            continue
        seen.add(item['index'])
        unique.append(item)
    return unique


def threshold_sign(message, shares):
    """t-of-n 门限 Schnorr 签名；失败时返回 {"ok": False, "error": 中文原因}。"""
    if not isinstance(message, (bytes, bytearray)):
        return {'ok': False, 'error': '待签名消息必须是字节串'}
    message = bytes(message)
    if not isinstance(shares, (list, tuple)) or not shares:
        return {'ok': False, 'error': '至少需要 %d 个份额，当前只有 0 个' % MIN_PARTIES}

    try:
        checked = [_validate_share(item) for item in shares]
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': '份额格式错误：%s' % exc}

    t = checked[0]['t']
    pub = checked[0]['group_public_key']
    for item in checked[1:]:
        if item['t'] != t:
            return {'ok': False, 'error': '份额的门限值 t 不一致（%d 与 %d）' % (t, item['t'])}
        if item['group_public_key'] != pub:
            return {'ok': False, 'error': '份额不属于同一个组：组公钥不一致'}

    unique = _unique_shares(checked)
    if len(unique) < t:
        return {'ok': False, 'error': '至少需要 %d 个份额，当前只有 %d 个' % (t, len(unique))}

    indices = [item['index'] for item in unique]
    lambdas = _lagrange_coefficients(indices)
    try:
        commit_points = _commitment_points(unique[0]['commitments'])
        group_point = decompress_point(pub)
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}

    # 聚合 nonce：R = Σ R_i。万一 R 落到无穷远点就整轮重来（概率可忽略，但不留边界情况）。
    r_point = None
    nonces = []
    r_parts = []
    for _ in range(32):
        nonces = [secrets.randbelow(N - 1) + 1 for _ in unique]
        r_parts = [point_mul(k) for k in nonces]
        r_point = None
        for part in r_parts:
            r_point = point_add(r_point, part)
        if r_point is not None:
            break
    if r_point is None:
        return {'ok': False, 'error': '生成随机 nonce 失败，请重试'}

    r_hex = compress_point(r_point)
    e = _challenge(r_hex, pub, message)

    partials = []
    z_total = 0
    for item, lam, k, r_part in zip(unique, lambdas, nonces, r_parts):
        s_int = int(item['share'], 16)
        z_i = (k + e * lam % N * s_int) % N
        # 用该参与方自己的承诺展开出 Y_i，再校验 z_i·G == R_i + e·λ_i·Y_i
        y_i = _public_share(item['index'], commit_points)
        expected = point_add(r_part, point_mul(e * lam % N, y_i)) if y_i is not None else None
        actual = point_mul(z_i)
        if expected is None or actual is None or expected != actual:
            return {'ok': False, 'error': '参与方 %d 的部分签名校验失败' % item['index']}
        partials.append({
            'index': item['index'],
            'lambda': _scalar_hex(lam),
            'z': _scalar_hex(z_i),
            'valid': True,
        })
        z_total = (z_total + z_i) % N

    z_hex = _scalar_hex(z_total)
    if not verify_signature(pub, message, r_hex, z_hex):
        return {'ok': False, 'error': '聚合签名验证失败，请检查份额是否完整'}

    return {
        'ok': True,
        't': t,
        'group_public_key': pub,
        'e': _scalar_hex(e),
        'r': r_hex,
        'z': z_hex,
        'signature': r_hex + z_hex,
        'partials': partials,
        'verified': True,
    }


def verify_signature(group_public_key, message, r, z):
    """独立验签：z·G == R + e·Y，任何解析失败都返回 False。"""
    try:
        if not isinstance(message, (bytes, bytearray)):
            return False
        y_point = decompress_point(group_public_key)
        r_point = decompress_point(r)
        z_int = _require_scalar(z, '签名标量 z')
        pub_hex = compress_point(y_point)
        e = _challenge(compress_point(r_point), pub_hex, bytes(message))
        left = point_mul(z_int)
        right = point_add(r_point, point_mul(e, y_point))
        return left is not None and right is not None and left == right
    except Exception:
        return False


# ─────────────────────── 门限解密（KEM/DEM） ───────────────────────

def _kem_key(u_hex, p_hex):
    return hashlib.sha256(b'tss-kem' + bytes.fromhex(u_hex) + bytes.fromhex(p_hex)).digest()


def threshold_encrypt(group_public_key, plaintext, aad=None):
    """KEM：u = r·G，P = r·Y，key = sha256("tss-kem" || u || compress(P))；DEM：AES-GCM。

    aad 给定时作为 AES-GCM 的附加认证数据，用于把文件头参数绑进认证标签。
    """
    if not isinstance(plaintext, (bytes, bytearray)):
        return {'ok': False, 'error': '明文必须是字节串'}
    try:
        y_point = decompress_point(group_public_key)
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    plaintext = bytes(plaintext)

    r = secrets.randbelow(N - 1) + 1
    u_point = point_mul(r)
    shared_point = point_mul(r, y_point)
    if u_point is None or shared_point is None:
        return {'ok': False, 'error': '生成随机数失败，请重试'}
    u_hex = compress_point(u_point)
    key = _kem_key(u_hex, compress_point(shared_point))

    nonce = os.urandom(12)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    if aad:
        cipher.update(bytes(aad))
    ciphertext, tag = cipher.encrypt_and_digest(plaintext)
    return {
        'ok': True,
        'u': u_hex,
        'nonce': nonce.hex(),
        'ciphertext': ciphertext.hex(),
        'tag': tag.hex(),
    }


def threshold_decrypt(package, shares, aad=None):
    """每个参与方算 D_i = s_i·u，按 λ_i 聚合出 P，再用同一 key 解 GCM。"""
    if not isinstance(package, dict):
        return {'ok': False, 'error': '密文包必须是字典（JSON 对象）'}
    for key in ('u', 'nonce', 'ciphertext', 'tag'):
        if key not in package:
            return {'ok': False, 'error': '密文包缺少字段：%s' % key}

    try:
        u_hex = compress_point(decompress_point(package['u']))
        nonce = bytes.fromhex(_clean_hex(package['nonce'], 'nonce'))
        tag = bytes.fromhex(_clean_hex(package['tag'], '认证标签'))
        raw_ct = package['ciphertext']
        if isinstance(raw_ct, str) and not raw_ct.strip():
            ciphertext = b''
        else:
            ciphertext = bytes.fromhex(_clean_hex(raw_ct, '密文'))
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    if len(nonce) != 12:
        return {'ok': False, 'error': 'nonce 必须是 12 字节（24 个十六进制字符）'}
    if len(tag) != 16:
        return {'ok': False, 'error': '认证标签必须是 16 字节（32 个十六进制字符）'}

    if not isinstance(shares, (list, tuple)) or not shares:
        return {'ok': False, 'error': '至少需要 %d 个份额，当前只有 0 个' % MIN_PARTIES}
    try:
        checked = [_validate_share(item) for item in shares]
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': '份额格式错误：%s' % exc}

    t = checked[0]['t']
    pub = checked[0]['group_public_key']
    for item in checked[1:]:
        if item['t'] != t:
            return {'ok': False, 'error': '份额的门限值 t 不一致（%d 与 %d）' % (t, item['t'])}
        if item['group_public_key'] != pub:
            return {'ok': False, 'error': '份额不属于同一个组：组公钥不一致'}

    unique = _unique_shares(checked)
    if len(unique) < t:
        return {'ok': False, 'error': '至少需要 %d 个份额，当前只有 %d 个' % (t, len(unique))}

    try:
        u_point = decompress_point(u_hex)
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}

    indices = [item['index'] for item in unique]
    lambdas = _lagrange_coefficients(indices)
    partials = []
    shared_point = None
    for item, lam in zip(unique, lambdas):
        d_i = point_mul(int(item['share'], 16), u_point)
        if d_i is None:
            return {'ok': False, 'error': '参与方 %d 的解密份额为无穷远点' % item['index']}
        partials.append({'index': item['index'], 'value': compress_point(d_i)})
        shared_point = point_add(shared_point, point_mul(lam, d_i))
    if shared_point is None:
        return {'ok': False, 'error': '解密份额聚合失败：结果为无穷远点'}

    key = _kem_key(u_hex, compress_point(shared_point))
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    if aad:
        cipher.update(bytes(aad))
    try:
        plaintext = cipher.decrypt_and_verify(ciphertext, tag)
    except ValueError:
        return {'ok': False, 'error': '解密失败：AES-GCM 校验不通过，密文可能被篡改或份额不属于该组'}

    return {'ok': True, 'plaintext': plaintext, 'partials': partials}


# ─────────────────────── 文件数据分包（按块加解密） ───────────────────────

FILE_TYPE = 'tss-file'
FILE_VERSION = 1
DEFAULT_CHUNK_SIZE = 1024 * 1024

_CHUNK_KEYS = ('u', 'nonce', 'ciphertext', 'tag')


def encrypt_data(group_public_key, data, chunk_size=None):
    """把字节流按 chunk_size 切块逐块门限加密，返回 tss-file 数据包。

    每块独立走 threshold_encrypt（独立 u 与 nonce），篡改只影响对应块；
    解密侧也能在动手前按块核对密文长度，块数或大小不符直接拒绝。
    """
    if not isinstance(data, (bytes, bytearray)):
        return {'ok': False, 'error': '待加密数据必须是字节串'}
    try:
        pub = compress_point(decompress_point(group_public_key))
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': '组公钥解析失败：%s' % exc}
    if chunk_size is None:
        chunk_size = DEFAULT_CHUNK_SIZE
    try:
        chunk_size = _as_int(chunk_size, '分块大小 chunk_size')
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    if chunk_size <= 0:
        return {'ok': False, 'error': '分块大小必须大于 0'}

    data = bytes(data)
    chunks = []
    for start in range(0, len(data), chunk_size):
        piece = data[start:start + chunk_size]
        try:
            encrypted = threshold_encrypt(pub, piece)
        except Exception as exc:
            return {'ok': False, 'error': '第 %d 块加密失败：%s' % (len(chunks) + 1, exc)}
        if not encrypted.get('ok'):
            return {'ok': False, 'error': '第 %d 块加密失败：%s'
                    % (len(chunks) + 1, encrypted.get('error', '未知原因'))}
        chunks.append({key: encrypted[key] for key in _CHUNK_KEYS})

    return {
        'ok': True,
        'version': FILE_VERSION,
        'type': FILE_TYPE,
        'curve': CURVE_NAME,
        'group_public_key': pub,
        'size': len(data),
        'chunk_size': chunk_size,
        'chunks': chunks,
    }


def _check_file_package(package):
    """只做结构校验，返回规整后的字段；任何不合法都抛 ThresholdError。"""
    if not isinstance(package, dict):
        raise ThresholdError('数据包必须是字典（JSON 对象）')
    version = _as_int(package.get('version'), '数据包版本号 version')
    if version != FILE_VERSION:
        raise ThresholdError('不支持的数据包版本号：%r' % (package.get('version'),))
    if package.get('type') != FILE_TYPE:
        raise ThresholdError('数据包类型必须是 %s，当前为 %r' % (FILE_TYPE, package.get('type')))
    if package.get('curve') != CURVE_NAME:
        raise ThresholdError('数据包曲线必须是 %s，当前为 %r' % (CURVE_NAME, package.get('curve')))

    try:
        pub = compress_point(decompress_point(package.get('group_public_key')))
    except ThresholdError as exc:
        raise ThresholdError('数据包的组公钥不合法：%s' % exc)

    chunk_size = _as_int(package.get('chunk_size'), '数据包分块大小 chunk_size')
    if chunk_size <= 0:
        raise ThresholdError('数据包的分块大小必须大于 0')
    size = _as_int(package.get('size'), '数据包原始大小 size')
    if size < 0:
        raise ThresholdError('数据包的原始大小不能为负数')

    chunks = package.get('chunks')
    if not isinstance(chunks, list):
        raise ThresholdError('数据包的 chunks 必须是列表')
    expected = (size + chunk_size - 1) // chunk_size
    if len(chunks) != expected:
        raise ThresholdError('数据块数量不符：按 %d 字节、每块 %d 字节应有 %d 块，实际 %d 块'
                             % (size, chunk_size, expected, len(chunks)))
    for index, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            raise ThresholdError('第 %d 块不是字典（JSON 对象）' % (index + 1))
        for key in _CHUNK_KEYS:
            if key not in chunk:
                raise ThresholdError('第 %d 块缺少字段：%s' % (index + 1, key))
        raw = chunk['ciphertext']
        cipher_length = len(bytes.fromhex(_clean_hex(raw, '第 %d 块密文' % (index + 1))))
        want = min(chunk_size, size - index * chunk_size)
        if cipher_length != want:
            raise ThresholdError('第 %d 块大小不符：应为 %d 字节，实际 %d 字节'
                                 % (index + 1, want, cipher_length))
        nonce = bytes.fromhex(_clean_hex(chunk['nonce'], '第 %d 块 nonce' % (index + 1)))
        if len(nonce) != 12:
            raise ThresholdError('第 %d 块的 nonce 必须是 12 字节（24 个十六进制字符）' % (index + 1))
        tag = bytes.fromhex(_clean_hex(chunk['tag'], '第 %d 块认证标签' % (index + 1)))
        if len(tag) != 16:
            raise ThresholdError('第 %d 块的认证标签必须是 16 字节（32 个十六进制字符）' % (index + 1))

    return {'group_public_key': pub, 'size': size, 'chunk_size': chunk_size, 'chunks': chunks}


def decrypt_data(package, shares):
    """校验 tss-file 结构后逐块门限解密并拼接；任一环失败都返回中文错误。"""
    try:
        checked_package = _check_file_package(package)
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': '数据包格式错误：%s' % exc}

    if not checked_package['chunks']:
        return {'ok': True, 'data': b''}

    if not isinstance(shares, (list, tuple)) or not shares:
        return {'ok': False, 'error': '至少需要 %d 个份额，当前只有 0 个' % MIN_PARTIES}
    try:
        checked_shares = [_validate_share(item) for item in shares]
    except ThresholdError as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': '份额格式错误：%s' % exc}

    pub = checked_package['group_public_key']
    outsiders = [item['index'] for item in checked_shares if item['group_public_key'] != pub]
    if outsiders:
        return {'ok': False, 'error': '份额 %s 不属于数据包所在的组（组公钥不一致）'
                % '、'.join(str(index) for index in sorted(set(outsiders)))}

    pieces = []
    for index, chunk in enumerate(checked_package['chunks']):
        try:
            result = threshold_decrypt(chunk, shares)
        except Exception as exc:
            return {'ok': False, 'error': '第 %d 块解密失败：%s' % (index + 1, exc)}
        if not result.get('ok'):
            return {'ok': False, 'error': '第 %d 块解密失败：%s'
                    % (index + 1, result.get('error', '未知原因'))}
        pieces.append(result['plaintext'])

    data = b''.join(pieces)
    if len(data) != checked_package['size']:
        return {'ok': False, 'error': '解密结果长度与记录的大小不一致（应有 %d 字节，实际 %d 字节）'
                % (checked_package['size'], len(data))}
    return {'ok': True, 'data': data}
