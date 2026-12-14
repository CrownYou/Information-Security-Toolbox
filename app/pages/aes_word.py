# -*- coding: utf-8 -*-
"""AES 文字加解密页：左侧加密、右侧解密，参数与原版 aes_word 对齐。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import aes
from app.core.encoding import CIPHER_ENCODINGS
from app.pages.aes_common import KeySource
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    Card, TextArea, copy_with_toast, hint, make_button, muted,
)


def _labeled_row(label_text, widget):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(label_text)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(72)
    layout.addWidget(label)
    layout.addWidget(widget, 1)
    return holder


def _button_row(*buttons):
    layout = QHBoxLayout()
    layout.setSpacing(SPACE["sm"])
    for button in buttons:
        layout.addWidget(button)
    layout.addStretch(1)
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _labeled_result(title, area, on_copy):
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
    head.addWidget(make_button("复制", "ghost", on_copy))
    layout.addLayout(head)
    layout.addWidget(area)
    return holder


class AesWordPage(PageBase):
    def __init__(self):
        super().__init__(
            "AES 文字加解密",
            "同一把 .aes 密钥，左边加密、右边解密。密钥可以来自文件或手动输入，密文用 Base64 或 emoji；"
            "CBC/ECB 与三种填充都和原版一致，Base64 密文两边可以互相解密。")

        settings = Card("密钥与参数")
        self.add_widget(settings)

        self.mode = QComboBox()
        self.mode.addItems(aes.MODES)
        self.padding = QComboBox()
        self.padding.addItems(aes.PADDINGS)
        self.cipher_encoding = QComboBox()
        self.cipher_encoding.addItems(CIPHER_ENCODINGS)
        param_row = QHBoxLayout()
        param_row.setSpacing(SPACE["md"])
        param_row.addWidget(_labeled_row("模式", self.mode), 1)
        param_row.addWidget(_labeled_row("填充方式", self.padding), 1)
        param_row.addWidget(_labeled_row("密文编码", self.cipher_encoding), 1)
        param_holder = QWidget()
        param_holder.setLayout(param_row)
        settings.add(param_holder)

        self.keys = KeySource()
        settings.add(self.keys)

        self.iv = QLineEdit()
        settings.add(_labeled_row("偏移量", self.iv))

        settings.add(hint("ECB 模式不需要偏移量；CBC 两边必须填同一段偏移量文字，留空则用原版的 "
                          "MD5(\"default\")。手动密钥可填 64 位十六进制、Base64，或 16 / 32 字节文本。"
                          "密文编码要和加密时选的一致，切换编码不会动已有文字。"))

        left = Card("加密文字")
        right = Card("解密文字")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        left.add(muted("明文"))
        self.plain = TextArea(120)
        self.plain.setPlaceholderText("要加密的文字")
        left.add(self.plain)

        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        left.add(_button_row(self.encrypt_button, make_button("重置", "ghost", self._reset_encrypt)))

        self.cipher_out = TextArea(100, read_only=True)
        left.add(_labeled_result("密文", self.cipher_out, self._copy_cipher))
        self.encrypt_message = self._message_label()
        left.add(self.encrypt_message)

        right.add(muted("密文（Base64 或 emoji）"))
        self.cipher_in = TextArea(120)
        self.cipher_in.setPlaceholderText("粘贴要解密的 Base64 或 emoji 密文")
        right.add(self.cipher_in)

        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        right.add(_button_row(self.decrypt_button, make_button("重置", "ghost", self._reset_decrypt)))

        self.plain_out = TextArea(100, read_only=True)
        right.add(_labeled_result("明文", self.plain_out, self._copy_plain))
        self.decrypt_message = self._message_label()
        right.add(self.decrypt_message)

        self.mode.currentTextChanged.connect(self._sync_mode)
        self._sync_mode()

    # ───────────── 交互 ─────────────

    def _message_label(self):
        label = QLabel("")
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_mode(self, *_):
        ecb = self.mode.currentText() == "ECB"
        self.iv.setEnabled(not ecb)
        self.iv.setPlaceholderText("ECB 模式不需要偏移量" if ecb
                                   else "留空则用原版的 MD5(\"default\")")

    def _key(self):
        return self.keys.key()

    def _params(self):
        return (self.mode.currentText(), self.iv.text(), self.padding.currentText())

    def _encoding(self):
        return self.cipher_encoding.currentText()

    def _encrypt(self):
        self._say(self.encrypt_message, "")
        text = self.plain.toPlainText()
        try:
            key = self._key()
            if not text:
                raise ValueError("请先输入要加密的明文")
            mode, iv_text, padding = self._params()
            result = aes.encrypt_text(text, key, mode, iv_text, padding, self._encoding())
        except Exception as exc:          # noqa: BLE001
            self.cipher_out.clear()
            self._say(self.encrypt_message, "加密失败：%s" % exc, C.danger)
            return
        self.cipher_out.setPlainText(result)
        self._say(self.encrypt_message,
                  "加密完成：明文 %d 字，密文 %d 字符。" % (len(text), len(result)), C.success)

    def _decrypt(self):
        self._say(self.decrypt_message, "")
        cipher_text = self.cipher_in.toPlainText().strip()
        try:
            key = self._key()
            if not cipher_text:
                raise ValueError("请先粘贴要解密的密文")
            mode, iv_text, padding = self._params()
            result = aes.decrypt_text(cipher_text, key, mode, iv_text, padding, self._encoding())
        except Exception as exc:          # noqa: BLE001
            self.plain_out.clear()
            self._say(self.decrypt_message, "解密失败：%s" % exc, C.danger)
            return
        self.plain_out.setPlainText(result)
        self._say(self.decrypt_message, "解密完成：明文 %d 字。" % len(result), C.success)

    def _copy(self, area, message_label):
        text = area.toPlainText()
        if not text:
            self._say(message_label, "还没有可复制的内容", C.warning)
            return
        copy_with_toast(area, text)
        self._say(message_label, "已复制到剪贴板", C.success)

    def _copy_cipher(self):
        self._copy(self.cipher_out, self.encrypt_message)

    def _copy_plain(self):
        self._copy(self.plain_out, self.decrypt_message)

    def _reset_encrypt(self):
        self.plain.clear()
        self.cipher_out.clear()
        self._say(self.encrypt_message, "")

    def _reset_decrypt(self):
        self.cipher_in.clear()
        self.plain_out.clear()
        self._say(self.decrypt_message, "")
