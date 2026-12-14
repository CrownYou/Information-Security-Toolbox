# -*- coding: utf-8 -*-
"""视频 Logo 振动法 · 读取页。"""
import os
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QWidget,
)

from app.core import video
from app.pages.base import PageBase
from app.pages.video_common import (
    VIDEO_FILTER, LogArea, VideoPreview, make_progress_bar,
)
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    ImagePreview, PathField, PickImageView, TextArea, copy_with_toast,
    form_row, hint, make_button,
)


def _holder(layout):
    widget = QWidget()
    widget.setLayout(layout)
    return widget


class VideoReadPage(PageBase):
    read_progress = Signal(int, str)

    def __init__(self):
        super().__init__(
            "视频 Logo 振动法 · 读取",
            "先在画面上把 logo 框住，程序逐帧找 logo 的位置，按 9 个方位还原成 base64，"
            "再解码成文字或文件。")

        self._info = None
        self._frame = None
        self._region = None
        self._bytes = None

        self._build_source_card()
        self._build_result_card()
        self._build_log_card()

        self.read_progress.connect(self._on_read_progress)
        self.video.edit.textChanged.connect(self._load_video)
        self.picker.regionPicked.connect(self._region_picked)
        self.decode_mode.currentTextChanged.connect(self._sync_decode_mode)
        self._sync_decode_mode()

    # ───────────── 卡片 ─────────────

    def _build_source_card(self):
        card = self.add_card("① 选择视频并框住 logo")
        self.video = PathField("带隐藏信息的视频", file_filter=VIDEO_FILTER)
        card.add(self.video)

        self.preview = VideoPreview(200)
        card.add(self.preview)
        card.add(hint("在下面的画面上拖一个框，把 logo 完整框住；背景越少，识别越稳。"))
        self.picker = PickImageView(350, "载入视频后在这里拖框，框住 logo")
        card.add(self.picker)

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.template_preview = ImagePreview(110, "logo 模板")
        row.addWidget(self.template_preview, 2)
        right = QWidget()
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(SPACE["sm"])
        self.region_label = QLabel("尚未框选")
        self.region_label.setWordWrap(True)
        self.region_label.setObjectName("Muted")
        right_layout.addWidget(self.region_label, 1)
        row.addWidget(right, 3)
        card.add(_holder(row))

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.read_button = make_button("开始识别", "primary", self._read)
        actions.addWidget(self.read_button)
        actions.addWidget(make_button("清除框选", "ghost", self._clear_region))
        actions.addStretch(1)
        card.add(_holder(actions))

        self.bar = make_progress_bar()
        card.add(self.bar)
        self.status = QLabel("等待开始")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.status)
        card.add(hint("识别从第 1 帧开始：前 36 帧用来标定 9 个方位，之后每 2 帧还原一个 base64 字符。"
                      "读到结束标记就停，不会把整段视频都扫完。"))

    def _build_result_card(self):
        card = self.add_card("② 识别结果与解码")
        self.base64_area = TextArea(110)
        self.base64_area.setPlaceholderText("识别出的 base64 会出现在这里，也可以手动粘贴")
        card.add(self.base64_area)
        card.add(hint("结果里的 ? 表示有帧没跟上；base64 长度一般是 4 的倍数，可以手动改完再解码。"))

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.decode_mode = QComboBox()
        self.decode_mode.addItems(("文字", "文件"))
        row.addWidget(form_row("还原成", self.decode_mode), 1)
        self.encoding = QComboBox()
        self.encoding.addItems(("utf-8", "gbk"))
        self.encoding_row = form_row("文字编码", self.encoding)
        row.addWidget(self.encoding_row, 1)
        self.suffix = QLineEdit("bin")
        self.suffix_row = form_row("文件后缀", self.suffix)
        row.addWidget(self.suffix_row, 1)
        row.addStretch(1)
        card.add(_holder(row))

        self.result_area = TextArea(150, read_only=True)
        self.result_area.setPlaceholderText("解码后的文字会显示在这里")
        card.add(self.result_area)

        self.out_dir = PathField("文件输出目录（留空保存到视频旁边）", folder=True)
        card.add(self.out_dir)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("解码并显示", "primary", self._decode))
        self.save_button = make_button("保存为文件", "secondary", self._save_file)
        actions.addWidget(self.save_button)
        actions.addWidget(make_button("复制 base64", "ghost", self._copy))
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        card.add(_holder(actions))

        self.result_message = QLabel("等待识别")
        self.result_message.setWordWrap(True)
        self.result_message.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.result_message)

    def _build_log_card(self):
        card = self.add_card("③ 运行日志")
        self.log_area = LogArea(110)
        card.add(self.log_area)
        actions = QHBoxLayout()
        actions.addWidget(make_button("清空日志", "ghost", self.log_area.clear))
        actions.addStretch(1)
        card.add(_holder(actions))

    # ───────────── 视频与框选 ─────────────

    def _load_video(self):
        path = self.video.path()
        self._region = None
        self._frame = None
        self._info = None
        self._bytes = None
        self.base64_area.set_text("")
        self.result_area.set_text("")
        self.picker.clear_image()
        self.template_preview.clear_image()
        self.region_label.setText("尚未框选")
        if not path or not Path(path).is_file():
            self.preview.clear()
            return
        self.preview.load(path)
        try:
            self._info = video.probe(path)
            self._frame = video.read_frame(path, 0)
        except video.VideoError as exc:
            self._say(self.status, str(exc), C.danger)
            self.log_area.log(str(exc))
            return
        self.picker.set_array(self._frame)
        self._say(self.status, "在画面上拖框，把 logo 框住")
        self._say(self.result_message, "等待识别")
        self.log_area.log("载入视频：%s（%d×%d，%.1f fps，%d 帧）"
                          % (Path(path).name, self._info.width, self._info.height,
                             self._info.fps, self._info.frames))

    def _region_picked(self, x, y, width, height):
        if width < 3 or height < 3:
            self._say(self.status, "框选区域太小了，请把 logo 完整框住", C.warning)
            return
        self._region = (x, y, width, height)
        self.picker.set_region(x, y, width, height)
        self.region_label.setText("框选：x=%d，y=%d，宽=%d，高=%d" % (x, y, width, height))
        if self._frame is not None:
            self.template_preview.set_array(
                self._frame[y:y + height, x:x + width].copy())
        self._say(self.status, "已框住 logo，可以开始识别")

    def _clear_region(self):
        self._region = None
        self.region_label.setText("尚未框选")
        self.template_preview.clear_image()
        self.picker.clear_marks()
        self._say(self.status, "等待开始")

    # ───────────── 识别 ─────────────

    def _read(self):
        path = self.video.path()
        if not path or not Path(path).is_file():
            self._say(self.status, "请先选择一个存在的视频", C.danger)
            return
        if self._region is None:
            self._say(self.status, "请先在画面上拖框，把 logo 框住", C.danger)
            return
        region = self._region
        self._set_busy(True)
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self._say(self.status, "正在逐帧识别 logo 的位置…")
        self.log_area.log("开始识别：%s，框选 %r" % (Path(path).name, region))

        def work():
            return video.read_video_payload(
                path, region, report=lambda percent, text: self.read_progress.emit(percent, text))

        run_async(self, work, self._on_read)

    def _on_read(self, result, error):
        self._set_busy(False)
        if error is not None:
            self.bar.setVisible(False)
            self._say(self.status, "识别失败：%s" % error, C.danger)
            self.log_area.log("识别失败：%s" % error)
            return
        self.bar.setValue(100)
        self.base64_area.set_text(result.payload)
        if not result.payload:
            self._say(self.status, "没有读到隐写信息：请确认视频是这一页写出来的，或者重新框选 logo", C.danger)
            self.log_area.log("读完全部帧也没有找到结束标记")
            return
        if result.unknown:
            self._say(self.status,
                      "识别完成，有 %d 处无法判定（结果里的 ?），可以先手动改正再解码"
                      % result.unknown, C.warning)
        else:
            self._say(self.status, "识别完成，共读取 %d 帧" % result.frames_read, C.success)
        self.log_area.log("识别完成：读取 %d 帧，得到 %d 个 base64 字符，%d 处无法判定"
                          % (result.frames_read, len(result.payload), result.unknown))
        self._decode()

    def _on_read_progress(self, percent, text):
        self.bar.setVisible(True)
        self.bar.setValue(int(percent))
        self._say(self.status, text)

    def _set_busy(self, busy):
        self.read_button.setEnabled(not busy)
        self.read_button.setText("识别中…" if busy else "开始识别")

    # ───────────── 解码与保存 ─────────────

    def _decode(self):
        payload = self.base64_area.text().strip()
        if not payload:
            self._say(self.result_message, "还没有可解码的 base64 内容", C.danger)
            return
        self._bytes = None
        if self.decode_mode.currentText() == "文字":
            try:
                text = video.decode_payload(payload, self.encoding.currentText())
            except video.VideoError as exc:
                self.result_area.set_text("")
                self._say(self.result_message, "解码失败：%s" % exc, C.danger)
                return
            self.result_area.set_text(text)
            self._say(self.result_message, "解码成功，%d 个字符" % len(text), C.success)
            self.log_area.log("按 %s 解码出 %d 个字符" % (self.encoding.currentText(), len(text)))
        else:
            try:
                self._bytes = video.decode_payload(payload, None)
            except video.VideoError as exc:
                self.result_area.set_text("")
                self._say(self.result_message, "解码失败：%s" % exc, C.danger)
                return
            self.result_area.set_text(
                "已解码出 %d 字节。填写后缀后点「保存为文件」。" % len(self._bytes))
            self._say(self.result_message, "已解码出 %d 字节" % len(self._bytes), C.success)
            self.log_area.log("按文件解码出 %d 字节" % len(self._bytes))

    def _save_file(self):
        self._decode()
        if self._bytes is None:
            return
        suffix = self.suffix.text().strip().lstrip(".") or "bin"
        folder = self.out_dir.path() or os.path.dirname(os.path.abspath(self.video.path()))
        stem = Path(self.video.path()).stem or "video"
        output = os.path.join(folder, "%s_recovered.%s" % (stem, suffix))
        try:
            os.makedirs(folder, exist_ok=True)
            with open(output, "wb") as stream:
                stream.write(self._bytes)
        except OSError as exc:
            self._say(self.result_message, "保存失败：%s" % exc, C.danger)
            return
        self._say(self.result_message, "已保存：%s" % output, C.success)
        self.log_area.log("已保存文件：%s（%d 字节）" % (output, len(self._bytes)))

    def _copy(self):
        copy_with_toast(self.base64_area, self.base64_area.text())
        self._say(self.result_message, "base64 已复制到剪贴板", C.success)

    def _sync_decode_mode(self, *_):
        is_text = self.decode_mode.currentText() == "文字"
        self.encoding_row.setVisible(is_text)
        self.suffix_row.setVisible(not is_text)
        self.out_dir.setVisible(not is_text)
        self.save_button.setVisible(not is_text)

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _reset(self):
        self.video.set_path("")
        self.base64_area.set_text("")
        self.result_area.set_text("")
        self.out_dir.set_path("")
        self._region = None
        self._frame = None
        self._info = None
        self._bytes = None
        self.preview.clear()
        self.picker.clear_image()
        self.template_preview.clear_image()
        self.region_label.setText("尚未框选")
        self.bar.setVisible(False)
        self._say(self.status, "等待开始")
        self._say(self.result_message, "等待识别")
