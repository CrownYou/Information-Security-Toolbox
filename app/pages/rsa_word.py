# -*- coding: utf-8 -*-
"""RSA 文字加解密页：左侧公钥加密、右侧私钥解密，参数与原版 rsa_word 对齐。"""
import os

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import rsa
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)


def _labeled_row(title, widget):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(title)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(110)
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


class RsaWordPage(PageBase):
    def __init__(self):
        super().__init__(
            "RSA 文字加解密",
            "公钥加密、私钥解密。长文字按原版每 112 字节一段切块，密文用 Base64 或 emoji 编码，"
            "与原版可以互相解密。")

        settings = Card("密钥与密文编码")
        self.add_widget(settings)

        self.encoding = QComboBox()
        self.encoding.addItems(["Base64", "emoji"])

        self.public_field = PathField("公钥文件（加密用）",
                                      file_filter="RSA 公钥 (*.pem);;所有文件 (*.*)")
        self.private_field = PathField("私钥文件（解密用）",
                                       file_filter="RSA 私钥 (*.pem);;所有文件 (*.*)")
        settings.add(self.public_field)
        settings.add(self.private_field)

        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("私钥没有口令时留空")
        password_row = QHBoxLayout()
        password_row.setSpacing(SPACE["md"])
        password_row.addWidget(_labeled_row("私钥口令", self.password), 1)
        password_row.addWidget(_labeled_row("密文编码", self.encoding), 1)
        password_holder = QWidget()
        password_holder.setLayout(password_row)
        settings.add(password_holder)
        settings.add(hint("加密用公钥，解密用私钥；私钥带口令时先填口令。emoji 编码要和加密时选的一致，"
                          "密文开头会带 0|块长| 的分段信息。"))

        default_public = self._first_existing(rsa.default_public_path)
        if default_public:
            self.public_field.set_path(default_public)
        default_private = self._first_existing(rsa.default_private_path)
        if default_private:
            self.private_field.set_path(default_private)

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

        right.add(muted("密文"))
        self.cipher_in = TextArea(120)
        self.cipher_in.setPlaceholderText("粘贴要解密的密文")
        right.add(self.cipher_in)

        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        right.add(_button_row(self.decrypt_button, make_button("重置", "ghost", self._reset_decrypt)))

        self.plain_out = TextArea(100, read_only=True)
        right.add(_labeled_result("明文", self.plain_out, self._copy_plain))
        self.decrypt_message = self._message_label()
        right.add(self.decrypt_message)

    # ───────────── 交互 ─────────────

    @staticmethod
    def _first_existing(builder):
        for bits in rsa.BITS_CHOICES:
            path = builder(bits)
            if os.path.isfile(path):
                return path
        return ""

    def _message_label(self):
        label = QLabel("")
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _encoding_name(self):
        return self.encoding.currentText().lower()

    def _public_pem(self):
        path = self.public_field.path()
        if not path:
            raise ValueError("请先选择公钥文件")
        if not os.path.isfile(path):
            raise ValueError("公钥文件不存在：%s" % path)
        return rsa.read_public(path)

    def _private_pem(self):
        path = self.private_field.path()
        if not path:
            raise ValueError("请先选择私钥文件")
        if not os.path.isfile(path):
            raise ValueError("私钥文件不存在：%s" % path)
        return rsa.read_private(path)

    def _encrypt(self):
        self._say(self.encrypt_message, "")
        text = self.plain.toPlainText()
        try:
            if not text:
                raise ValueError("请先输入要加密的明文")
            result = rsa.encrypt_text(text, self._public_pem(), self._encoding_name())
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
            if not cipher_text:
                raise ValueError("请先粘贴要解密的密文")
            result = rsa.decrypt_text(cipher_text, self._private_pem(), self.password.text(),
                                      self._encoding_name())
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
