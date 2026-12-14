# -*- coding: utf-8 -*-
"""由摘要生成 AES 密钥页：文件或文字算 SHA-256，取前 32 字节当 AES-256 密钥。"""
import os

from PySide6.QtWidgets import QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget

from app.core import aes
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)


class DigestKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "由摘要生成 AES 密钥",
            "对文件或文字算 SHA-256，取前 32 字节直接当 AES-256 密钥，"
            "保存成原版同格式的 32 字节 .aes 文件。")

        source = Card("摘要来源")
        self.add_widget(source)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(SPACE["md"])
        self.file_radio = QRadioButton("摘要文件")
        self.file_radio.setChecked(True)
        self.text_radio = QRadioButton("摘要文字")
        mode_row.addWidget(self.file_radio)
        mode_row.addWidget(self.text_radio)
        mode_row.addStretch(1)
        mode_holder = QWidget()
        mode_holder.setLayout(mode_row)
        source.add(mode_holder)

        self.file_field = PathField("文件路径", file_filter="所有文件 (*.*)")
        source.add(self.file_field)

        self.text_input = TextArea(120)
        self.text_input.setPlaceholderText("要摘要的文字")
        source.add(self.text_input)

        self.path_field = PathField("保存位置", file_filter="AES 密钥 (*.aes);;所有文件 (*.*)")
        self.path_field.set_path(aes.default_digest_path())
        source.add(self.path_field)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("计算并保存", "primary", self._compute))
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        source.add(action_holder)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        source.add(self.message)
        source.add(hint("原版固定保存到当前目录的 keys\\aes_key_digest.aes，这里的默认路径相同；"
                        "同名文件会被直接覆盖。"))

        result = Card("结果")
        self.add_widget(result)

        self.digest_view = TextArea(56, read_only=True)
        result.add(self._labeled("SHA-256 摘要（十六进制）", self.digest_view))
        self.key_hex = TextArea(56, read_only=True)
        result.add(self._labeled("AES-256 密钥（十六进制）", self.key_hex))
        self.key_b64 = TextArea(56, read_only=True)
        result.add(self._labeled("AES-256 密钥（Base64）", self.key_b64))
        result.add(hint("SHA-256 摘要正好 32 字节，所以密钥就是摘要本身，两行内容相同。"))

        self.file_radio.toggled.connect(self._sync_mode)
        self._sync_mode()

    # ───────────── 交互 ─────────────

    def _labeled(self, title, area):
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["xs"])

        head = QHBoxLayout()
        head.setSpacing(SPACE["sm"])
        label = muted(title)
        label.setWordWrap(False)
        head.addWidget(label)
        head.addStretch(1)
        head.addWidget(make_button("复制", "ghost", lambda: self._copy(area)))
        layout.addLayout(head)
        layout.addWidget(area)
        return holder

    def _copy(self, area):
        copy_with_toast(area, area.toPlainText())
        self._say("已复制到剪贴板", C.success)

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_mode(self):
        by_file = self.file_radio.isChecked()
        self.file_field.setVisible(by_file)
        self.text_input.setVisible(not by_file)

    def _reset(self):
        self.file_field.set_path("")
        self.text_input.clear()
        self.digest_view.clear()
        self.key_hex.clear()
        self.key_b64.clear()
        self._say("")

    def _compute(self):
        target = self.path_field.path()
        if not target:
            self._say("请先填写保存位置", C.danger)
            return
        try:
            if self.file_radio.isChecked():
                path = self.file_field.path()
                if not path or not os.path.isfile(path):
                    self._say("文件路径不对，请重新选择", C.danger)
                    return
                digest = aes.sha256_of_file(path)
            else:
                text = self.text_input.toPlainText()
                if not text:
                    self._say("请先输入要摘要的文字", C.danger)
                    return
                digest = aes.sha256_of_text(text)
            key = aes.key_from_digest(digest)
            aes.save_key(target, key)
        except (OSError, ValueError) as exc:
            self._say("失败：%s" % exc, C.danger)
            return
        self.digest_view.setPlainText(aes.hex_text(digest))
        self.key_hex.setPlainText(aes.hex_text(key))
        self.key_b64.setPlainText(aes.base64_text(key))
        self.path_field.set_path(target)
        self._say("已保存到 %s（%d 字节）" % (target, len(key)), C.success)
