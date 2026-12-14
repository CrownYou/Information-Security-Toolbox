# -*- coding: utf-8 -*-
"""图像处理与标签类页面的纯逻辑，不 import Qt。

包含六件事：像素 HSV 取色与区间统计、二维码逆透视变换、二维码藏进载体图、
二维码透明通道隐藏、幻影坦克（背景色）与光棱坦克（亮度）。

算法沿用原 Tkinter 版 ToolBox.py 的 confuse_qr_code / hide_qr_code /
invisible_qr / two_faces / brightness，以及 MySteganography.py 的
get_hsv_value。图片读写都走 numpy + cv2，避免中文路径下 cv2.imread 失败。
"""
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

PIXELS_PER_CM = 28
DISPLAY_LIMIT = 900
_MAX_WARP = 20000
_STRENGTH_DELTA = {"强": 25, "中": 40, "弱": 55}
_LOCATION_ROTATION = {
    "上方": (0, 0, "up"),
    "下方": (2, 2, "down"),
    "左侧": (3, 1, "left"),
    "右侧": (1, 3, "right"),
}


def _as_path(value):
    return value if isinstance(value, Path) else Path(value)


def read_image(path, keep_alpha=False):
    """读成 numpy 数组；keep_alpha=True 时保留原通道（可能带 alpha）。"""
    path = _as_path(path)
    if not path.is_file():
        raise ValueError("图片不存在：%s" % path)
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED if keep_alpha else cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("读不出这张图片，可能不是常见图片格式：%s" % path.name)
    return image


def write_image(path, image):
    """按后缀编码写盘，支持 BGRA 的 PNG。"""
    path = _as_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix or ".png"
    ok, encoded = cv2.imencode(suffix, image)
    if not ok:
        raise ValueError("写图片失败：%s" % path)
    encoded.tofile(str(path))
    return path


def to_bgr(image):
    """统一成三通道 BGR：灰度复制三份，四通道丢掉 alpha。"""
    array = np.asarray(image)
    if array.ndim == 2:
        return cv2.cvtColor(array, cv2.COLOR_GRAY2BGR)
    if array.ndim != 3:
        raise ValueError("图片数组的维度不对：%d" % array.ndim)
    if array.shape[2] == 3:
        return array
    if array.shape[2] == 4:
        return np.ascontiguousarray(array[:, :, :3])
    raise ValueError("不支持的图片通道数：%d" % array.shape[2])


def to_bgra(image):
    """统一成四通道 BGRA，三通道时补 255 的 alpha。"""
    array = np.asarray(image)
    if array.ndim == 2:
        return cv2.cvtColor(array, cv2.COLOR_GRAY2BGRA)
    if array.ndim == 3 and array.shape[2] == 4:
        return array.copy()
    return cv2.cvtColor(to_bgr(array), cv2.COLOR_BGR2BGRA)


def resize_pic(image, limit=DISPLAY_LIMIT):
    """把最长边缩到 limit 左右；比 limit 小就放大到 limit。"""
    rows, cols = image.shape[:2]
    if rows <= 0 or cols <= 0:
        raise ValueError("图片尺寸为空")
    if rows > limit or cols > limit:
        zoom = min(limit / rows, limit / cols)
        return cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
    if rows < limit and cols < limit:
        zoom = min(limit / rows, limit / cols)
        return cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LINEAR)
    return image


def fit_picture(image, limit=DISPLAY_LIMIT):
    """只缩小不放大：HSV 取色要保住原图像素，小图不能插值出假颜色。"""
    rows, cols = image.shape[:2]
    if rows <= 0 or cols <= 0:
        raise ValueError("图片尺寸为空")
    if rows <= limit and cols <= limit:
        return image
    zoom = min(limit / rows, limit / cols)
    return cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)


def _cast_uint8(values):
    """按 numpy 把 float 塞进 uint8 的规则：向零取整，再对 256 取模。"""
    numbers = np.nan_to_num(np.asarray(values, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    return np.mod(np.trunc(numbers), 256.0).astype(np.uint8)


# ───────────── 像素 HSV 取色 ─────────────

@dataclass
class HsvRange:
    """一组采样的 HSV 范围，初值与统计方式与原版一致（OpenCV 8 位 HSV）。"""

    h_min: int = 255
    s_min: int = 255
    v_min: int = 255
    h_max: int = 0
    s_max: int = 0
    v_max: int = 0
    count: int = 0

    def add(self, h, s, v):
        h, s, v = int(h), int(s), int(v)
        self.count += 1
        self.h_min = min(self.h_min, h)
        self.s_min = min(self.s_min, s)
        self.v_min = min(self.v_min, v)
        self.h_max = max(self.h_max, h)
        self.s_max = max(self.s_max, s)
        self.v_max = max(self.v_max, v)

    def clear(self):
        self.h_min = self.s_min = self.v_min = 255
        self.h_max = self.s_max = self.v_max = 0
        self.count = 0

    @property
    def is_empty(self):
        return self.count == 0

    def text(self):
        if self.is_empty:
            return ""
        return "%d,%d,%d~%d,%d,%d" % (
            self.h_min, self.s_min, self.v_min, self.h_max, self.s_max, self.v_max)


def sample_hsv(image, x, y):
    """取一个像素的 HSV；返回值范围与 cv2.cvtColor(BGR2HSV) 一致。"""
    height, width = image.shape[:2]
    x, y = int(x), int(y)
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("坐标 (%d, %d) 超出图片范围（宽 %d，高 %d）" % (x, y, width, height))
    if image.ndim == 2:
        pixel = cv2.cvtColor(image[y:y + 1, x:x + 1], cv2.COLOR_GRAY2BGR)
    else:
        pixel = np.ascontiguousarray(image[y:y + 1, x:x + 1, :3])
    h, s, v = cv2.cvtColor(pixel, cv2.COLOR_BGR2HSV)[0, 0]
    return int(h), int(s), int(v)


def hsv_ranges_disjoint(first, second):
    """两个范围在 H、S、V 三个轴上都没有交集时返回 True（与原版判定一致）。"""
    return ((first.h_max < second.h_min or second.h_max < first.h_min)
            and (first.s_max < second.s_min or second.s_max < first.s_min)
            and (first.v_max < second.v_min or second.v_max < first.v_min))


def hsv_relation_text(first, second):
    if first.is_empty or second.is_empty:
        return ""
    return "区间不重合" if hsv_ranges_disjoint(first, second) else "区间重合"


# ───────────── 二维码逆透视变换 ─────────────

@dataclass(frozen=True)
class PerspectiveResult:
    image: object
    angle: int
    true_width: int
    true_height: int
    direction: str


def location_rotation(location):
    """返回 (正向 rot90 次数, 反向 rot90 次数, 输出文件用的方向词)。"""
    try:
        return _LOCATION_ROTATION[location]
    except KeyError:
        raise ValueError("观察位置只能是 上方 / 下方 / 左侧 / 右侧：%s" % location) from None


def black_background_to_white(image):
    """从四个角做洪泛填充，把连通的黑边改成白边。"""
    out = image.copy()
    height, width = out.shape[:2]
    for seed in ((0, 0), (0, height - 1), (width - 1, height - 1), (width - 1, 0)):
        cv2.floodFill(out, None, seed, (255, 255, 255))
    return out


def inverse_perspective(qr_image, distance_cm=70, height_cm=35,
                        location="上方", white_background=False):
    """把二维码做一次反向透视，站在指定观察点才看得到原图。

    原版用 sympy 解两个一元二次方程求 D 点，这里用等价的闭式解。
    1 cm = 28 像素，结果按最长边缩放到 900 像素。传入的二维码最好已经按
    900 归一化（页面里就是这么做的），这里只缩小不放大，免得改变透视几何。
    """
    qr = fit_picture(to_bgr(qr_image))
    forward, backward, direction = location_rotation(location)
    rotated = qr if forward == 0 else np.rot90(qr, forward)
    length = rotated.shape[0]
    bottom = rotated.shape[1]

    distance = float(distance_cm) * PIXELS_PER_CM
    height = max(float(height_cm) * PIXELS_PER_CM, length + 50)
    if distance < 0:
        raise ValueError("水平距离不能是负数")

    discriminant = 4 * height * height + 4 * distance * distance - length * length
    if discriminant <= 0:
        raise ValueError("眼睛的位置使得变换不存在，请调整高度或距离")
    root = math.sqrt(discriminant)
    x = round((distance * length * length - height * length * root)
              / (2 * (height * height + distance * distance)), 2)
    y = round((height * length * length + distance * length * root)
              / (2 * (height * height + distance * distance)), 2)
    denominator = y - height
    if abs(denominator) < 1e-9:
        raise ValueError("眼睛的位置使得变换不存在，请调整高度或距离")

    top_left = y * bottom / (2 * (height - y))
    top_right = (2 * height * bottom - y * bottom) / (2 * (height - y))
    bottom_y = (x * height - distance * y) / denominator
    target_width = round(height * bottom / (height - y))
    target_height = round(bottom_y)
    if (target_width < 1 or target_height < 1
            or target_width > _MAX_WARP or target_height > _MAX_WARP):
        raise ValueError("眼睛的位置使得生成图像过大或不存在，请调整高度或距离")

    src = np.float32([[0, 0], [bottom, 0], [bottom, length], [0, length]])
    dst = np.float32([
        [top_left, 0],
        [top_right, 0],
        [height * bottom / (height - y), bottom_y],
        [0, bottom_y],
    ])
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(rotated, matrix, (target_width, target_height))
    restored = warped if backward == 0 else np.rot90(warped, backward)

    max_side = max(restored.shape[0], restored.shape[1])
    scale = round(DISPLAY_LIMIT / max_side, 2)
    if scale <= 0:
        scale = 0.01
    true_width = int(round(scale * distance / PIXELS_PER_CM))
    true_height = int(round(scale * height / PIXELS_PER_CM))
    angle = int(round(math.degrees(math.atan(true_height / true_width)))) if true_width > 0 else 90
    outcome = cv2.resize(restored, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if white_background:
        outcome = black_background_to_white(outcome)
    return PerspectiveResult(outcome, angle, true_width, true_height, direction)


# ───────────── 二维码藏进载体图 ─────────────

def _scale_size(image, scale):
    if scale <= 0:
        raise ValueError("缩放比例必须大于 0")
    width = int(round(image.shape[1] * scale))
    height = int(round(image.shape[0] * scale))
    if width < 1 or height < 1:
        raise ValueError("缩放比例太小，二维码会缩成 0 像素")
    interpolation = cv2.INTER_AREA if scale <= 1.0 else cv2.INTER_CUBIC
    return cv2.resize(image, (width, height), interpolation=interpolation)


def process_roi(bg_cols, logo_cols, logo_center_x, bg_rows, logo_rows, logo_center_y):
    """算出二维码和载体各自要参与运算的区域，中心点允许贴边或超出。"""
    if bg_cols - math.floor(logo_cols / 2) < logo_center_x < math.ceil(logo_cols / 2):
        logo_start_x = math.ceil(logo_cols / 2) - logo_center_x
        logo_end_x = logo_start_x + bg_cols
        roi_start_x = 0
        roi_end_x = bg_cols
    elif logo_center_x < math.ceil(logo_cols / 2):
        logo_start_x = math.ceil(logo_cols / 2) - logo_center_x
        logo_end_x = logo_cols
        roi_start_x = 0
        roi_end_x = logo_center_x + math.floor(logo_cols / 2)
    elif logo_center_x > bg_cols - math.floor(logo_cols / 2):
        logo_start_x = 0
        logo_end_x = math.ceil(logo_cols / 2) + bg_cols - logo_center_x
        roi_start_x = logo_center_x - math.ceil(logo_cols / 2)
        roi_end_x = bg_cols
    else:
        logo_start_x = 0
        logo_end_x = logo_cols
        roi_start_x = logo_center_x - math.ceil(logo_cols / 2)
        roi_end_x = logo_center_x + math.floor(logo_cols / 2)

    if bg_rows - math.floor(logo_rows / 2) < logo_center_y < math.ceil(logo_rows / 2):
        logo_start_y = math.ceil(logo_rows / 2) - logo_center_y
        logo_end_y = logo_start_y + bg_rows
        roi_start_y = 0
        roi_end_y = bg_rows
    elif logo_center_y < math.ceil(logo_rows / 2):
        logo_start_y = math.ceil(logo_rows / 2) - logo_center_y
        logo_end_y = logo_rows
        roi_start_y = 0
        roi_end_y = logo_center_y + math.floor(logo_rows / 2)
    elif logo_center_y > bg_rows - math.floor(logo_rows / 2):
        logo_start_y = 0
        logo_end_y = math.ceil(logo_rows / 2) + bg_rows - logo_center_y
        roi_start_y = logo_center_y - math.ceil(logo_rows / 2)
        roi_end_y = bg_rows
    else:
        logo_start_y = 0
        logo_end_y = logo_rows
        roi_start_y = logo_center_y - math.ceil(logo_rows / 2)
        roi_end_y = logo_center_y + math.floor(logo_rows / 2)

    return (logo_start_x, logo_end_x, roi_start_x, roi_end_x,
            logo_start_y, logo_end_y, roi_start_y, roi_end_y)


def _center_or_default(center, size):
    return size // 2 if center is None else int(center)


def _roi_parts(bg, logo, center_x, center_y):
    bg_rows, bg_cols = bg.shape[:2]
    logo_rows, logo_cols = logo.shape[:2]
    if not (0 <= center_x <= bg_cols and 0 <= center_y <= bg_rows):
        raise ValueError("中心点 (%d, %d) 超出载体范围（宽 %d，高 %d）"
                         % (center_x, center_y, bg_cols, bg_rows))
    offsets = process_roi(bg_cols, logo_cols, center_x, bg_rows, logo_rows, center_y)
    qr_x0, qr_x1, roi_x0, roi_x1, qr_y0, qr_y1, roi_y0, roi_y1 = offsets
    roi = bg[roi_y0:roi_y1, roi_x0:roi_x1]
    part = logo[qr_y0:qr_y1, qr_x0:qr_x1]
    if roi.size == 0 or part.size == 0:
        raise ValueError("二维码和载体没有重叠区域")
    if roi.shape[:2] != part.shape[:2]:
        raise ValueError("二维码与载体的重叠区域尺寸不一致")
    return roi, part, (roi_y0, roi_y1, roi_x0, roi_x1)


def _white_modules(qr_part):
    gray = cv2.cvtColor(qr_part, cv2.COLOR_BGR2GRAY)
    return gray > 128


def compose_hidden_qr(qr_image, carrier_image, center_x=None, center_y=None,
                      scale=0.5, contrast=0.05):
    """把二维码按“刚好能看出深浅”的对比度融进载体图，返回三通道 BGR。"""
    contrast = float(contrast)
    if not 0 <= contrast <= 1:
        raise ValueError("最小对比度应在 0 到 1 之间")
    qr = _scale_size(resize_pic(to_bgr(qr_image)), float(scale))
    carrier = resize_pic(to_bgr(carrier_image))
    bg_rows, bg_cols = carrier.shape[:2]
    center_x = _center_or_default(center_x, bg_cols)
    center_y = _center_or_default(center_y, bg_rows)

    roi, part, (roi_y0, roi_y1, roi_x0, roi_x1) = _roi_parts(
        carrier, qr, center_x, center_y)
    white = _white_modules(part)
    down = round((1 - contrast) * 128)
    up = round((1 + contrast) * 128)

    roi_float = roi.astype(np.float64)
    any_above = np.any(roi > down, axis=2, keepdims=True)
    halved = roi_float / 2.0
    softened = roi_float / 1.5
    soft_enough = np.all(softened < down, axis=2, keepdims=True)
    dark = np.where(any_above, np.where(soft_enough, softened,
                                        np.clip(halved, 0, down)), roi_float)
    dark = _cast_uint8(dark)

    any_below = np.any(roi < up, axis=2, keepdims=True)
    brightened = roi_float * 1.5
    doubled = _cast_uint8(roi.astype(np.uint16) * 2)
    bright_enough = np.all(brightened > up, axis=2, keepdims=True)
    light = np.where(any_below, np.where(bright_enough, np.clip(brightened, up, 255),
                                         np.clip(doubled.astype(np.float64), up, 255)),
                     roi_float)
    light = _cast_uint8(light)

    dark[white] = 0
    light[~white] = 0
    result = carrier.copy()
    result[roi_y0:roi_y1, roi_x0:roi_x1] = cv2.add(dark, light)
    return result


def _background_bgr(background, rgb):
    if background == "白色":
        return np.array([255.0, 255.0, 255.0])
    if background == "黑色":
        return np.array([0.0, 0.0, 0.0])
    if background != "其他":
        raise ValueError("背景只能是 白色 / 黑色 / 其他：%s" % background)
    red, green, blue = (int(value) for value in rgb)
    for value in (red, green, blue):
        if not 0 <= value <= 255:
            raise ValueError("RGB 数值应在 0 到 255 之间")
    return np.array([float(blue), float(green), float(red)])


def compose_invisible_qr(qr_image, carrier_image, center_x=None, center_y=None,
                         scale=0.5, background="白色", rgb=(255, 255, 255),
                         transparency=60):
    """用 alpha 通道把二维码藏进载体，输出 BGRA（PNG 才能保住透明通道）。"""
    weight = 1 - float(transparency) / 100.0
    if weight <= 0:
        raise ValueError("透明度不能是 100，否则二维码会完全不可见")
    bg = _background_bgr(background, rgb)
    qr = _scale_size(resize_pic(to_bgr(qr_image)), float(scale))
    carrier = to_bgra(resize_pic(np.asarray(carrier_image)))
    bg_rows, bg_cols = carrier.shape[:2]
    center_x = _center_or_default(center_x, bg_cols)
    center_y = _center_or_default(center_y, bg_rows)

    roi, part, (roi_y0, roi_y1, roi_x0, roi_x1) = _roi_parts(
        carrier, qr, center_x, center_y)
    white = _white_modules(part)

    base = roi[:, :, :3].astype(np.float64)
    dark = np.zeros_like(roi)
    dark[:, :, :3] = _cast_uint8((base - bg * (1 - weight)) / weight)
    dark[:, :, 3] = int(round(255 * weight))
    dark[white] = 0

    light = roi.copy()
    light[~white] = 0

    result = carrier.copy()
    result[roi_y0:roi_y1, roi_x0:roi_x1] = cv2.add(dark, light)
    return result


# ───────────── 幻影坦克（背景色） ─────────────

def _luma(image):
    """BGR 亮度，系数与 cv2.COLOR_BGR2GRAY 的浮点路径一致。"""
    return 0.114 * image[..., 0] + 0.587 * image[..., 1] + 0.299 * image[..., 2]


def _rgb_to_bgr_float(rgb):
    red, green, blue = (int(value) for value in rgb)
    for value in (red, green, blue):
        if not 0 <= value <= 255:
            raise ValueError("RGB 数值应在 0 到 255 之间")
    return np.array([float(blue), float(green), float(red)], dtype=np.float32)


def compose_two_faces(outer_image, inner_image, outer_background=(255, 255, 255),
                      inner_background=(0, 0, 0)):
    """把表图与里图叠成一张 BGRA 图：换背景色就能看到不同的一张。"""
    outer = resize_pic(to_bgr(outer_image)).astype(np.float32)
    inner = resize_pic(to_bgr(inner_image)).astype(np.float32)
    max_rows = max(outer.shape[0], inner.shape[0])
    max_cols = max(outer.shape[1], inner.shape[1])

    outer_bg = _rgb_to_bgr_float(outer_background)
    inner_bg = _rgb_to_bgr_float(inner_background)

    plate_outer = np.full((max_rows, max_cols, 3), 255.0, dtype=np.float32)
    outer_y = (max_rows - outer.shape[0]) // 2
    outer_x = (max_cols - outer.shape[1]) // 2
    plate_outer[outer_y:outer_y + outer.shape[0], outer_x:outer_x + outer.shape[1]] = outer

    plate_inner = np.zeros((max_rows, max_cols, 3), dtype=np.float32)
    inner_y = (max_rows - inner.shape[0]) // 2
    inner_x = (max_cols - inner.shape[1]) // 2
    plate_inner[inner_y:inner_y + inner.shape[0], inner_x:inner_x + inner.shape[1]] = inner

    plate_outer_bg = np.empty_like(plate_outer)
    plate_outer_bg[:] = outer_bg
    plate_inner_bg = np.empty_like(plate_inner)
    plate_inner_bg[:] = inner_bg

    denominator = plate_outer - plate_outer_bg - plate_inner + plate_inner_bg
    denominator[denominator == 0] += 1

    composite = np.zeros((max_rows, max_cols, 4), dtype=np.float32)
    composite[:, :, :3] = (plate_outer * plate_inner_bg
                           - plate_inner * plate_outer_bg) / denominator
    alpha_denominator = _luma(composite) - _luma(plate_outer_bg)
    alpha_denominator[alpha_denominator == 0] += 1
    composite[:, :, 3] = 255.0 * (_luma(plate_outer) - _luma(plate_outer_bg)) / alpha_denominator
    composite = np.clip(composite, 0, 255)
    return composite.astype(np.uint8)


def render_on_background(composite, background_rgb=(255, 255, 255)):
    """把 BGRA 合成图铺在纯色背景上，还原肉眼看图的效果。"""
    array = np.asarray(composite)
    if array.ndim != 3 or array.shape[2] != 4:
        raise ValueError("幻影坦克结果应是四通道 BGRA")
    bg = _rgb_to_bgr_float(background_rgb)
    alpha = array[:, :, 3:4].astype(np.float32) / 255.0
    out = array[:, :, :3].astype(np.float32) * alpha + bg * (1 - alpha)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


# ───────────── 光棱坦克（亮度） ─────────────

def _strength_delta(strength):
    try:
        return _STRENGTH_DELTA[strength]
    except KeyError:
        raise ValueError("隐藏效果只能是 强 / 中 / 弱：%s" % strength) from None


def _parity_mask(rows, cols):
    row_index, col_index = np.indices((rows, cols))
    return (row_index % 2) == (col_index % 2)


def compose_brightness(outer_image, inner_image, mode="improve", strength="强"):
    """奇偶行列交错合并两张图：调亮度就换一张出来。"""
    if mode not in ("improve", "reduce"):
        raise ValueError("亮度调整方式只能是 improve 或 reduce：%s" % mode)
    delta = _strength_delta(strength)
    outer = to_bgr(outer_image)
    inner = to_bgr(inner_image)
    rows = max(outer.shape[0], inner.shape[0])
    cols = max(outer.shape[1], inner.shape[1])
    outer_zoomed = cv2.resize(outer, (cols, rows), interpolation=cv2.INTER_LINEAR)
    inner_zoomed = cv2.resize(inner, (cols, rows), interpolation=cv2.INTER_LINEAR)

    if mode == "reduce":
        outer_norm = cv2.normalize(outer_zoomed, None, 0, 255 - delta, cv2.NORM_MINMAX)
        inner_norm = cv2.normalize(inner_zoomed, None, 255 - delta, 255, cv2.NORM_MINMAX)
    else:
        outer_norm = cv2.normalize(outer_zoomed, None, delta, 255, cv2.NORM_MINMAX)
        inner_norm = cv2.normalize(inner_zoomed, None, 0, delta, cv2.NORM_MINMAX)

    same = _parity_mask(rows, cols)
    output = np.empty_like(outer_norm)
    output[same] = outer_norm[same]
    output[~same] = inner_norm[~same]
    return output


def restore_brightness(image, mode="improve", strength="强"):
    """把交错的两张图拆回来，并按写入时的区间反归一化到 0~255。

    返回 (表图, 里图, 掩膜)：掩膜为 True 的位置属于表图，其余属于里图。
    """
    if mode not in ("improve", "reduce"):
        raise ValueError("亮度调整方式只能是 improve 或 reduce：%s" % mode)
    delta = _strength_delta(strength)
    source = to_bgr(image).astype(np.float64)
    rows, cols = source.shape[:2]
    same = _parity_mask(rows, cols)
    outer = np.zeros_like(source)
    inner = np.zeros_like(source)
    if mode == "improve":
        outer[same] = np.clip((source[same] - delta) * 255.0 / (255 - delta), 0, 255)
        inner[~same] = np.clip(source[~same] * 255.0 / delta, 0, 255)
    else:
        outer[same] = np.clip(source[same] * 255.0 / (255 - delta), 0, 255)
        inner[~same] = np.clip((source[~same] - (255 - delta)) * 255.0 / delta, 0, 255)
    return outer.astype(np.uint8), inner.astype(np.uint8), same
