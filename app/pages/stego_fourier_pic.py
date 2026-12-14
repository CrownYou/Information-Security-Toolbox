# -*- coding: utf-8 -*-
"""图片盲水印 · 图片页：把一张图的黑白版本写进载体图的频域，按「高*宽」密码取回。"""
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from app.core import stego
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, ImagePreview, PathField, copy_with_toast, hint, make_button, muted,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class FourierPicPage(PageBase):
    def __init__(self):
        super().__init__(
            "图片盲水印 · 图片",
            "把一张小图写进载体图的频域，载体看起来还是原图；提取时填入写入后得到的「高*宽」密码。"
            "小图会先转成黑白，一个像素占载体的一小块频域。")

        left = Card("① 把图片藏进载体")
        right = Card("② 从图片提取")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.secret = PathField("要隐藏的图片（小图）", file_filter=IMAGE_FILTER)
        self.carrier = PathField("载体图片（大图）", file_filter=IMAGE_FILTER)
        left.add(self.secret)
        left.add(self.carrier)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(SPACE["sm"])
        self.secret_preview = ImagePreview(130, "小图预览")
        self.carrier_preview = ImagePreview(130, "载体 / 结果预览")
        preview_row.addWidget(self.secret_preview, 1)
        preview_row.addWidget(self.carrier_preview, 1)
        preview_holder = QWidget()
        preview_holder.setLayout(preview_row)
        left.add(preview_holder)

        password_row = QHBoxLayout()
        password_row.setSpacing(SPACE["sm"])
        password_label = QLabel("提取密码")
        password_label.setObjectName("SectionLabel")
        password_row.addWidget(password_label)
        self.password = QLineEdit()
        self.password.setReadOnly(True)
        self.password.setPlaceholderText("写入成功后显示 高*宽")
        password_row.addWidget(self.password, 1)
        password_row.addWidget(make_button("复制", "ghost", self._copy_password))
        password_holder = QWidget()
        password_holder.setLayout(password_row)
        left.add(password_holder)

        write_actions = QHBoxLayout()
        write_actions.setSpacing(SPACE["sm"])
        self.write_button = make_button("写入水印", "primary", self._write)
        write_actions.addWidget(self.write_button)
        write_actions.addWidget(make_button("重置", "ghost", self._reset_write))
        write_actions.addStretch(1)
        write_holder = QWidget()
        write_holder.setLayout(write_actions)
        left.add(write_holder)

        self.write_message = QLabel("等待开始")
        self.write_message.setWordWrap(True)
        self.write_message.setStyleSheet("color: %s;" % C.text_muted)
        left.add(self.write_message)
        left.add(hint("输出文件名：<载体名>_<高>_<宽>_embedded.<原后缀>。密码不是口令，"
                      "只是提取时需要的尺寸；一个像素要占 4×4 个 DCT 系数，载体得比小图大几十倍。"
                      "用 PNG 保存才能稳定提取。"))
        left.body.addStretch(1)

        self.hidden = PathField("带水印的图片", file_filter=IMAGE_FILTER)
        right.add(self.hidden)

        input_row = QHBoxLayout()
        input_row.setSpacing(SPACE["sm"])
        input_label = QLabel("提取密码")
        input_label.setObjectName("SectionLabel")
        input_row.addWidget(input_label)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("高*宽，例如 20*20")
        input_row.addWidget(self.password_input, 1)
        input_holder = QWidget()
        input_holder.setLayout(input_row)
        right.add(input_holder)

        self.reveal_preview = ImagePreview(200, "提取结果预览")
        right.add(self.reveal_preview)

        read_actions = QHBoxLayout()
        read_actions.setSpacing(SPACE["sm"])
        self.extract_button = make_button("提取", "primary", self._extract)
        read_actions.addWidget(self.extract_button)
        read_actions.addWidget(make_button("重置", "ghost", self._reset_extract))
        read_actions.addStretch(1)
        read_holder = QWidget()
        read_holder.setLayout(read_actions)
        right.add(read_holder)

        self.extract_message = QLabel("等待开始")
        self.extract_message.setWordWrap(True)
        self.extract_message.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.extract_message)
        right.add(hint("密码就是写入成功后显示的「高*宽」。提取结果是一张黑白图，"
                       "保存到带水印图片所在的文件夹。"))
        right.body.addStretch(1)

        self.secret.edit.textChanged.connect(self._show_secret)
        self.carrier.edit.textChanged.connect(self._show_carrier)
        self.hidden.edit.textChanged.connect(self._check_hidden)

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _show_secret(self):
        path = self.secret.path()
        if path and Path(path).is_file():
            self.secret_preview.set_image(path)
        else:
            self.secret_preview.clear_image()

    def _show_carrier(self):
        path = self.carrier.path()
        if path and Path(path).is_file():
            self.carrier_preview.set_image(path)
        else:
            self.carrier_preview.clear_image()

    def _check_hidden(self):
        path = self.hidden.path()
        if path and Path(path).is_file():
            self._say(self.extract_message, "已选择：%s" % Path(path).name)
        else:
            self._say(self.extract_message, "等待开始")

    def _set_busy(self, busy, active=None):
        self.write_button.setEnabled(not busy)
        self.extract_button.setEnabled(not busy)
        self.write_button.setText("写入中…" if busy and active == "write" else "写入水印")
        self.extract_button.setText("提取中…" if busy and active == "extract" else "提取")

    def _write(self):
        secret = self.secret.path()
        carrier = self.carrier.path()
        if not secret:
            self._say(self.write_message, "请先选择要隐藏的图片", C.danger)
            return
        if not carrier:
            self._say(self.write_message, "请先选择载体图片", C.danger)
            return
        self._set_busy(True, "write")
        self._say(self.write_message, "正在写入频域水印，图片越大越慢…")

        def work():
            return stego.embed_watermark_image(carrier, secret)

        run_async(self, work, self._on_written)

    def _on_written(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.write_message, "写入失败：%s" % error, C.danger)
            return
        self.password.setText(result.password)
        self.password_input.setText(result.password)
        self.carrier_preview.set_image(result.output)
        self._say(self.write_message,
                  "写入成功：%s；提取密码 %s（这张载体最多 %d 个像素）"
                  % (result.output.name, result.password, result.capacity), C.success)

    def _extract(self):
        image = self.hidden.path()
        if not image:
            self._say(self.extract_message, "请先选择带水印的图片", C.danger)
            return
        try:
            height, width = stego.parse_watermark_password(self.password_input.text())
        except ValueError as exc:
            self._say(self.extract_message, "提取失败：%s" % exc, C.danger)
            return
        self._set_busy(True, "extract")
        self._say(self.extract_message, "正在从频域读取 %d×%d…" % (width, height))

        def work():
            return stego.extract_watermark_image(image, height, width)

        run_async(self, work, self._on_extracted)

    def _on_extracted(self, output, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.extract_message, "提取失败：%s" % error, C.danger)
            return
        self.reveal_preview.set_image(output)
        self._say(self.extract_message, "提取成功：%s" % output.name, C.success)

    def _copy_password(self):
        copy_with_toast(self.password, self.password.text())
        self._say(self.write_message, "提取密码已复制到剪贴板", C.success)

    def _reset_write(self):
        self.secret.set_path("")
        self.carrier.set_path("")
        self.password.clear()
        self.secret_preview.clear_image()
        self.carrier_preview.clear_image()
        self._say(self.write_message, "等待开始")

    def _reset_extract(self):
        self.hidden.set_path("")
        self.password_input.clear()
        self.reveal_preview.clear_image()
        self._say(self.extract_message, "等待开始")
