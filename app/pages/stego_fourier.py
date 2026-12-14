# -*- coding: utf-8 -*-
"""图片盲水印 · 文字页：DWT-DCT 频域写入文字，按位数密码提取。"""
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from app.core import stego
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, ImagePreview, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class StegoFourierPage(PageBase):
    def __init__(self):
        super().__init__(
            "图片盲水印 · 文字",
            "把文字写进图片的频域系数，图片仍然能正常查看；提取时填入写入后得到的位数。")

        left = Card("① 写入文字水印")
        right = Card("② 提取文字水印")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.carrier = PathField("载体图片", file_filter=IMAGE_FILTER)
        left.add(self.carrier)
        left.add(muted("要写入的文字（UTF-8）"))
        self.text = TextArea(130)
        left.add(self.text)

        self.preview = ImagePreview(170, "载体 / 结果预览")
        left.add(self.preview)

        bits_row = QHBoxLayout()
        bits_row.setSpacing(SPACE["sm"])
        bits_label = QLabel("提取位数")
        bits_label.setObjectName("SectionLabel")
        bits_row.addWidget(bits_label)
        self.bits = QLineEdit()
        self.bits.setReadOnly(True)
        self.bits.setPlaceholderText("写入成功后显示，例如 192")
        bits_row.addWidget(self.bits, 1)
        self.copy_button = make_button("复制", "ghost", self._copy_bits)
        bits_row.addWidget(self.copy_button)
        bits_holder = QWidget()
        bits_holder.setLayout(bits_row)
        left.add(bits_holder)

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
        left.add(hint("输出文件名：<原图名>_<位数>_embedded.<原后缀>。位数不是密码，只是提取时需要的长度。"))
        left.body.addStretch(1)

        self.hidden = PathField("带水印的图片", file_filter=IMAGE_FILTER)
        right.add(self.hidden)

        input_row = QHBoxLayout()
        input_row.setSpacing(SPACE["sm"])
        input_label = QLabel("提取位数")
        input_label.setObjectName("SectionLabel")
        input_row.addWidget(input_label)
        self.bit_input = QLineEdit()
        self.bit_input.setPlaceholderText("写入时显示的位数，例如 192")
        input_row.addWidget(self.bit_input, 1)
        input_holder = QWidget()
        input_holder.setLayout(input_row)
        right.add(input_holder)

        read_actions = QHBoxLayout()
        read_actions.setSpacing(SPACE["sm"])
        self.extract_button = make_button("提取", "primary", self._extract)
        read_actions.addWidget(self.extract_button)
        read_actions.addWidget(make_button("重置", "ghost", self._reset_extract))
        read_actions.addStretch(1)
        read_holder = QWidget()
        read_holder.setLayout(read_actions)
        right.add(read_holder)

        right.add(muted("提取结果"))
        self.extracted = TextArea(180, read_only=True)
        right.add(self.extracted)

        self.extract_message = QLabel("等待开始")
        self.extract_message.setWordWrap(True)
        self.extract_message.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.extract_message)
        right.add(hint("用 PNG 等无损格式保存才能稳定提取；jpg 的有损压缩会破坏水印。"))
        right.body.addStretch(1)

        self.carrier.edit.textChanged.connect(self._show_carrier)
        self.hidden.edit.textChanged.connect(self._check_hidden)

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _show_carrier(self):
        path = self.carrier.path()
        if path and Path(path).is_file():
            self.preview.set_image(path)
        else:
            self.preview.clear_image()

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
        carrier = self.carrier.path()
        text = self.text.toPlainText()
        if not carrier:
            self._say(self.write_message, "请先选择载体图片", C.danger)
            return
        if not text.strip():
            self._say(self.write_message, "请先输入要写入的文字", C.danger)
            return
        self._set_busy(True, "write")
        self._say(self.write_message, "正在写入频域水印，图片越大越慢…")

        def work():
            return stego.embed_watermark_text(carrier, text)

        run_async(self, work, self._on_written)

    def _on_written(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.write_message, "写入失败：%s" % error, C.danger)
            return
        self.bits.setText(str(result.bit_length))
        self.bit_input.setText(str(result.bit_length))
        self.preview.set_image(result.output)
        self._say(self.write_message,
                  "写入成功：%s；提取位数 %d（这张图最多 %d 位）"
                  % (result.output.name, result.bit_length, result.capacity), C.success)

    def _extract(self):
        image = self.hidden.path()
        if not image:
            self._say(self.extract_message, "请先选择带水印的图片", C.danger)
            return
        raw = self.bit_input.text().strip()
        if not raw.isdigit() or int(raw) <= 0:
            self._say(self.extract_message, "提取失败：提取位数应为正整数", C.danger)
            return
        self._set_busy(True, "extract")
        self._say(self.extract_message, "正在从频域读取…")

        def work():
            return stego.extract_watermark_text(image, int(raw))

        run_async(self, work, self._on_extracted)

    def _on_extracted(self, text, error):
        self._set_busy(False)
        if error is not None:
            self.extracted.setPlainText("")
            self._say(self.extract_message, "提取失败：%s" % error, C.danger)
            return
        self.extracted.setPlainText(text or "（没有解出文字）")
        self._say(self.extract_message,
                  "提取成功：%d 个字符" % len(text), C.success)

    def _copy_bits(self):
        copy_with_toast(self.bits, self.bits.text())

    def _reset_write(self):
        self.carrier.set_path("")
        self.text.clear()
        self.bits.clear()
        self.preview.clear_image()
        self._say(self.write_message, "等待开始")

    def _reset_extract(self):
        self.hidden.set_path("")
        self.bit_input.clear()
        self.extracted.clear()
        self._say(self.extract_message, "等待开始")
