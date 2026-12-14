# -*- coding: utf-8 -*-
"""AES 文字页与文件页共用的密钥来源：密钥文件 / 手动输入。

识别逻辑全部在 app.core.aes.parse_manual_key，这里只切换界面、显示识别结果。
"""
import os

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import aes
from app.theme import C, SPACE
from app.widgets import PathField, hint

FILE = "密钥文件"
MANUAL = "手动输入"


class KeySource(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["sm"])

        self.source = QComboBox()
        self.source.addItems((FILE, MANUAL))
        layout.addWidget(self._labeled_row("密钥来源", self.source))

        self.key_field = PathField("密钥文件（16 或 32 字节）",
                                   file_filter="AES 密钥 (*.aes);;所有文件 (*.*)")
        default_key = aes.default_key_path(128)
        if os.path.isfile(default_key):
            self.key_field.set_path(default_key)
        layout.addWidget(self.key_field)

        self.manual = QLineEdit()
        self.manual.setPlaceholderText("64 位十六进制、Base64，或 16 / 32 字节文本")
        self.manual_row = self._labeled_row("手动密钥", self.manual)
        layout.addWidget(self.manual_row)

        self.manual_status = hint("")
        layout.addWidget(self.manual_status)

        self.source.currentTextChanged.connect(self._sync)
        self.manual.textChanged.connect(self._check_manual)
        self._sync()

    def _labeled_row(self, caption, widget):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE["sm"])
        label = QLabel(caption)
        label.setObjectName("SectionLabel")
        label.setFixedWidth(72)
        row.addWidget(label)
        row.addWidget(widget, 1)
        return holder

    def _sync(self, *_):
        manual = self.is_manual()
        self.key_field.setVisible(not manual)
        self.manual_row.setVisible(manual)
        self.manual_status.setVisible(manual)
        if manual:
            self._check_manual()

    def is_manual(self):
        return self.source.currentText() == MANUAL

    def _check_manual(self, *_):
        """只显示识别结果，真正的解析在 aes.parse_manual_key。"""
        text = self.manual.text()
        if not self.is_manual() or not text.strip():
            self._say("", C.text_faint)
            return
        try:
            key = aes.parse_manual_key(text)
        except ValueError as exc:
            self._say(str(exc), C.danger)
            return
        self._say("已识别为 %d 字节密钥" % len(key), C.success)

    def _say(self, text, color):
        self.manual_status.setText(text)
        self.manual_status.setStyleSheet("color: %s;" % color)

    def key(self):
        if self.is_manual():
            return aes.parse_manual_key(self.manual.text())
        path = self.key_field.path()
        if not path:
            raise ValueError("请先选择密钥文件")
        if not os.path.isfile(path):
            raise ValueError("密钥文件不存在：%s" % path)
        return aes.key_from_file(path)
