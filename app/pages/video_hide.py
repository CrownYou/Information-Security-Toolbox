# -*- coding: utf-8 -*-
"""视频 Logo 振动法 · 写入页。"""
import os
import time
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QSpinBox, QWidget,
)

from app.core import video
from app.pages.base import PageBase
from app.pages.video_common import (
    IMAGE_FILTER, MODE_ITEMS, VIDEO_FILTER, LogArea, VideoPreview,
    format_seconds, make_progress_bar,
)
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    ImagePreview, PathField, PickImageView, TextArea, form_row, hint,
    make_button, slider_row,
)


def _holder(layout):
    widget = QWidget()
    widget.setLayout(layout)
    return widget


class VideoHidePage(PageBase):
    write_progress = Signal(int, str)   # 百分比、说明

    def __init__(self):
        super().__init__(
            "视频 Logo 振动法 · 写入",
            "把文字或文件编成 logo 的上下左右抖动，逐帧写进视频。关掉声音来看，"
            "画面里只有 logo 在轻微震动，信息就藏在震动的方向里。")

        self._info = None
        self._frame = None
        self._payload_bytes = 0

        self._build_media_card()
        self._build_parameter_card()
        self._build_content_card()
        self._build_log_card()

        self.write_progress.connect(self._on_write_progress)
        self.video.edit.textChanged.connect(self._load_video)
        self.logo.edit.textChanged.connect(self._logo_changed)
        self.picker.pointPicked.connect(self._point_picked)
        self.center_x.valueChanged.connect(self._center_changed)
        self.center_y.valueChanged.connect(self._center_changed)
        self.zoom.valueChanged.connect(lambda _: self._refresh_preview())
        self.mode.currentTextChanged.connect(self._mode_changed)
        self.threshold.valueChanged.connect(lambda _: self._refresh_preview())
        self.content_mode.currentTextChanged.connect(self._sync_content_mode)
        self.encoding.currentTextChanged.connect(lambda _: self._update_capacity())
        self.text.textChanged.connect(self._update_capacity)
        self.file.edit.textChanged.connect(self._update_capacity)
        self.amplitude.valueChanged.connect(lambda _: self._update_capacity())
        self._sync_content_mode()
        self._mode_changed()

    # ───────────── 卡片 ─────────────

    def _build_media_card(self):
        card = self.add_card("① 视频、logo 与位置")
        self.video = PathField("背景视频（mp4 最稳）", file_filter=VIDEO_FILTER)
        self.logo = PathField("logo 图片（深色主体 + 浅色背景最好抠）", file_filter=IMAGE_FILTER)
        card.add(self.video)
        card.add(self.logo)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(SPACE["sm"])
        self.preview = VideoPreview(220)
        self.logo_preview = ImagePreview(220, "logo 预览")
        preview_row.addWidget(self.preview, 3)
        preview_row.addWidget(self.logo_preview, 2)
        card.add(_holder(preview_row))

        card.add(hint("在下面的画面上点一下，就能把 logo 中心放到那个位置；红框是 logo 的大致范围。"))
        self.picker = PickImageView(360, "载入视频后在这里点一下，设置 logo 中心")
        card.add(self.picker)

        center_row = QHBoxLayout()
        center_row.setSpacing(SPACE["sm"])
        label = QLabel("logo 中心")
        label.setObjectName("SectionLabel")
        center_row.addWidget(label)
        self.center_x = QSpinBox()
        self.center_x.setObjectName("CompactSpin")
        self.center_x.setRange(0, 9999)
        center_row.addWidget(self.center_x)
        center_row.addWidget(QLabel("X"))
        self.center_y = QSpinBox()
        self.center_y.setObjectName("CompactSpin")
        self.center_y.setRange(0, 9999)
        center_row.addWidget(self.center_y)
        center_row.addWidget(QLabel("Y"))
        center_row.addWidget(hint("单位：像素，左上角是原点"))
        center_row.addStretch(1)
        card.add(_holder(center_row))

    def _build_parameter_card(self):
        card = self.add_card("② 隐写参数")
        amplitude_holder, self.amplitude = slider_row("logo 振幅", 0, 5, 2, " 像素")
        card.add(amplitude_holder)

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.zoom = QSpinBox()
        self.zoom.setRange(20, 400)
        self.zoom.setSingleStep(10)
        self.zoom.setValue(100)
        self.zoom.setSuffix(" %")
        row.addWidget(form_row("logo 缩放", self.zoom), 1)

        self.mode = QComboBox()
        for title, _value in MODE_ITEMS:
            self.mode.addItem(title)
        row.addWidget(form_row("抠图方式", self.mode), 1)

        self.threshold = QSpinBox()
        self.threshold.setRange(0, 255)
        self.threshold.setValue(230)
        self.threshold_row = form_row("背景阈值", self.threshold)
        row.addWidget(self.threshold_row, 1)
        card.add(_holder(row))

        self.capacity_label = QLabel("载入视频后显示能藏多少内容")
        self.capacity_label.setWordWrap(True)
        self.capacity_label.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.capacity_label)
        card.add(hint("前 36 帧只做定位：9 个方位各重复 4 次。之后每个 base64 字符占 2 帧，"
                      "读的时候按方向查表还原。振幅为 0 时 logo 不动，藏不了信息。"))

    def _build_content_card(self):
        card = self.add_card("③ 要隐藏的内容")
        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.content_mode = QComboBox()
        self.content_mode.addItems(("文字", "文件"))
        row.addWidget(form_row("隐写对象", self.content_mode), 1)
        self.encoding = QComboBox()
        self.encoding.addItems(("utf-8", "gbk"))
        self.encoding_row = form_row("文字编码", self.encoding)
        row.addWidget(self.encoding_row, 1)
        row.addStretch(1)
        card.add(_holder(row))

        self.text = TextArea(110)
        self.text.setPlaceholderText("要藏进视频的文字")
        card.add(self.text)

        self.file = PathField("要隐藏的文件")
        card.add(self.file)

        self.need_label = QLabel("等待输入")
        self.need_label.setWordWrap(True)
        self.need_label.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.need_label)

        self.out_dir = PathField("输出目录（留空保存到视频旁边）", folder=True)
        card.add(self.out_dir)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.write_button = make_button("写入视频", "primary", self._write)
        actions.addWidget(self.write_button)
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        card.add(_holder(actions))

        self.bar = make_progress_bar()
        card.add(self.bar)
        self.status = QLabel("等待开始")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.status)
        card.add(hint("输出文件：<视频名>_WithLogo_<时间>.mp4，原视频的音轨会一起搬过来。"
                      "视频后半段没有信息，logo 会停下不动。"))

    def _build_log_card(self):
        card = self.add_card("④ 运行日志")
        self.log_area = LogArea(120)
        card.add(self.log_area)
        actions = QHBoxLayout()
        actions.addWidget(make_button("清空日志", "ghost", self.log_area.clear))
        actions.addStretch(1)
        card.add(_holder(actions))

    # ───────────── 素材与预览 ─────────────

    def _load_video(self):
        path = self.video.path()
        self._info = None
        self._frame = None
        self.picker.clear_image()
        if not path or not Path(path).is_file():
            self.preview.clear()
            self.capacity_label.setText("载入视频后显示能藏多少内容")
            self._update_capacity()
            return
        self.preview.load(path)
        try:
            self._info = video.probe(path)
            self._frame = video.read_frame(path, 0)
        except video.VideoError as exc:
            self._say(self.status, str(exc), C.danger)
            self.log_area.log(str(exc))
            self._update_capacity()
            return
        self.center_x.blockSignals(True)
        self.center_y.blockSignals(True)
        self.center_x.setRange(0, self._info.width)
        self.center_y.setRange(0, self._info.height)
        self.center_x.setValue(self._info.width // 2)
        self.center_y.setValue(self._info.height // 2)
        self.center_x.blockSignals(False)
        self.center_y.blockSignals(False)
        self._refresh_preview()
        self._update_capacity()
        self.log_area.log("载入视频：%s（%d×%d，%.1f fps，%d 帧，%s）"
                          % (Path(path).name, self._info.width, self._info.height,
                             self._info.fps, self._info.frames,
                             format_seconds(self._info.seconds)))

    def _logo_changed(self):
        path = self.logo.path()
        if path and Path(path).is_file():
            self.logo_preview.set_image(path)
        else:
            self.logo_preview.clear_image()
        self._refresh_preview()

    def _refresh_preview(self):
        if self._frame is None:
            return
        frame = self._frame.copy()
        logo_path = self.logo.path()
        if logo_path and Path(logo_path).is_file():
            try:
                logo_image = video.read_image(logo_path)
                foreground, mask = video.process_logo(
                    logo_image, self.zoom.value() / 100.0,
                    self._mode_value(), self.threshold.value())
                video.paste_logo(frame, foreground, mask,
                                 self.center_x.value(), self.center_y.value())
            except video.VideoError as exc:
                self._say(self.status, "预览失败：%s" % exc, C.warning)
        self.picker.set_array(frame)
        self.picker.set_point(self.center_x.value(), self.center_y.value())

    def _point_picked(self, x, y, _button):
        self.center_x.blockSignals(True)
        self.center_y.blockSignals(True)
        self.center_x.setValue(x)
        self.center_y.setValue(y)
        self.center_x.blockSignals(False)
        self.center_y.blockSignals(False)
        self._refresh_preview()

    def _center_changed(self, _value):
        self._refresh_preview()

    def _mode_value(self):
        index = max(0, self.mode.currentIndex())
        return MODE_ITEMS[index][1]

    def _mode_changed(self, *_):
        self.threshold_row.setVisible(self._mode_value() == video.MODE_THRESHOLD)
        self._refresh_preview()

    def _sync_content_mode(self, *_):
        is_text = self.content_mode.currentText() == "文字"
        self.text.setVisible(is_text)
        self.encoding_row.setVisible(is_text)
        self.file.setVisible(not is_text)
        self._update_capacity()

    # ───────────── 容量 ─────────────

    def _input_size(self):
        """返回要藏内容的原始字节数；没填好时返回 None。"""
        if self.content_mode.currentText() == "文件":
            path = self.file.path()
            if not path or not Path(path).is_file():
                return None
            try:
                return os.path.getsize(path)
            except OSError:
                return None
        text = self.text.text()
        if not text:
            return None
        try:
            return len(text.encode(self.encoding.currentText()))
        except UnicodeEncodeError:
            return None

    def _update_capacity(self, *_):
        size = self._input_size()
        self._payload_bytes = size or 0
        needed = video.payload_chars_for_bytes(size) if size else 0
        if self._info is None:
            if needed:
                self.need_label.setText("当前内容 %d 字节，载入视频后检查容量" % size)
            else:
                self.need_label.setText("等待输入")
            self.need_label.setStyleSheet("color: %s;" % C.text_muted)
            return
        available = video.capacity(self._info.frames)
        self.capacity_label.setText(
            "这个视频 %d 帧，可藏 %d 个 base64 字符（约 %d 字节）"
            % (self._info.frames, available, available * 3 // 4))
        if not needed:
            self.need_label.setText("这个视频可藏 %d 个 base64 字符（约 %d 字节）"
                                    % (available, available * 3 // 4))
            self.need_label.setStyleSheet("color: %s;" % C.text_muted)
            return
        ok = needed <= available
        self.need_label.setText(
            "当前内容 %d 字节，需要 %d / %d 个 base64 字符%s"
            % (size, needed, available, "" if ok else "，超出容量，换更长的视频"))
        self.need_label.setStyleSheet("color: %s;" % (C.success if ok else C.danger))

    # ───────────── 写入 ─────────────

    def _content(self):
        if self.content_mode.currentText() == "文件":
            return "文件", self.file.path(), None
        return "文字", self.text.text(), self.encoding.currentText()

    def _write(self):
        video_path = self.video.path()
        logo_path = self.logo.path()
        if not video_path or not Path(video_path).is_file():
            self._say(self.status, "请先选择一个存在的视频", C.danger)
            return
        if not logo_path or not Path(logo_path).is_file():
            self._say(self.status, "请先选择一个存在的 logo 图片", C.danger)
            return
        kind, value, encoding = self._content()
        if not value:
            self._say(self.status, "请先输入要隐藏的文字或选择文件", C.danger)
            return
        if kind == "文件" and not Path(value).is_file():
            self._say(self.status, "要隐藏的文件不存在：%s" % value, C.danger)
            return
        if self.amplitude.value() == 0:
            self._say(self.status, "振幅为 0 时 logo 不动，藏不了信息", C.danger)
            return
        if self._info is None:
            self._load_video()
        if self._info is None:
            self._say(self.status, "读不出视频信息，无法写入", C.danger)
            return
        if self._payload_bytes and video.payload_chars_for_bytes(self._payload_bytes) > \
                video.capacity(self._info.frames):
            self._say(self.status, "内容超出这个视频的容量，换更长的视频或减少内容", C.danger)
            return

        out_dir = self.out_dir.path() or os.path.dirname(os.path.abspath(video_path))
        stamp = time.strftime("%Y%m%d_%H%M%S")
        output = os.path.join(out_dir, "%s_WithLogo_%s.mp4"
                              % (Path(video_path).stem[:24], stamp))
        center = (self.center_x.value(), self.center_y.value())
        amplitude = self.amplitude.value()
        zoom = self.zoom.value() / 100.0
        mode = self._mode_value()
        threshold = self.threshold.value()

        self._set_busy(True)
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self._say(self.status, "正在写入，视频越长越慢…")
        self.log_area.log("开始写入：%s → %s" % (Path(video_path).name, output))

        def work():
            if kind == "文件":
                with open(value, "rb") as stream:
                    payload = video.encode_bytes(stream.read())
            else:
                payload = video.encode_text(value, encoding)
            return video.write_video(
                video_path, logo_path, payload, output, center,
                amplitude=amplitude, zoom=zoom, mode=mode, threshold=threshold,
                report=lambda percent, text: self.write_progress.emit(percent, text))

        run_async(self, work, self._on_written)

    def _on_written(self, result, error):
        self._set_busy(False)
        if error is not None:
            self.bar.setVisible(False)
            self._say(self.status, "写入失败：%s" % error, C.danger)
            self.log_area.log("写入失败：%s" % error)
            return
        self.bar.setValue(100)
        self.preview.load(result.output)
        self._say(self.status, "写入成功：%s" % result.output, C.success)
        self.log_area.log(
            "写入成功：%s；%d 帧，藏了 %d 个 base64 字符；时长 %s；音轨：%s"
            % (result.output, result.frames, result.payload_chars,
               format_seconds(result.seconds), "已保留" if result.audio else "原视频没有音轨"))

    def _on_write_progress(self, percent, text):
        self.bar.setVisible(True)
        self.bar.setValue(int(percent))
        self._say(self.status, text)

    def _set_busy(self, busy):
        self.write_button.setEnabled(not busy)
        self.write_button.setText("写入中…" if busy else "写入视频")

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _reset(self):
        self.video.set_path("")
        self.logo.set_path("")
        self.text.set_text("")
        self.file.set_path("")
        self.out_dir.set_path("")
        self.preview.clear()
        self.logo_preview.clear_image()
        self.picker.clear_image()
        self._info = None
        self._frame = None
        self.bar.setVisible(False)
        self._say(self.status, "等待开始")
        self._update_capacity()
