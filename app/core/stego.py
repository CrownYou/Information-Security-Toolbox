# -*- coding: utf-8 -*-
"""图像隐写的纯逻辑：图片隐藏 zip、最近邻插值、图片盲水印文字。不 import Qt。

图片读写统一走 numpy + cv2，避免中文路径下 cv2.imread/imwrite 失败。
盲水印沿用原版 blind_watermark 的 DWT-DCT 结构，但 Haar 小波和矩阵运算都用
numpy/cv2 重写，不额外依赖 pywt 或 blind_watermark。
"""
import re
import shutil
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

_SQRT2 = np.sqrt(2.0)
_BLOCK = 4
_D1 = 36
_D2 = 20
_WM_SEED = 1
_EOCD = b"PK\x05\x06"
_ZIP_LOCAL = b"PK\x03\x04"


@dataclass(frozen=True)
class ZipHideResult:
    output: Path
    image_bytes: int
    zip_bytes: int


@dataclass(frozen=True)
class NearestResult:
    output: Path
    secret_size: tuple
    carrier_size: tuple


@dataclass(frozen=True)
class WatermarkResult:
    output: Path
    bit_length: int
    capacity: int


@dataclass(frozen=True)
class WatermarkImageResult:
    output: Path
    secret_size: tuple      # (宽, 高)
    password: str           # 高*宽，提取时填这个
    bit_length: int
    capacity: int


def _as_path(value):
    return value if isinstance(value, Path) else Path(value)


def _read_image(path, flags=cv2.IMREAD_COLOR):
    path = _as_path(path)
    if not path.is_file():
        raise ValueError("图片不存在：%s" % path)
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, flags)
    if image is None:
        raise ValueError("读不出这张图片，可能不是常见图片格式：%s" % path.name)
    return image


def _write_image(path, image):
    path = _as_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix or ".png"
    ok, encoded = cv2.imencode(suffix, image)
    if not ok:
        raise ValueError("写图片失败：%s" % path)
    encoded.tofile(str(path))
    return path


def image_size(path):
    image = _read_image(path)
    return image.shape[1], image.shape[0]


# ───────────── 图片隐藏 zip ─────────────

def hide_zip(image_path, zip_path, out_dir=None):
    """把 zip 原样接在图片字节后面，扩展名仍用图片的。"""
    image_path = _as_path(image_path)
    zip_path = _as_path(zip_path)
    if not image_path.is_file():
        raise ValueError("图片不存在：%s" % image_path)
    if not zip_path.is_file():
        raise ValueError("压缩包不存在：%s" % zip_path)
    if not zipfile.is_zipfile(str(zip_path)):
        raise ValueError("这不是一个有效的 zip 压缩包：%s" % zip_path.name)
    try:
        with Image.open(str(image_path)) as picture:
            picture.verify()
    except Exception as exc:      # noqa: BLE001 - PIL 的异常类型很多，统一转成边界错误
        raise ValueError("读不出这张图片，可能不是常见图片格式：%s" % image_path.name) from exc

    folder = _as_path(out_dir) if out_dir else image_path.parent
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / ("%s_WithSecret%s" % (image_path.stem, image_path.suffix))
    image_size_bytes = image_path.stat().st_size
    zip_size_bytes = zip_path.stat().st_size
    with open(image_path, "rb") as source, open(output, "wb") as target:
        shutil.copyfileobj(source, target, 1024 * 1024)
        with open(zip_path, "rb") as archive:
            shutil.copyfileobj(archive, target, 1024 * 1024)
    return ZipHideResult(output, image_size_bytes, zip_size_bytes)


def _zip_offset(path):
    """从 EOCD 反推 zip 起点。图片前缀会让中央目录偏移整体后移，公式仍然成立。"""
    path = _as_path(path)
    size = path.stat().st_size
    if size < 22:
        raise ValueError("文件太小，里面没有 zip 结构")
    tail_size = min(size, 65557)
    with open(path, "rb") as stream:
        stream.seek(size - tail_size)
        tail = stream.read(tail_size)
    position = tail.rfind(_EOCD)
    if position < 0:
        raise ValueError("没有找到 zip 结尾标记，这张图片里可能没有隐藏压缩包")
    cd_size, cd_offset = struct.unpack_from("<II", tail, position + 12)
    if cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
        raise ValueError("暂不支持 ZIP64 压缩包")
    start = size - tail_size + position - cd_size - cd_offset
    if start < 0:
        raise ValueError("zip 偏移异常，文件可能已经损坏")
    with open(path, "rb") as stream:
        stream.seek(start)
        head = stream.read(4)
    if head not in (_ZIP_LOCAL, _EOCD):
        raise ValueError("没有找到 zip 开头标记，这张图片里可能没有隐藏压缩包")
    return start


def extract_zip(image_path, output_path=None):
    """把图片尾部隐藏的 zip 原样切出来。"""
    image_path = _as_path(image_path)
    if not image_path.is_file():
        raise ValueError("图片不存在：%s" % image_path)
    if not zipfile.is_zipfile(str(image_path)):
        raise ValueError("这张图片里没有可识别的 zip 压缩包")
    start = _zip_offset(image_path)
    output = _as_path(output_path) if output_path else \
        image_path.with_name("%s_extracted.zip" % image_path.stem)
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(image_path, "rb") as source, open(output, "wb") as target:
        source.seek(start)
        shutil.copyfileobj(source, target, 1024 * 1024)
    return output


# ───────────── 最近邻插值 ─────────────

def _nearest_length(carrier_length, secret_length):
    """原版自动微调：载体边长取整数倍，且至少 3 倍。"""
    if carrier_length <= secret_length:
        return 3 * secret_length
    ratio = carrier_length // secret_length
    if ratio % 2 == 1:
        result = ratio * secret_length
    else:
        result = ((carrier_length + secret_length - 1) // secret_length) * secret_length
    return 3 * secret_length if result == secret_length else result


def embed_nearest(secret_path, carrier_path, auto_resize=True, output_path=None):
    """把 secret 的每个像素塞进 carrier 的格子中心，载体缩小时就能看到 secret。"""
    secret_path = _as_path(secret_path)
    carrier_path = _as_path(carrier_path)
    secret = _read_image(secret_path, cv2.IMREAD_COLOR)
    carrier = _read_image(carrier_path, cv2.IMREAD_COLOR)
    secret_h, secret_w = secret.shape[:2]
    if secret_h < 2 or secret_w < 2:
        raise ValueError("要隐藏的图片太小，宽高至少 2 像素")

    carrier_h, carrier_w = carrier.shape[:2]
    if auto_resize:
        carrier_w = _nearest_length(carrier_w, secret_w)
        carrier_h = _nearest_length(carrier_h, secret_h)
        carrier = cv2.resize(carrier, (carrier_w, carrier_h), interpolation=cv2.INTER_LINEAR)
    elif carrier_w < secret_w or carrier_h < secret_h:
        raise ValueError("载体图片太小，宽高都不能小于要隐藏的图片")

    step_x = carrier_w / secret_w
    step_y = carrier_h / secret_h
    xs = np.floor(np.arange(secret_w) * step_x + step_x * 0.5).astype(np.int64)
    ys = np.floor(np.arange(secret_h) * step_y + step_y * 0.5).astype(np.int64)
    if xs[-1] >= carrier_w or ys[-1] >= carrier_h:
        raise ValueError("载体图片尺寸不满足隐藏条件，请勾选自动微调尺寸")
    carrier[ys[:, None], xs[None, :]] = secret

    output = _as_path(output_path) if output_path else carrier_path.with_name(
        "%s_%d_%d_hidden_pixel%s" % (carrier_path.stem, secret_w, secret_h, carrier_path.suffix))
    _write_image(output, carrier)
    return NearestResult(output, (secret_w, secret_h), (carrier_w, carrier_h))


def nearest_password(width, height):
    return "%d*%d" % (int(width), int(height))


def parse_nearest_password(text):
    matched = re.fullmatch(r"\s*(\d+)\s*\*\s*(\d+)\s*", text or "")
    if not matched:
        raise ValueError("恢复密码格式应为 宽*高，例如 120*90")
    width, height = int(matched.group(1)), int(matched.group(2))
    if width <= 0 or height <= 0:
        raise ValueError("恢复密码里的宽高必须是正整数")
    return width, height


def extract_nearest(image_path, width, height, output_path=None):
    """按密码把载体缩小，最近邻埋进去的那张图就显现出来。"""
    image_path = _as_path(image_path)
    image = _read_image(image_path, cv2.IMREAD_COLOR)
    image_h, image_w = image.shape[:2]
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        raise ValueError("恢复密码里的宽高必须是正整数")
    if width >= image_w or height >= image_h:
        raise ValueError("密码尺寸必须小于载体图片尺寸")
    revealed = cv2.resize(image, (width, height), interpolation=cv2.INTER_LINEAR)
    output = _as_path(output_path) if output_path else image_path.with_name(
        "%s_revealed%s" % (image_path.stem, image_path.suffix))
    _write_image(output, revealed)
    return output


# ───────────── 盲水印文字（DWT-DCT，兼容原版 blind_watermark 的嵌入结构） ─────────────

@dataclass
class _Prepared:
    ca: list
    hvd: list
    block_h: int
    block_w: int
    part_shape: tuple
    img_shape: tuple
    alpha: object

    @property
    def block_num(self):
        return self.block_h * self.block_w

    @property
    def capacity(self):
        return self.block_num - 1


def _dwt2_haar(image):
    """一级二维 Haar 小波，边界对称延拓，结果与 pywt.dwt2(..., 'haar') 对齐。"""
    array = np.asarray(image, dtype=np.float32)
    if array.shape[0] % 2:
        array = np.vstack([array, array[-1:]])
    low = (array[0::2] + array[1::2]) / _SQRT2
    high = (array[0::2] - array[1::2]) / _SQRT2

    def split_rows(band):
        if band.shape[1] % 2:
            band = np.hstack([band, band[:, -1:]])
        return (band[:, 0::2] + band[:, 1::2]) / _SQRT2, \
               (band[:, 0::2] - band[:, 1::2]) / _SQRT2

    ll, lh = split_rows(low)
    hl, hh = split_rows(high)
    return ll, (hl, lh, hh)


def _idwt2_haar(coeffs, shape):
    ll, (hl, lh, hh) = coeffs

    def join_rows(low, high):
        out = np.empty((low.shape[0], low.shape[1] * 2), dtype=np.float32)
        out[:, 0::2] = (low + high) / _SQRT2
        out[:, 1::2] = (low - high) / _SQRT2
        return out

    low = join_rows(ll, lh)
    high = join_rows(hl, hh)
    out = np.empty((low.shape[0] * 2, low.shape[1]), dtype=np.float32)
    out[0::2] = (low + high) / _SQRT2
    out[1::2] = (low - high) / _SQRT2
    return out[:shape[0], :shape[1]]


def _prepare_watermark(image):
    alpha = None
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4:
        if image[:, :, 3].min() < 255:
            alpha = image[:, :, 3].copy()
        image = image[:, :, :3]
    image = image.astype(np.float32)
    image_h, image_w = image.shape[:2]
    yuv = cv2.cvtColor(image, cv2.COLOR_BGR2YUV)
    yuv = cv2.copyMakeBorder(yuv, 0, image_h % 2, 0, image_w % 2,
                             cv2.BORDER_CONSTANT, value=(0, 0, 0))
    block_h = ((image_h + 1) // 2) // _BLOCK
    block_w = ((image_w + 1) // 2) // _BLOCK
    if block_h == 0 or block_w == 0:
        raise ValueError("载体图片太小，宽高至少需要 %d 像素" % (2 * _BLOCK))
    ca, hvd = [], []
    for channel in range(3):
        low, detail = _dwt2_haar(yuv[:, :, channel])
        ca.append(low)
        hvd.append(detail)
    return _Prepared(ca, hvd, block_h, block_w,
                     (block_h * _BLOCK, block_w * _BLOCK), (image_h, image_w), alpha)


def _blocks(array, block_h, block_w):
    return array[:block_h * _BLOCK, :block_w * _BLOCK] \
        .reshape(block_h, _BLOCK, block_w, _BLOCK) \
        .transpose(0, 2, 1, 3)


def _unblocks(blocks):
    block_h, block_w = blocks.shape[:2]
    return blocks.transpose(0, 2, 1, 3).reshape(block_h * _BLOCK, block_w * _BLOCK)


def _embed_block(block, shuffler, bit):
    block = np.ascontiguousarray(block, dtype=np.float32)
    shuffled = cv2.dct(block).flatten()[shuffler].reshape(_BLOCK, _BLOCK)
    u, s, vh = np.linalg.svd(shuffled)
    s[0] = (s[0] // _D1 + 0.25 + 0.5 * bit) * _D1
    s[1] = (s[1] // _D2 + 0.25 + 0.5 * bit) * _D2
    restored = np.dot(u, np.dot(np.diag(s), vh)).flatten()
    restored[shuffler] = restored.copy()
    return cv2.idct(restored.reshape(_BLOCK, _BLOCK))


def _read_block(block, shuffler):
    block = np.ascontiguousarray(block, dtype=np.float32)
    shuffled = cv2.dct(block).flatten()[shuffler].reshape(_BLOCK, _BLOCK)
    _, s, _ = np.linalg.svd(shuffled)
    first = 1 if s[0] % _D1 > _D1 / 2 else 0
    second = 1 if s[1] % _D2 > _D2 / 2 else 0
    return (first * 3 + second) / 4


def _one_dim_kmeans(values):
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return np.zeros(0, dtype=bool)
    low, high = float(values.min()), float(values.max())
    if high - low < 1e-9:
        return values > high
    center = [low, high]
    threshold = low
    for _ in range(300):
        threshold = (center[0] + center[1]) / 2
        is_class01 = values > threshold
        if not is_class01.any() or is_class01.all():
            break
        center = [values[~is_class01].mean(), values[is_class01].mean()]
        if abs((center[0] + center[1]) / 2 - threshold) < 1e-6:
            threshold = (center[0] + center[1]) / 2
            break
    return values > threshold


def _shuffler(password, block_num):
    return np.random.RandomState(password).random(
        size=(block_num, _BLOCK * _BLOCK)).argsort(axis=1)


def _embed_bits(prepared, bits, password):
    """把比特写进三个通道的 DCT 系数，比特少时循环铺满所有分块。"""
    wm_bit = np.asarray(bits, dtype=bool).copy()
    np.random.RandomState(password).shuffle(wm_bit)
    shuffler = _shuffler(password, prepared.block_num)
    for channel in range(3):
        blocks = _blocks(prepared.ca[channel], prepared.block_h, prepared.block_w)
        for i in range(prepared.block_h):
            for j in range(prepared.block_w):
                index = i * prepared.block_w + j
                blocks[i, j] = _embed_block(blocks[i, j], shuffler[index],
                                            wm_bit[index % wm_bit.size])
        prepared.ca[channel][:prepared.part_shape[0], :prepared.part_shape[1]] = \
            _unblocks(blocks)


def _reconstruct(prepared):
    channels = [_idwt2_haar((prepared.ca[c], prepared.hvd[c]), prepared.img_shape)
                for c in range(3)]
    output_image = cv2.cvtColor(np.stack(channels, axis=2), cv2.COLOR_YUV2BGR)
    output_image = np.clip(output_image, 0, 255)
    if prepared.alpha is not None:
        return cv2.merge([output_image.astype(np.uint8), prepared.alpha])
    return output_image.astype(np.uint8)


def _average_bits(prepared, bit_length, password):
    """按写入顺序还原每个比特的位置，返回各通道与重复分块求平均后的浮点值。"""
    shuffler = _shuffler(password, prepared.block_num)
    block_bits = np.zeros((3, prepared.block_num), dtype=np.float64)
    for channel in range(3):
        blocks = _blocks(prepared.ca[channel], prepared.block_h, prepared.block_w)
        for i in range(prepared.block_h):
            for j in range(prepared.block_w):
                index = i * prepared.block_w + j
                block_bits[channel, index] = _read_block(blocks[i, j], shuffler[index])
    averaged = np.zeros(bit_length, dtype=np.float64)
    for index in range(bit_length):
        averaged[index] = block_bits[:, index::bit_length].mean()
    order = np.arange(bit_length)
    np.random.RandomState(password).shuffle(order)
    restored = np.empty_like(averaged)
    restored[order] = averaged
    return restored


def _text_to_bits(text):
    data = text.encode("utf-8")
    return np.array([char == "1" for char in "".join(format(byte, "08b") for byte in data)],
                    dtype=bool)


def _bits_to_text(bits):
    if not bits:
        return ""
    value = int(bits, 2)
    return value.to_bytes((len(bits) + 7) // 8, "big").decode("utf-8", "replace")


def embed_watermark_text(image_path, text, output_path=None, password=_WM_SEED):
    """把文字写进图片的 Y 通道 DWT-DCT 系数，返回需要的提取位数。"""
    image_path = _as_path(image_path)
    text = (text or "").rstrip("\n")
    if not text:
        raise ValueError("请先输入要写入的文字")
    bits = _text_to_bits(text)
    prepared = _prepare_watermark(_read_image(image_path, cv2.IMREAD_UNCHANGED))
    if bits.size > prepared.capacity:
        raise ValueError("载体图片太小：最多能写 %d 位，这段文字需要 %d 位"
                         % (prepared.capacity, bits.size))
    _embed_bits(prepared, bits, password)

    output = _as_path(output_path) if output_path else image_path.with_name(
        "%s_%d_embedded%s" % (image_path.stem, bits.size, image_path.suffix))
    _write_image(output, _reconstruct(prepared))
    return WatermarkResult(output, int(bits.size), prepared.capacity)


def extract_watermark_text(image_path, bit_length, password=_WM_SEED):
    """按写入时得到的位数提取文字。"""
    image_path = _as_path(image_path)
    bit_length = int(bit_length)
    if bit_length <= 0:
        raise ValueError("提取位数必须是正整数")
    prepared = _prepare_watermark(_read_image(image_path, cv2.IMREAD_COLOR))
    if bit_length > prepared.capacity:
        raise ValueError("提取位数超出这张图片的容量（最多 %d 位）" % prepared.capacity)
    mask = _one_dim_kmeans(_average_bits(prepared, bit_length, password))
    return _bits_to_text("".join("1" if value else "0" for value in mask))


def embed_watermark_image(carrier_path, secret_path, output_path=None, password=_WM_SEED):
    """把一张图片的黑白版本藏进载体图的频域，返回提取密码（高*宽）。"""
    carrier_path = _as_path(carrier_path)
    secret = _read_image(secret_path, cv2.IMREAD_GRAYSCALE)
    secret_h, secret_w = secret.shape[:2]
    bits = secret.flatten() > 128
    prepared = _prepare_watermark(_read_image(carrier_path, cv2.IMREAD_UNCHANGED))
    if bits.size > prepared.capacity:
        raise ValueError("载体图片太小：这张载体最多藏 %d 个像素的黑白图，"
                         "要藏的图有 %d 个像素" % (prepared.capacity, bits.size))
    _embed_bits(prepared, bits, password)

    output = _as_path(output_path) if output_path else carrier_path.with_name(
        "%s_%d_%d_embedded%s" % (carrier_path.stem, secret_h, secret_w, carrier_path.suffix))
    _write_image(output, _reconstruct(prepared))
    return WatermarkImageResult(output, (secret_w, secret_h),
                                "%d*%d" % (secret_h, secret_w),
                                int(bits.size), prepared.capacity)


def extract_watermark_image(image_path, height, width, output_path=None, password=_WM_SEED):
    """按「高*宽」密码从频域取回黑白图片，像素值 0 或 255。"""
    image_path = _as_path(image_path)
    height, width = int(height), int(width)
    if height <= 0 or width <= 0:
        raise ValueError("提取密码里的高和宽必须是正整数")
    prepared = _prepare_watermark(_read_image(image_path, cv2.IMREAD_COLOR))
    bit_length = height * width
    if bit_length > prepared.capacity:
        raise ValueError("提取密码对这张图片来说太大：最多 %d 个像素" % prepared.capacity)
    averaged = _average_bits(prepared, bit_length, password)
    pixels = np.clip(255.0 * averaged, 0, 255).astype(np.uint8).reshape(height, width)

    output = _as_path(output_path) if output_path else image_path.with_name(
        "%s_extracted%s" % (image_path.stem, image_path.suffix))
    _write_image(output, pixels)
    return output


def parse_watermark_password(text):
    """解析「高*宽」形式的提取密码，返回 (高, 宽)。"""
    matched = re.fullmatch(r"\s*(\d+)\s*\*\s*(\d+)\s*", text or "")
    if not matched:
        raise ValueError("提取密码格式应为 高*宽，例如 20*20")
    height, width = int(matched.group(1)), int(matched.group(2))
    if height <= 0 or width <= 0:
        raise ValueError("提取密码里的高和宽必须是正整数")
    return height, width
