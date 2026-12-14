# -*- coding: utf-8 -*-
"""视频页共用的小部件：视频预览、日志、进度条与格式提示。

PySide6 的 QtMultimedia 属于附加模块，装的是 Essentials 时没有它。
这里先试 QMediaPlayer + QVideoWidget；导入失败就用 QLabel + QPixmap 做静态帧预览，
用帧滑块逐帧看画面。
"""
import time
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QProgressBar, QSlider, QVBoxLayout, QWidget,
)

try:                                    # pragma: no cover - 取决于本机装的是哪个 PySide6 包
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    MULTIMEDIA = True
except ImportError:                     # pragma: no cover
    MULTIMEDIA = False

from app.core import video
from app.theme import C, R, SPACE
from app.widgets import ImagePreview, TextArea, make_button

VIDEO_FILTER = "视频 (*.mp4 *.avi *.mov *.mkv *.wmv *.m4v);;所有文件 (*.*)"
IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*.*)"

MODE_ITEMS = (
    ("背景阈值", video.MODE_THRESHOLD),
    ("Otsu 亮部", video.MODE_OTSU_BRIGHT),
    ("Otsu 暗部", video.MODE_OTSU_DARK),
    ("原图", video.MODE_ORIGIN),
)


def format_seconds(seconds):
    seconds = max(0, int(round(float(seconds))))
    return "%d 分 %02d 秒" % (seconds // 60, seconds % 60)


def format_bytes(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024.0


def make_progress_bar():
    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(0)
    bar.setTextVisible(True)
    bar.setVisible(False)
    bar.setStyleSheet(
        "QProgressBar { background: %(muted)s; border: 1px solid %(border)s;"
        " border-radius: %(radius)dpx; text-align: center; color: %(text_muted)s; max-height: 16px; }"
        "QProgressBar::chunk { background: %(accent)s; border-radius: %(radius)dpx; }"
        % {"muted": C.surface_muted, "border": C.border, "radius": R["control"],
           "text_muted": C.text_muted, "accent": C.accent})
    return bar


class LogArea(TextArea):
    """带时间戳、自动滚到底部的只读日志。"""

    def __init__(self, height=110, parent=None):
        super().__init__(height, read_only=True, parent=parent)
        self.setMaximumBlockCount(500)

    def log(self, text):
        self.appendPlainText("%s %s" % (time.strftime("[%H:%M:%S]"), text))
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())


class VideoPreview(QWidget):
    """视频预览。装了 QtMultimedia 就真播放，否则退回静态帧预览。"""

    def __init__(self, height=230, parent=None):
        super().__init__(parent)
        self._path = None
        self.info = None
        self._screen_height = height

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        if MULTIMEDIA:                  # pragma: no cover - 本机没有 QtMultimedia
            self.screen = QVideoWidget()
            self.screen.setMinimumHeight(height)
            self.screen.setMaximumHeight(height)
            layout.addWidget(self.screen)

            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.screen)
            self.player.positionChanged.connect(self._on_position)
            self.player.durationChanged.connect(self._on_duration)
            self.player.playbackStateChanged.connect(self._on_state)
            self.player.errorOccurred.connect(self._on_error)

            controls = QHBoxLayout()
            controls.setSpacing(SPACE["sm"])
            self.play_button = make_button("播放", "ghost", self._toggle)
            controls.addWidget(self.play_button)
            self.position = QSlider(Qt.Orientation.Horizontal)
            self.position.setRange(0, 0)
            self.position.sliderMoved.connect(self.player.setPosition)
            controls.addWidget(self.position, 1)
            self.time_label = QLabel("0:00 / 0:00")
            self.time_label.setObjectName("Faint")
            controls.addWidget(self.time_label)
            holder = QWidget()
            holder.setLayout(controls)
            layout.addWidget(holder)
        else:
            self.screen = ImagePreview(height, "选择视频后在这里预览")
            layout.addWidget(self.screen)
            self.frame_slider = QSlider(Qt.Orientation.Horizontal)
            self.frame_slider.setRange(0, 0)
            self.frame_slider.setEnabled(False)
            self.frame_slider.valueChanged.connect(self._show_frame)
            layout.addWidget(self.frame_slider)

        self.caption = QLabel("尚未选择视频")
        self.caption.setObjectName("Faint")
        layout.addWidget(self.caption)

    # ── 对外 ──

    def load(self, path):
        self.clear()
        if MULTIMEDIA:                  # pragma: no cover
            self._path = str(path)
            self.player.setSource(QUrl.fromLocalFile(self._path))
            self.player.pause()
            self.caption.setText(Path(path).name)
            return True
        try:
            self.info = video.probe(path)
        except video.VideoError as exc:
            self.caption.setText(str(exc))
            return False
        self._path = str(path)
        self.frame_slider.blockSignals(True)
        self.frame_slider.setRange(0, max(0, self.info.frames - 1))
        self.frame_slider.setValue(0)
        self.frame_slider.setEnabled(True)
        self.frame_slider.blockSignals(False)
        return self._show_frame(0)

    def clear(self):
        self._path = None
        self.info = None
        if MULTIMEDIA:                  # pragma: no cover
            self.player.stop()
            self.player.setSource(QUrl())
            self.play_button.setText("播放")
            self.position.setRange(0, 0)
            self.time_label.setText("0:00 / 0:00")
        else:
            self.screen.clear_image()
            self.frame_slider.blockSignals(True)
            self.frame_slider.setRange(0, 0)
            self.frame_slider.setValue(0)
            self.frame_slider.setEnabled(False)
            self.frame_slider.blockSignals(False)
        self.caption.setText("尚未选择视频")

    # ── 静态预览 ──

    def _show_frame(self, index):
        if not self._path:
            return False
        try:
            frame = video.read_frame(self._path, int(index))
        except video.VideoError as exc:
            self.screen.clear_image()
            self.caption.setText(str(exc))
            return False
        self.screen.set_array(frame)
        info = self.info
        self.caption.setText("%s · 第 %d / %d 帧 · %d×%d · %.1f fps"
                             % (Path(self._path).name, index + 1, info.frames,
                                info.width, info.height, info.fps))
        return True

    # ── QtMultimedia 分支 ──

    def _toggle(self):                  # pragma: no cover
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _on_state(self, state):         # pragma: no cover
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("暂停" if playing else "播放")

    def _on_duration(self, duration):   # pragma: no cover
        self.position.setRange(0, max(0, int(duration)))

    def _on_position(self, position):   # pragma: no cover
        if not self.position.isSliderDown():
            self.position.setValue(int(position))
        total = self.player.duration()
        self.time_label.setText("%s / %s" % (_clock(position), _clock(total)))

    def _on_error(self, *_):            # pragma: no cover
        self.caption.setText("QtMultimedia 播放不了这个视频，可以换 mp4 再试")


def _clock(milliseconds):
    seconds = max(0, int(milliseconds) // 1000)
    return "%d:%02d" % (seconds // 60, seconds % 60)
