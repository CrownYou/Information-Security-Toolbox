# -*- coding: utf-8 -*-
"""RS 纠错 · 文字页：给文字加纠错码，或纠正 base64 里的错误并还原。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSpinBox, QWidget

from app.core import reedsolomon
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, form_row, hint, make_button, muted


class RsWordPage(PageBase):
    def __init__(self):
        super().__init__(
            "RS 纠错 · 文字",
            "给文字加一层 Reed-Solomon 纠错码：密文里坏掉几个字节也能还原。"
            "左边生成 base64，右边输入 base64 和纠错码长度来纠错。")

        left = Card("添加 RS 纠错码")
        right = Card("纠正错误并去除 RS 纠错码")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.encoding = QComboBox()
        self.encoding.addItems(reedsolomon.ENCODINGS)
        left.add(form_row("文字编码", self.encoding))

        self.percent = QSpinBox()
        self.percent.setRange(0, 100)
        self.percent.setValue(10)
        self.percent.setSuffix(" %")
        left.add(form_row("纠错比例", self.percent))

        self.preview = QLabel("纠错码长度会显示在这里")
        self.preview.setObjectName("Muted")
        self.preview.setWordWrap(True)
        left.add(self.preview)

        left.add(muted("需要添加纠错码的文字"))
        self.input = TextArea(150)
        left.add(self.input)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("生成纠错码", "primary", self._encode))
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addWidget(make_button("复制结果", "ghost", self._copy_result))
        actions.addStretch(1)
        left.add(_holder(actions))

        self.result_label = QLabel("纠错码长度：0，结果为（base64 编码）：")
        self.result_label.setWordWrap(True)
        left.add(self.result_label)
        self.result = TextArea(150, read_only=True)
        left.add(self.result)
        self.message = _message_label()
        left.add(self.message)
        left.add(hint("纠错码长度 = 原文字节数 × 比例 × 0.02，再取最近的偶数。"
                      "比例越大越耐坏，但结果也越长。"))

        self.repair_nsym = QSpinBox()
        self.repair_nsym.setRange(1, 254)
        self.repair_nsym.setValue(10)
        self.repair_nsym.setSuffix(" 字节")
        right.add(form_row("纠错码长度", self.repair_nsym))

        self.repair_encoding = QComboBox()
        self.repair_encoding.addItems(reedsolomon.ENCODINGS)
        right.add(form_row("原文编码", self.repair_encoding))

        right.add(muted("需要纠正的 base64 字符"))
        self.repair_input = TextArea(150)
        right.add(self.repair_input)

        repair_actions = QHBoxLayout()
        repair_actions.setSpacing(SPACE["sm"])
        repair_actions.addWidget(make_button("纠错并解码", "primary", self._decode))
        repair_actions.addWidget(make_button("重置", "ghost", self._reset_repair))
        repair_actions.addWidget(make_button("复制结果", "ghost", self._copy_repair))
        repair_actions.addStretch(1)
        right.add(_holder(repair_actions))

        right.add(muted("纠错后的文字"))
        self.repair_result = TextArea(150, read_only=True)
        right.add(self.repair_result)
        self.repair_message = _message_label()
        right.add(self.repair_message)
        right.add(hint("纠错码长度就是生成时显示的数字。奇数长度也能解，"
                       "但原版生成的都是偶数。错误不超过纠错码的一半时才能完全还原。"))

        self.input.textChanged.connect(self._update_preview)
        self.percent.valueChanged.connect(self._update_preview)
        self.encoding.currentTextChanged.connect(self._update_preview)
        self._update_preview()

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _update_preview(self, *_):
        text = self.input.toPlainText()
        if not text:
            self._say(self.preview, "纠错码长度会显示在这里")
            return
        try:
            data = reedsolomon.text_to_bytes(text.rstrip("\n"), self.encoding.currentText())
        except Exception as exc:          # noqa: BLE001 - 预览只提示，不打断输入
            self._say(self.preview, "当前编码无法表示这段文字：%s" % exc, C.danger)
            return
        nsym = reedsolomon.length_for_text(len(data), self.percent.value())
        if nsym is None or nsym <= 0:
            self._say(self.preview, "按当前比例算不出有效的纠错码长度，请调大比例", C.warning)
            return
        self._say(self.preview, "原文 %d 字节，将生成 %d 字节纠错码" % (len(data), nsym))

    def _encode(self):
        self._say(self.message, "")
        text = self.input.toPlainText()
        if not text:
            self._say(self.message, "请先输入需要添加纠错码的文字", C.danger)
            return
        try:
            encoded, nsym = reedsolomon.encode_text(
                text, self.encoding.currentText(), self.percent.value())
        except Exception as exc:          # noqa: BLE001 - 边界统一提示
            self.result.setPlainText("")
            self.result_label.setText("纠错码长度：0，结果为（base64 编码）：")
            self._say(self.message, "生成失败：%s" % exc, C.danger)
            return
        self.result.setPlainText(encoded)
        self.result_label.setText("纠错码长度：%d，结果为（base64 编码）：" % nsym)
        self._say(self.message, "生成成功，已按当前编码转成 base64。", C.success)

    def _decode(self):
        self._say(self.repair_message, "")
        encoded = self.repair_input.toPlainText()
        if not encoded.strip():
            self._say(self.repair_message, "请先输入需要纠错的 base64 字符", C.danger)
            return
        try:
            decoded = reedsolomon.decode_text(
                encoded, self.repair_encoding.currentText(), self.repair_nsym.value())
        except Exception as exc:          # noqa: BLE001
            self.repair_result.setPlainText("")
            self._say(self.repair_message, "纠错失败：%s" % exc, C.danger)
            return
        self.repair_result.setPlainText(decoded)
        self._say(self.repair_message, "纠错成功，已去掉纠错码。", C.success)

    def _copy_result(self):
        text = self.result.toPlainText()
        if not text:
            self._say(self.message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.result, text)
        self._say(self.message, "结果已复制到剪贴板", C.success)

    def _copy_repair(self):
        text = self.repair_result.toPlainText()
        if not text:
            self._say(self.repair_message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.repair_result, text)
        self._say(self.repair_message, "结果已复制到剪贴板", C.success)

    def _reset(self):
        self.input.clear()
        self.result.clear()
        self.result_label.setText("纠错码长度：0，结果为（base64 编码）：")
        self._say(self.message, "")
        self._update_preview()

    def _reset_repair(self):
        self.repair_input.clear()
        self.repair_result.clear()
        self._say(self.repair_message, "")


def _holder(layout):
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _message_label():
    label = QLabel("")
    label.setWordWrap(True)
    return label
