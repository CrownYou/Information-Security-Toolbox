# -*- coding: utf-8 -*-
"""视频 Logo 振动法隐写：把信息编成 logo 的 9 方向位移，逐帧写进视频再读回来。

算法与原版 system_resource/MySteganography.py、ToolKit.py 一致：
  * 前 36 帧做标定，中心、北、西北、西、西南、南、东南、东、东北 9 个方位各重复 4 次；
  * 之后每个 base64 字符占 2 帧，方向表见 BASE64_TABLE；
  * 读到 (0, 0)、(0, 0) 这对方向，就认为信息已经结束。
本模块不依赖 Qt，可以单独跑测试。视频编码路径依赖 OpenCV，合并音轨依赖 ffmpeg。
"""
import base64
import math
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

try:
    import cv2
except ImportError:                     # pragma: no cover - 只有缺依赖时才会走到
    cv2 = None


OPENCV_HINT = "缺少 opencv-python：pip install opencv-python"
FFMPEG_HINT = "缺少 ffmpeg：pip install imageio-ffmpeg（装 moviepy 会一起装上）"

CALIBRATION_FRAMES = 36
FRAMES_PER_CHAR = 2
SEARCH_MARGIN = 10
MIN_MATCH_SCORE = 0.5
OUTPUT_SUFFIX = ".mp4"

# 9 个方位，顺序和原版 get_vibration_information 的 frame_count % 9 分支一致。
CALIBRATION_DIRECTIONS = (
    (0, 0),     # 中心
    (0, -1),    # 北
    (-1, -1),   # 西北
    (-1, 0),    # 西
    (-1, 1),    # 西南
    (0, 1),     # 南
    (1, 1),     # 东南
    (1, 0),     # 东
    (1, -1),    # 东北
)

# 原版 ToolKit.Tools.base64dic，字符到两个方向。
BASE64_TABLE = {
    "0": ((0, -1), (0, -1)), "1": ((0, -1), (-1, -1)), "2": ((0, -1), (-1, 0)),
    "3": ((0, -1), (-1, 1)), "4": ((0, -1), (0, 1)), "5": ((0, -1), (1, 1)),
    "6": ((0, -1), (1, 0)), "7": ((0, -1), (1, -1)), "8": ((-1, -1), (0, -1)),
    "9": ((-1, -1), (-1, -1)), "A": ((-1, -1), (-1, 0)), "B": ((-1, -1), (-1, 1)),
    "C": ((-1, -1), (0, 1)), "D": ((-1, -1), (1, 1)), "E": ((-1, -1), (1, 0)),
    "F": ((-1, -1), (1, -1)), "G": ((-1, 0), (0, -1)), "H": ((-1, 0), (-1, -1)),
    "I": ((-1, 0), (-1, 0)), "J": ((-1, 0), (-1, 1)), "K": ((-1, 0), (0, 1)),
    "L": ((-1, 0), (1, 1)), "M": ((-1, 0), (1, 0)), "N": ((-1, 0), (1, -1)),
    "O": ((-1, 1), (0, -1)), "P": ((-1, 1), (-1, -1)), "Q": ((-1, 1), (-1, 0)),
    "R": ((-1, 1), (-1, 1)), "S": ((-1, 1), (0, 1)), "T": ((-1, 1), (1, 1)),
    "U": ((-1, 1), (1, 0)), "V": ((-1, 1), (1, -1)), "W": ((0, 1), (0, -1)),
    "X": ((0, 1), (-1, -1)), "Y": ((0, 1), (-1, 0)), "Z": ((0, 1), (-1, 1)),
    "a": ((0, 1), (0, 1)), "b": ((0, 1), (1, 1)), "c": ((0, 1), (1, 0)),
    "d": ((0, 1), (1, -1)), "e": ((1, 1), (0, -1)), "f": ((1, 1), (-1, -1)),
    "g": ((1, 1), (-1, 0)), "h": ((1, 1), (-1, 1)), "i": ((1, 1), (0, 1)),
    "j": ((1, 1), (1, 1)), "k": ((1, 1), (1, 0)), "l": ((1, 1), (1, -1)),
    "m": ((1, 0), (0, -1)), "n": ((1, 0), (-1, -1)), "o": ((1, 0), (-1, 0)),
    "p": ((1, 0), (-1, 1)), "q": ((1, 0), (0, 1)), "r": ((1, 0), (1, 1)),
    "s": ((1, 0), (1, 0)), "t": ((1, 0), (1, -1)), "u": ((1, -1), (0, -1)),
    "v": ((1, -1), (-1, -1)), "w": ((1, -1), (-1, 0)), "x": ((1, -1), (-1, 1)),
    "y": ((1, -1), (0, 1)), "z": ((1, -1), (1, 1)), "+": ((1, -1), (1, 0)),
    "/": ((1, -1), (1, -1)), "=": ((0, 0), (1, 1)),
}

INVERSE_TABLE = {directions: char for char, directions in BASE64_TABLE.items()}
INVERSE_TABLE[((0, 0), (0, 0))] = ""      # 结束标记

MODE_THRESHOLD = "threshold"
MODE_OTSU_BRIGHT = "otsu_bright"
MODE_OTSU_DARK = "otsu_dark"
MODE_ORIGIN = "origin"
MODES = (MODE_THRESHOLD, MODE_OTSU_BRIGHT, MODE_OTSU_DARK, MODE_ORIGIN)


class VideoError(RuntimeError):
    """视频隐写失败。消息是直接给用户看的中文。"""


class DependencyError(VideoError):
    """缺少第三方库或外部程序。"""


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    frames: int

    @property
    def seconds(self):
        return self.frames / self.fps if self.fps > 0 else 0.0


@dataclass(frozen=True)
class WriteResult:
    output: Path
    frames: int
    payload_chars: int
    audio: bool
    seconds: float


@dataclass(frozen=True)
class ReadResult:
    payload: str
    unknown: int
    frames_read: int
    region: tuple


# ───────────── 依赖与视频基本信息 ─────────────

def _cv2():
    if cv2 is None:
        raise DependencyError(OPENCV_HINT)
    return cv2


def ffmpeg_path():
    """返回可用的 ffmpeg 路径；没有就返回 None。"""
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        exe = get_ffmpeg_exe()
    except Exception:                   # noqa: BLE001 - 找不到就继续用 PATH 兜底
        exe = None
    if exe and os.path.isfile(exe):
        return exe
    import shutil
    return shutil.which("ffmpeg")


def _ffmpeg():
    exe = ffmpeg_path()
    if not exe:
        raise DependencyError(FFMPEG_HINT)
    return exe


def probe(path):
    """读视频的分辨率、帧率、帧数。"""
    cv = _cv2()
    if not os.path.isfile(str(path)):
        raise VideoError("视频不存在：%s" % path)
    cap = cv.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise VideoError("打不开这个视频，可能是格式不支持：%s" % path)
    try:
        width = int(cap.get(cv.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv.CAP_PROP_FPS))
        frames = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
    finally:
        cap.release()
    if width <= 0 or height <= 0:
        raise VideoError("读不出视频的画面尺寸：%s" % path)
    if fps <= 0:
        raise VideoError("读不出视频的帧率：%s" % path)
    if frames <= 0:
        raise VideoError("读不出视频的帧数：%s" % path)
    return VideoInfo(width, height, fps, frames)


def read_image(path):
    """读图片。cv2.imread 在中文路径下会返回 None，这里改用 imdecode。"""
    cv = _cv2()
    try:
        buffer = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise VideoError("读不到图片：%s（%s）" % (path, exc))
    image = cv.imdecode(buffer, cv.IMREAD_COLOR)
    if image is None:
        raise VideoError("图片格式不正确：%s" % path)
    return image


def read_frame(path, index=0):
    """取出视频的某一帧（BGR），用于静态预览。"""
    cv = _cv2()
    cap = cv.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise VideoError("打不开这个视频：%s" % path)
    try:
        if index > 0:
            cap.set(cv.CAP_PROP_POS_FRAMES, int(index))
        ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        raise VideoError("读不到视频的第 %d 帧" % (index + 1))
    return frame


def encoder_available():
    """能写 mp4 就返回 (True, "")，否则返回 (False, 原因)。测试用它决定 SKIP。"""
    if cv2 is None:
        return False, OPENCV_HINT
    folder = tempfile.mkdtemp(prefix="video_probe_")
    path = os.path.join(folder, "probe.mp4")
    writer = None
    try:
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 20, (64, 48))
        if not writer.isOpened():
            return False, "OpenCV 无法创建 mp4（mp4v 编码器不可用）"
        for _ in range(3):
            writer.write(np.zeros((48, 64, 3), dtype=np.uint8))
        writer.release()
        writer = None
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return False, "OpenCV 写出的 mp4 是空文件（mp4v 编码器不可用）"
        probe(path)
        return True, ""
    except Exception as exc:            # noqa: BLE001 - 探测失败就当作编码器不可用
        return False, "OpenCV 视频编码不可用：%s" % exc
    finally:
        if writer is not None:
            writer.release()
        import shutil
        shutil.rmtree(folder, ignore_errors=True)


# ───────────── base64 容器 ─────────────

def capacity(frame_count):
    """这个视频最多能藏多少个 base64 字符（前 36 帧标定，每个字符 2 帧）。"""
    return max(0, (int(frame_count) - CALIBRATION_FRAMES) // FRAMES_PER_CHAR)


def payload_chars_for_bytes(size):
    """给定原始字节数，算出 base64 之后的字符数。"""
    return 4 * ((int(size) + 2) // 3)


def encode_bytes(data):
    return base64.b64encode(bytes(data)).decode("ascii")


def encode_text(text, encoding="utf-8"):
    return encode_bytes(text.encode(encoding))


def decode_payload(payload, encoding="utf-8"):
    """base64 文本还原成 bytes；encoding 为 None 时返回 bytes，否则返回文字。"""
    try:
        raw = base64.b64decode("".join(payload.split()).encode("ascii"), validate=True)
    except Exception as exc:            # noqa: BLE001 - 所有解码错误统一成中文提示
        raise VideoError("识别到的内容不是有效的 base64：%s" % exc)
    if encoding is None:
        return raw
    try:
        return raw.decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        raise VideoError("按 %s 解码失败，换一种编码再试：%s" % (encoding, exc))


# ───────────── 帧序列：方向表与粘贴 ─────────────

def build_schedule(payload, amplitude=2):
    """把 base64 文本变成每一帧的 (dx, dy) 位移，长度 = 36 + 2 * 字符数。"""
    amplitude = int(amplitude)
    if amplitude < 0:
        raise VideoError("振幅不能是负数")
    if amplitude == 0:
        raise VideoError("振幅为 0 时 logo 不动，藏不了信息，请把振幅调到 1 以上")
    if not payload:
        raise VideoError("要藏的内容是空的")
    schedule = []
    for _ in range(CALIBRATION_FRAMES // len(CALIBRATION_DIRECTIONS)):
        for direction in CALIBRATION_DIRECTIONS:
            schedule.append((direction[0] * amplitude, direction[1] * amplitude))
    for char in payload:
        directions = BASE64_TABLE.get(char)
        if directions is None:
            raise VideoError("内容里出现了 base64 不认识的字符：%r" % char)
        for direction in directions:
            schedule.append((direction[0] * amplitude, direction[1] * amplitude))
    return schedule


def _as_bgr(image):
    cv = _cv2()
    if image is None:
        raise VideoError("没有读到图片")
    if image.ndim == 2:
        return cv.cvtColor(image, cv.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 4:
        return cv.cvtColor(image, cv.COLOR_BGRA2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image
    raise VideoError("不支持的图片形状：%r" % (image.shape,))


def process_logo(logo, zoom=1.0, mode=MODE_THRESHOLD, threshold=230):
    """抠出 logo 主体。返回 (logo_fg, mask)，两者都随 zoom 缩放。

    与原版 process_logo_img_according_to_parameters 的四种方式一致：
    背景阈值、Otsu 亮部、Otsu 暗部、原图（不抠图，整块覆盖）。
    """
    cv = _cv2()
    logo = _as_bgr(logo)
    try:
        zoom = float(zoom)
    except (TypeError, ValueError):
        raise VideoError("logo 缩放比例必须是数字")
    if zoom <= 0:
        raise VideoError("logo 缩放比例必须大于 0")
    interpolation = cv.INTER_AREA if zoom <= 1.0 else cv.INTER_CUBIC
    resized = cv.resize(logo, None, fx=zoom, fy=zoom, interpolation=interpolation)
    rows, cols = resized.shape[:2]
    if rows < 2 or cols < 2:
        raise VideoError("logo 缩放后太小，请把缩放比例调大")
    if mode == MODE_ORIGIN:
        return resized, np.zeros((rows, cols), dtype=np.uint8)
    gray = cv.cvtColor(resized, cv.COLOR_BGR2GRAY)
    if mode == MODE_THRESHOLD:
        try:
            threshold = int(threshold)
        except (TypeError, ValueError):
            raise VideoError("背景阈值必须是 0~255 的整数")
        if not 0 <= threshold <= 255:
            raise VideoError("背景阈值必须是 0~255 的整数")
        _, mask = cv.threshold(gray, threshold, 255, cv.THRESH_BINARY)
    elif mode in (MODE_OTSU_BRIGHT, MODE_OTSU_DARK):
        _, mask = cv.threshold(gray, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)
        if mode == MODE_OTSU_BRIGHT:
            mask = cv.bitwise_not(mask)
    else:
        raise VideoError("不认识的抠图方式：%r" % (mode,))
    mask = np.ascontiguousarray(mask, dtype=np.uint8)
    foreground = cv.bitwise_and(resized, resized, mask=cv.bitwise_not(mask))
    return foreground, mask


def roi_box(bg_rows, bg_cols, logo_rows, logo_cols, center_x, center_y):
    """原版 Tools.process_roi：logo 中心点与外框的换算，允许 logo 超出画面。"""
    if bg_cols - math.floor(logo_cols / 2) < center_x < math.ceil(logo_cols / 2):
        logo_start_x = math.ceil(logo_cols / 2) - center_x
        logo_end_x = logo_start_x + bg_cols
        roi_start_x, roi_end_x = 0, bg_cols
    elif center_x < math.ceil(logo_cols / 2):
        logo_start_x = math.ceil(logo_cols / 2) - center_x
        logo_end_x = logo_cols
        roi_start_x, roi_end_x = 0, center_x + math.floor(logo_cols / 2)
    elif center_x > bg_cols - math.floor(logo_cols / 2):
        logo_start_x = 0
        logo_end_x = math.ceil(logo_cols / 2) + bg_cols - center_x
        roi_start_x, roi_end_x = center_x - math.ceil(logo_cols / 2), bg_cols
    else:
        logo_start_x = 0
        logo_end_x = logo_cols
        roi_start_x = center_x - math.ceil(logo_cols / 2)
        roi_end_x = center_x + math.floor(logo_cols / 2)
    if bg_rows - math.floor(logo_rows / 2) < center_y < math.ceil(logo_rows / 2):
        logo_start_y = math.ceil(logo_rows / 2) - center_y
        logo_end_y = logo_start_y + bg_rows
        roi_start_y, roi_end_y = 0, bg_rows
    elif center_y < math.ceil(logo_rows / 2):
        logo_start_y = math.ceil(logo_rows / 2) - center_y
        logo_end_y = logo_rows
        roi_start_y, roi_end_y = 0, center_y + math.floor(logo_rows / 2)
    elif center_y > bg_rows - math.floor(logo_rows / 2):
        logo_start_y = 0
        logo_end_y = math.ceil(logo_rows / 2) + bg_rows - center_y
        roi_start_y, roi_end_y = center_y - math.ceil(logo_rows / 2), bg_rows
    else:
        logo_start_y = 0
        logo_end_y = logo_rows
        roi_start_y = center_y - math.ceil(logo_rows / 2)
        roi_end_y = center_y + math.floor(logo_rows / 2)
    return (int(logo_start_x), int(logo_end_x), int(roi_start_x), int(roi_end_x),
            int(logo_start_y), int(logo_end_y), int(roi_start_y), int(roi_end_y))


def paste_logo(frame, logo_fg, mask, center_x, center_y):
    """把抠好的 logo 贴到帧上（原地修改），越界部分自动裁掉。"""
    cv = _cv2()
    bg_rows, bg_cols = frame.shape[:2]
    logo_rows, logo_cols = logo_fg.shape[:2]
    box = roi_box(bg_rows, bg_cols, logo_rows, logo_cols, int(center_x), int(center_y))
    logo_start_x, logo_end_x, roi_start_x, _roi_end_x, \
        logo_start_y, logo_end_y, roi_start_y, _roi_end_y = box
    width = min(logo_end_x, logo_cols) - logo_start_x
    height = min(logo_end_y, logo_rows) - logo_start_y
    if width <= 0 or height <= 0:
        return frame
    roi = frame[roi_start_y:roi_start_y + height, roi_start_x:roi_start_x + width]
    foreground = logo_fg[logo_start_y:logo_start_y + height, logo_start_x:logo_start_x + width]
    covered = mask[logo_start_y:logo_start_y + height, logo_start_x:logo_start_x + width]
    background = cv.bitwise_and(roi, roi, mask=covered)
    frame[roi_start_y:roi_start_y + height, roi_start_x:roi_start_x + width] = \
        cv.add(background, foreground)
    return frame


# ───────────── 从帧里找 logo ─────────────

def _search_box(frame_shape, region):
    height, width = frame_shape[:2]
    x, y, box_width, box_height = [int(value) for value in region]
    if box_width <= 2 or box_height <= 2:
        raise VideoError("框选区域太小了，请把 logo 完整框住")
    left = max(x - SEARCH_MARGIN, 0)
    top = max(y - SEARCH_MARGIN, 0)
    right = min(x + box_width + SEARCH_MARGIN, width)
    bottom = min(y + box_height + SEARCH_MARGIN, height)
    if right - left < box_width or bottom - top < box_height:
        raise VideoError("框选区域超出画面了，请重新框选")
    return left, top, right, bottom


def find_logo_position(frame, template, region):
    """在 frame 的 region（外扩 10 像素）里找 template，返回模板中心坐标。

    原版用 pyautogui.locate 做模板匹配，这里换成 cv2.matchTemplate，
    匹配度低于 MIN_MATCH_SCORE 时返回 None。
    """
    cv = _cv2()
    if template is None or template.size == 0:
        raise VideoError("logo 模板是空的")
    left, top, right, bottom = _search_box(frame.shape, region)
    area = frame[top:bottom, left:right]
    if area.shape[0] < template.shape[0] or area.shape[1] < template.shape[1]:
        raise VideoError("框选区域太小，装不下 logo 模板")
    result = cv.matchTemplate(area, template, cv.TM_CCOEFF_NORMED)
    _, score, _, location = cv.minMaxLoc(result)
    if not np.isfinite(score):
        result = cv.matchTemplate(area, template, cv.TM_SQDIFF_NORMED)
        worst, _, worst_location, _ = cv.minMaxLoc(result)
        score = 1.0 - worst
        location = worst_location
    if score < MIN_MATCH_SCORE:
        return None
    return (int(left + location[0] + template.shape[1] // 2),
            int(top + location[1] + template.shape[0] // 2))


# ───────────── 位置 → 方向 → base64 ─────────────

def direction_means(positions):
    """前 36 帧里，9 个方位各出现 4 次，取平均作为该方位的基准位置。"""
    if len(positions) < CALIBRATION_FRAMES:
        raise VideoError("视频里有效帧太少，至少需要 %d 帧才能完成定位" % CALIBRATION_FRAMES)
    means = []
    for index in range(len(CALIBRATION_DIRECTIONS)):
        sample = [positions[frame] for frame in range(CALIBRATION_FRAMES) if frame % 9 == index]
        means.append((sum(point[0] for point in sample) / float(len(sample)),
                      sum(point[1] for point in sample) / float(len(sample))))
    return means


def nearest_direction(position, means):
    """离哪个方位最近。距离相同按原版顺序取靠前的那个。"""
    best = 0
    best_distance = (position[0] - means[0][0]) ** 2 + (position[1] - means[0][1]) ** 2
    for index in range(1, len(CALIBRATION_DIRECTIONS)):
        distance = (position[0] - means[index][0]) ** 2 + (position[1] - means[index][1]) ** 2
        if distance < best_distance:
            best = index
            best_distance = distance
    return CALIBRATION_DIRECTIONS[best]


def payload_from_positions(positions):
    """位置序列还原 base64 文本，返回 (文本, 无法判定的字符数)。

    遇到 (0, 0)、(0, 0) 这对方向就停止；表里没有的方向对记为 '?'。
    """
    means = direction_means(positions)
    directions = [nearest_direction(point, means) for point in positions[CALIBRATION_FRAMES:]]
    chars = []
    unknown = 0
    for index in range(0, len(directions) - 1, 2):
        char = INVERSE_TABLE.get((directions[index], directions[index + 1]))
        if char is None:
            chars.append("?")
            unknown += 1
        elif char == "":
            break
        else:
            chars.append(char)
    return "".join(chars), unknown


# ───────────── 整段视频 ─────────────

def _normalise_region(region, frame_shape):
    height, width = frame_shape[:2]
    try:
        x, y, box_width, box_height = [int(value) for value in region]
    except (TypeError, ValueError):
        raise VideoError("框选区域格式不对，应该是 (x, y, 宽, 高)")
    if x < 0 or y < 0 or box_width <= 2 or box_height <= 2:
        raise VideoError("框选区域太小了，请把 logo 完整框住")
    if x + box_width > width or y + box_height > height:
        raise VideoError("框选区域超出画面了，请重新框选")
    return x, y, box_width, box_height


def read_video_payload(video_path, region, report=None):
    """从视频里读回 base64 文本。region 是用户在画面上框住 logo 的 (x, y, 宽, 高)。"""
    cv = _cv2()
    info = probe(video_path)
    cap = cv.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        raise VideoError("打不开这个视频：%s" % video_path)
    positions = []
    means = None
    frames_read = 0
    misses = 0
    try:
        ok, frame = cap.read()
        if not ok or frame is None:
            raise VideoError("读不到视频的第一帧")
        x, y, box_width, box_height = _normalise_region(region, frame.shape)
        template = np.ascontiguousarray(frame[y:y + box_height, x:x + box_width])
        total = max(int(info.frames), 1)
        while ok:
            position = find_logo_position(frame, template, (x, y, box_width, box_height))
            if position is None:
                misses += 1
                if not positions:
                    raise VideoError("在第一帧就找不到 logo，请重新框选 logo 的位置")
                if misses >= 5:
                    raise VideoError("连续 5 帧找不到 logo，请重新框选，或者换背景更简单的视频")
                position = positions[-1]
            else:
                misses = 0
            positions.append(position)
            frames_read += 1
            if len(positions) == CALIBRATION_FRAMES:
                means = direction_means(positions)
            if (means is not None and len(positions) > CALIBRATION_FRAMES
                    and (len(positions) - CALIBRATION_FRAMES) % FRAMES_PER_CHAR == 0):
                pair = (nearest_direction(positions[-2], means),
                        nearest_direction(positions[-1], means))
                if INVERSE_TABLE.get(pair) == "":
                    break
            if report is not None and frames_read % 5 == 0:
                report(min(99, int(frames_read * 100 / total)),
                       "正在识别第 %d 帧" % frames_read)
            ok, frame = cap.read()
    finally:
        cap.release()
    if report is not None:
        report(100, "识别完成，共读取 %d 帧" % frames_read)
    payload, unknown = payload_from_positions(positions)
    return ReadResult(payload=payload, unknown=unknown, frames_read=frames_read,
                      region=(x, y, box_width, box_height))


def _has_audio_stream(path):
    exe = _ffmpeg()
    process = subprocess.run(
        [exe, "-hide_banner", "-i", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace")
    output = (process.stderr or "") + (process.stdout or "")
    return "Audio:" in output


def _mux_audio(silent_video, source_video, output_path):
    """把原视频的音轨原样搬到新视频里。带 -c copy，不重新编码视频。"""
    exe = _ffmpeg()
    base = [exe, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(silent_video), "-i", str(source_video),
            "-map", "0:v:0", "-map", "1:a:0?"]
    attempts = (
        base + ["-c", "copy", "-shortest", str(output_path)],
        base + ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", str(output_path)],
    )
    for command in attempts:
        process = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace")
        if process.returncode == 0 and os.path.isfile(str(output_path)):
            return True
    raise VideoError("合并音轨失败：%s" % ((process.stderr or "").strip() or "ffmpeg 返回错误"))


def write_video(video_path, logo, payload, output_path, center,
                amplitude=2, zoom=1.0, mode=MODE_THRESHOLD, threshold=230, report=None):
    """把 base64 文本写进视频，返回 WriteResult。

    logo 可以是图片路径，也可以是 numpy 图片。center 是 logo 中心点 (x, y)。
    输出统一是 mp4，原视频有音轨时会用 ffmpeg 原样搬过去。
    """
    cv = _cv2()
    schedule = build_schedule(payload, amplitude)
    info = probe(video_path)
    if len(schedule) > info.frames:
        raise VideoError(
            "视频太短：这个视频最多藏 %d 个 base64 字符，当前内容需要 %d 个。"
            "换更长的视频，或者减少要藏的内容。" % (capacity(info.frames), len(payload)))
    if isinstance(logo, (str, bytes, os.PathLike)):
        logo_image = read_image(logo)
    else:
        logo_image = logo
    logo_image = _as_bgr(logo_image)
    try:
        center_x, center_y = int(center[0]), int(center[1])
    except (TypeError, ValueError, IndexError):
        raise VideoError("logo 中心点格式不对，应该是 (x, y)")
    if not 0 <= center_x <= info.width or not 0 <= center_y <= info.height:
        raise VideoError("logo 中心点 (%d, %d) 超出画面 %d×%d"
                         % (center_x, center_y, info.width, info.height))
    foreground, mask = process_logo(logo_image, zoom, mode, threshold)
    if foreground.shape[1] > info.width or foreground.shape[0] > info.height:
        raise VideoError("logo 缩放后比画面还大（%d×%d），请调小缩放比例"
                         % (foreground.shape[1], foreground.shape[0]))

    output = Path(str(output_path))
    if output.suffix.lower() != OUTPUT_SUFFIX:
        output = output.with_suffix(OUTPUT_SUFFIX)
    if output.parent and not output.parent.exists():
        output.parent.mkdir(parents=True, exist_ok=True)
    has_audio = _has_audio_stream(video_path)

    handle, silent_path = tempfile.mkstemp(suffix=OUTPUT_SUFFIX, dir=str(output.parent))
    os.close(handle)
    cap = cv.VideoCapture(str(video_path))
    writer = None
    try:
        if not cap.isOpened():
            raise VideoError("打不开这个视频：%s" % video_path)
        writer = cv.VideoWriter(silent_path, cv.VideoWriter_fourcc(*"mp4v"),
                                info.fps, (info.width, info.height))
        if not writer.isOpened():
            raise VideoError("无法创建输出视频（mp4v 编码器不可用），请确认 opencv-python 装完整")
        index = 0
        total = max(len(schedule), 1)
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame.shape[1] != info.width or frame.shape[0] != info.height:
                frame = cv.resize(frame, (info.width, info.height))
            shift = schedule[index] if index < len(schedule) else (0, 0)
            paste_logo(frame, foreground, mask, center_x + shift[0], center_y + shift[1])
            writer.write(frame)
            index += 1
            if report is not None and (index % 5 == 0 or index == len(schedule)):
                report(min(85, int(index * 85 / total)),
                       "正在写入第 %d 帧" % index)
        writer.release()
        writer = None
        if index < len(schedule):
            raise VideoError("视频实际只有 %d 帧，比需要的 %d 帧少，信息没写完"
                             % (index, len(schedule)))
        if report is not None:
            report(90, "正在合并原视频音轨…" if has_audio else "正在保存视频…")
        if has_audio:
            try:
                _mux_audio(silent_path, video_path, output)
            except VideoError:
                if os.path.exists(str(output)):
                    try:
                        os.remove(str(output))
                    except OSError:
                        pass
                raise
            try:
                os.remove(silent_path)
            except OSError:
                pass
        else:
            os.replace(silent_path, output)
        if report is not None:
            report(100, "写入完成")
        return WriteResult(output=output, frames=index, payload_chars=len(payload),
                           audio=has_audio, seconds=info.seconds)
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if os.path.exists(silent_path):
            try:
                os.remove(silent_path)
            except OSError:
                pass
