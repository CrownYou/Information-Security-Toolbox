# -*- coding: utf-8 -*-
"""Reed-Solomon 纠错码的纯逻辑：GF(256) 编解码、文字与文件两种封装。不 import Qt。

参数与原版 ToolBox.py 使用的 reedsolo.RSCodec 一致：GF(2^8)、本原多项式 0x11d、
生成元 2、fcr = 0。编码结果是系统码，原信息在前、nsym 字节校验码在后，
所以生成的文件与原版可以互相纠错。

文字版：整段文字按 utf-8 / gbk / base64 取字节，编码后整体做 base64。
文件版：按 64 字节分块，所有校验码依次追加到文件末尾，格式为
    原文, block1 的校验码, block2 的校验码, ...
没有损坏的文件不用先去掉校验码就能直接打开。文件名里的 a x b 表示
a 个数据块、每块 b 字节校验码。
"""
import base64
import binascii
import math
import os
import re
import tempfile
from collections import namedtuple

FIELD_SIZE = 256
MAX_CODEWORD = 255
PRIMITIVE = 0x11D
GENERATOR = 2
FIRST_ROOT = 0
FILE_BLOCK_SIZE = 64
FILE_MAX_PARITY = MAX_CODEWORD - FILE_BLOCK_SIZE
ENCODINGS = ("utf-8", "gbk", "base64")

FileReport = namedtuple("FileReport", "output blocks nsym data_bytes parity_bytes")
RepairReport = namedtuple("RepairReport", "output ok blocks failed")


class ReedSolomonError(ValueError):
    """纠错码长度不对或错误太多。继承 ValueError，页面可以统一按输入错误提示。"""


# ───────────── GF(256) 运算 ─────────────

_EXP = bytearray(512)
_LOG = bytearray(256)
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= PRIMITIVE
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]
del _x, _i


def _mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _div(a, b):
    if b == 0:
        raise ZeroDivisionError("GF(256) 除以零")
    if a == 0:
        return 0
    return _EXP[(_LOG[a] + 255 - _LOG[b]) % 255]


def _pow(a, power):
    if a == 0:
        return 0
    exponent = ((_LOG[a] * power) % 255 + 255) % 255
    return _EXP[exponent]


def _inverse(a):
    if a == 0:
        raise ZeroDivisionError("GF(256) 的零没有逆元")
    return _EXP[255 - _LOG[a]]


def _poly_eval(poly, x):
    value = poly[0]
    for coefficient in poly[1:]:
        value = _mul(value, x) ^ coefficient
    return value


def _poly_scale(poly, scalar):
    return [_mul(coefficient, scalar) for coefficient in poly]


def _poly_add(left, right):
    """系数高次在前；长度不同时右对齐（常数项对齐），与原库一致。"""
    length = max(len(left), len(right))
    result = [0] * length
    left_offset = length - len(left)
    right_offset = length - len(right)
    for i in range(length):
        a = left[i - left_offset] if i >= left_offset else 0
        b = right[i - right_offset] if i >= right_offset else 0
        result[i] = a ^ b
    return result


def _poly_mul(left, right):
    result = [0] * (len(left) + len(right) - 1)
    for i, a in enumerate(left):
        if a == 0:
            continue
        for j, b in enumerate(right):
            if b:
                result[i + j] ^= _mul(a, b)
    return result


def _poly_div(dividend, divisor):
    """返回余数，商不需要。"""
    output = list(dividend)
    for i in range(len(dividend) - (len(divisor) - 1)):
        coefficient = output[i]
        if coefficient == 0:
            continue
        for j in range(1, len(divisor)):
            output[i + j] ^= _mul(divisor[j], coefficient)
    separator = len(dividend) - (len(divisor) - 1)
    return output[separator:]


def _build_generator(nsym):
    generator = [1]
    for i in range(nsym):
        generator = _poly_mul(generator, [1, _EXP[i + FIRST_ROOT]])
    return generator


class ReedSolomon:
    """等价于 reedsolo.RSCodec(nsym)，但只保留本项目用到的编码与解码。"""

    def __init__(self, nsym):
        try:
            nsym = int(nsym)
        except (TypeError, ValueError) as exc:
            raise ReedSolomonError("纠错码长度应为正整数") from exc
        if nsym <= 0 or nsym >= FIELD_SIZE:
            raise ReedSolomonError("纠错码长度必须在 1~254 字节之间")
        self.nsym = nsym
        self.max_message = MAX_CODEWORD - nsym
        self._generator = _build_generator(nsym)

    def encode(self, data):
        data = bytes(data)
        if not data:
            return b""
        output = bytearray()
        for offset in range(0, len(data), self.max_message):
            output += self.encode_block(data[offset:offset + self.max_message])
        return bytes(output)

    def encode_block(self, message):
        message = bytes(message)
        if len(message) + self.nsym > MAX_CODEWORD:
            raise ReedSolomonError("消息过长，单个 RS 码字不能超过 255 字节")
        output = bytearray(message) + bytearray(self.nsym)
        for i in range(len(message)):
            coefficient = output[i]       # 合成除法要读上一步更新过的值
            if coefficient == 0:
                continue
            log_coefficient = _LOG[coefficient]
            for j in range(1, len(self._generator)):
                factor = self._generator[j]
                if factor:
                    output[i + j] ^= _EXP[log_coefficient + _LOG[factor]]
        # 多项式除法会把后面的信息字节也异或掉，系统码要恢复前面的原文
        output[:len(message)] = message
        return bytes(output)

    def decode(self, codeword):
        codeword = bytes(codeword)
        if len(codeword) <= self.nsym:
            raise ReedSolomonError("码字长度太短，至少要比纠错码多 1 个字节")
        output = bytearray()
        for offset in range(0, len(codeword), MAX_CODEWORD):
            output += self.decode_block(codeword[offset:offset + MAX_CODEWORD])
        return bytes(output)

    def decode_block(self, codeword):
        """纠正一个不超过 255 字节的码字，返回去掉校验码的原信息。"""
        codeword = bytes(codeword)
        if len(codeword) > MAX_CODEWORD:
            raise ReedSolomonError("码字长度不能超过 255 字节")
        if len(codeword) <= self.nsym:
            raise ReedSolomonError("码字长度太短，至少要比纠错码多 1 个字节")

        message = bytearray(codeword)
        syndromes = self._syndromes(message)
        if not any(syndromes[1:]):
            return bytes(message[:-self.nsym])

        err_locator = self._find_error_locator(syndromes)
        error_positions = self._find_errors(err_locator[::-1], len(message))
        corrected = self._correct_errata(message, syndromes, error_positions)
        if any(self._syndromes(corrected)[1:]):
            raise ReedSolomonError("错误过多，无法纠错")
        return bytes(corrected[:-self.nsym])

    def _syndromes(self, message):
        syndromes = [0] * (self.nsym + 1)
        for i in range(self.nsym):
            syndromes[i + 1] = _poly_eval(message, _EXP[i + FIRST_ROOT])
        return syndromes

    def _find_error_locator(self, syndromes):
        err_locator = [1]
        old_locator = [1]
        shift = len(syndromes) - self.nsym

        for i in range(self.nsym):
            k = i + shift
            delta = syndromes[k]
            for j in range(1, len(err_locator)):
                delta ^= _mul(err_locator[-(j + 1)], syndromes[k - j])

            old_locator = old_locator + [0]
            if delta:
                if len(old_locator) > len(err_locator):
                    new_locator = _poly_scale(old_locator, delta)
                    old_locator = _poly_scale(err_locator, _inverse(delta))
                    err_locator = new_locator
                err_locator = _poly_add(err_locator, _poly_scale(old_locator, delta))

        while err_locator and err_locator[0] == 0:
            err_locator.pop(0)
        errors = len(err_locator) - 1
        if errors * 2 > self.nsym:
            raise ReedSolomonError("错误过多，无法纠错")
        return err_locator

    @staticmethod
    def _find_errors(err_locator, message_length):
        positions = []
        for i in range(message_length):
            if _poly_eval(err_locator, _EXP[i]) == 0:
                positions.append(message_length - 1 - i)
        if len(positions) != len(err_locator) - 1:
            raise ReedSolomonError("错误定位失败")
        return positions

    def _correct_errata(self, message, syndromes, error_positions):
        coefficient_positions = [len(message) - 1 - position for position in error_positions]
        err_locator = self._find_errata_locator(coefficient_positions)
        err_evaluator = self._find_error_evaluator(
            syndromes[::-1], err_locator, len(err_locator) - 1)[::-1]

        x_values = []
        for position in coefficient_positions:
            x_values.append(_pow(GENERATOR, -(255 - position)))

        corrections = bytearray(len(message))
        for i, x_value in enumerate(x_values):
            x_inverse = _inverse(x_value)
            err_locator_prime = 1
            for j, other in enumerate(x_values):
                if j != i:
                    err_locator_prime = _mul(err_locator_prime, 1 ^ _mul(x_inverse, other))
            if err_locator_prime == 0:
                raise ReedSolomonError("错误定位多项式求值失败")
            magnitude = _poly_eval(err_evaluator[::-1], x_inverse)
            magnitude = _mul(_pow(x_value, 1 - FIRST_ROOT), magnitude)
            corrections[error_positions[i]] = _div(magnitude, err_locator_prime)

        return bytearray(a ^ b for a, b in zip(message, corrections))

    @staticmethod
    def _find_errata_locator(coefficient_positions):
        err_locator = [1]
        for position in coefficient_positions:
            err_locator = _poly_mul(err_locator, _poly_add([1], [_EXP[position], 0]))
        return err_locator

    @staticmethod
    def _find_error_evaluator(syndromes, err_locator, nsym):
        product = _poly_mul(syndromes, err_locator)
        divisor = [1] + [0] * (nsym + 1)
        return _poly_div(product, divisor)


def encode(data, nsym):
    return ReedSolomon(nsym).encode(data)


def decode(data, nsym):
    return ReedSolomon(nsym).decode(data)


# 和原版 reedsolo 的类名保持一致，方便对照源码或写一次性脚本。
RSCodec = ReedSolomon


# ───────────── 纠错比例与长度 ─────────────

def round_to_even(number):
    """原版 Tools.round_to_even：下取整是偶数就用它，否则上取整是偶数就用它，都不是返回 None。"""
    lower = math.floor(number)
    if lower % 2 == 0:
        return lower
    upper = math.ceil(number)
    if upper % 2 == 0:
        return upper
    return None


def length_for_text(info_length, percent):
    """文字版：rs_length = round_to_even(信息字节数 x 比例 x 0.02)。"""
    return round_to_even(info_length * percent * 0.02)


def length_for_file(percent):
    """文件版：rs_length = round_to_even(64 x 比例 x 0.02)。"""
    return round_to_even(FILE_BLOCK_SIZE * percent * 0.02)


def _text_nsym(info_length, percent):
    nsym = length_for_text(info_length, percent)
    if nsym is None or nsym <= 0 or nsym >= FIELD_SIZE:
        raise ReedSolomonError("纠错码字数过多，请降低纠错比例，或减少原信息大小")
    return nsym


def _file_nsym(percent):
    nsym = length_for_file(percent)
    if nsym is None or nsym <= 0:
        raise ReedSolomonError("纠错比例太小，算出的纠错码长度为 0，请调大比例")
    if nsym > FILE_MAX_PARITY:
        raise ReedSolomonError(
            "纠错码最多 %d 字节（64 字节数据块加纠错码不能超过 255 字节），请降低比例"
            % FILE_MAX_PARITY)
    return nsym


def text_to_bytes(text, encoding="utf-8"):
    if encoding not in ENCODINGS:
        raise ReedSolomonError("不支持的编码：%s" % encoding)
    if encoding == "base64":
        compact = "".join((text or "").split())
        try:
            return base64.b64decode(compact, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ReedSolomonError("输入的不是正确的 base64 编码") from exc
    try:
        return (text or "").encode(encoding)
    except UnicodeEncodeError as exc:
        raise ReedSolomonError("这段文字包含 %s 无法表示的字符" % encoding) from exc


def bytes_to_text(data, encoding="utf-8"):
    if encoding not in ENCODINGS:
        raise ReedSolomonError("不支持的编码：%s" % encoding)
    if encoding == "base64":
        return base64.b64encode(bytes(data)).decode("ascii")
    try:
        return bytes(data).decode(encoding)
    except UnicodeDecodeError as exc:
        raise ReedSolomonError("纠错后的字节不是有效的 %s 文字" % encoding) from exc


def encode_text(text, encoding="utf-8", percent=10):
    """给文字加纠错码，返回 (base64 文本, 纠错码字节数)。"""
    data = text_to_bytes((text or "").rstrip("\n"), encoding)
    if not data:
        raise ReedSolomonError("请先输入要加纠错码的文字")
    nsym = _text_nsym(len(data), percent)
    return base64.b64encode(encode(data, nsym)).decode("ascii"), nsym


def decode_text(encoded, encoding="utf-8", nsym=10):
    """纠正并去掉文字里的纠错码，返回解码后的文字。"""
    try:
        nsym = int(nsym)
    except (TypeError, ValueError) as exc:
        raise ReedSolomonError("纠错码长度应为正整数") from exc
    if nsym <= 0:
        raise ReedSolomonError("纠错码长度应为正整数")
    compact = "".join((encoded or "").split())
    if not compact:
        raise ReedSolomonError("请先输入需要纠错的 base64 字符")
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ReedSolomonError("输入的不是正确的 base64 编码") from exc
    return bytes_to_text(decode(raw, nsym), encoding)


# ───────────── 文件版 ─────────────

def code_length_text(blocks, nsym):
    return "%dx%d" % (int(blocks), int(nsym))


def parse_code_length(name):
    """从 rs_code_file 生成的文件名里取 a x b，取不到返回 None。"""
    match = re.search(r"_rs_(\d+)x(\d+)", os.path.basename(name))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _default_output(source, blocks, nsym):
    stem, extension = os.path.splitext(source)
    return "%s_rs_%s%s" % (stem, code_length_text(blocks, nsym), extension)


def _copy_stream(source, target, chunk_size=1024 * 1024):
    while True:
        chunk = source.read(chunk_size)
        if not chunk:
            break
        target.write(chunk)


def _temp_path(directory, prefix):
    handle, path = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=directory or None)
    os.close(handle)
    return path


def add_file_parity(source, output=None, percent=10):
    """给文件加纠错码：每 64 字节一块，校验码统一追加到文件末尾。"""
    source = os.path.abspath(source)
    if not os.path.isfile(source):
        raise ReedSolomonError("文件不存在：%s" % source)
    size = os.path.getsize(source)
    if size == 0:
        raise ReedSolomonError("文件是空的，没有内容可以加纠错码")

    nsym = _file_nsym(percent)
    blocks = (size + FILE_BLOCK_SIZE - 1) // FILE_BLOCK_SIZE
    if output is None:
        output = _default_output(source, blocks, nsym)
    output = os.path.abspath(output)
    if output == source:
        raise ReedSolomonError("输出文件不能和原文件相同")
    folder = os.path.dirname(output)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)

    codec = ReedSolomon(nsym)
    parity_path = _temp_path(folder, "rs_parity_")
    result_path = _temp_path(folder, "rs_result_")
    try:
        with open(source, "rb") as stream, open(parity_path, "wb") as parity:
            while True:
                block = stream.read(FILE_BLOCK_SIZE)
                if not block:
                    break
                encoded = codec.encode_block(block)
                parity.write(encoded[len(block):])

        with open(source, "rb") as stream, open(parity_path, "rb") as parity, \
                open(result_path, "wb") as result:
            _copy_stream(stream, result)
            _copy_stream(parity, result)
        os.replace(result_path, output)
    finally:
        for path in (parity_path, result_path):
            try:
                os.remove(path)
            except OSError:
                pass

    return FileReport(output, blocks, nsym, size, blocks * nsym)


def repair_file(source, output=None, blocks=None, nsym=None):
    """从文件末尾取出纠错码，逐块纠错，结果写到新文件；原文件保持不变。"""
    source = os.path.abspath(source)
    if not os.path.isfile(source):
        raise ReedSolomonError("文件不存在：%s" % source)
    if blocks is None or nsym is None:
        parsed = parse_code_length(source)
        if parsed is None:
            raise ReedSolomonError("文件名里没有 a x b 形式的纠错码长度，请手动填写")
        blocks, nsym = parsed
    try:
        blocks = int(blocks)
        nsym = int(nsym)
    except (TypeError, ValueError) as exc:
        raise ReedSolomonError("纠错码长度应为正整数") from exc
    if blocks <= 0 or nsym <= 0:
        raise ReedSolomonError("纠错码长度应为正整数")
    if nsym > FILE_MAX_PARITY:
        raise ReedSolomonError("纠错码长度不能超过 %d 字节" % FILE_MAX_PARITY)

    size = os.path.getsize(source)
    parity_bytes = blocks * nsym
    if parity_bytes >= size:
        raise ReedSolomonError("文件长度比纠错码还短，纠错码长度可能填错了")
    data_bytes = size - parity_bytes
    expected_blocks = (data_bytes + FILE_BLOCK_SIZE - 1) // FILE_BLOCK_SIZE
    if expected_blocks != blocks:
        raise ReedSolomonError(
            "文件里的数据是 %d 块，与填写的 %d 块对不上，纠错码长度可能填错了"
            % (expected_blocks, blocks))

    if output is None:
        stem, extension = os.path.splitext(source)
        output = "%s_repaired%s" % (stem, extension)
    output = os.path.abspath(output)
    if output == source:
        raise ReedSolomonError("输出文件不能和原文件相同")
    folder = os.path.dirname(output)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)

    codec = ReedSolomon(nsym)
    result_path = _temp_path(folder, "rs_repaired_")
    failed = 0
    try:
        with open(source, "rb") as stream, open(result_path, "wb") as result:
            data_position = 0
            for index in range(blocks):
                stream.seek(data_position)
                block = stream.read(min(FILE_BLOCK_SIZE, data_bytes - data_position))
                data_position += len(block)
                stream.seek(data_bytes + index * nsym)
                parity = stream.read(nsym)
                if len(block) == 0 or len(parity) != nsym:
                    raise ReedSolomonError("读取第 %d 块时文件意外结束" % (index + 1))
                try:
                    decoded = codec.decode_block(block + parity)
                except ReedSolomonError:
                    result.write(block)
                    failed += 1
                else:
                    result.write(decoded)
        os.replace(result_path, output)
    finally:
        try:
            os.remove(result_path)
        except OSError:
            pass

    return RepairReport(output, failed == 0, blocks, failed)
