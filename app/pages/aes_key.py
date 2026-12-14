# -*- coding: utf-8 -*-
"""创建 AES 密钥页：128 位与 256 位共用同一个页面类。"""
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.core import aes
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)


def _labeled(title, area, on_copy):
    """一行：说明 + 复制按钮，下面是只读文本区。"""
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


class AesKeyPage(PageBase):
    def __init__(self, bits=128):
        length = aes.length_for(bits)
        super().__init__(
            "创建 AES 密钥（%d 位）" % bits,
            "随机生成 %d 个可见 ASCII 字符当密钥，存成 %d 字节的 .aes 文件，格式与原版一致，两边可以互相读取。"
            % (length, length))
        self.bits = bits
        self.key = b""

        key_card = Card("随机密钥")
        self.add_widget(key_card)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("生成新密钥", "primary", self._generate))
        actions.addWidget(make_button("复制密钥", "ghost", self._copy_key))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        key_card.add(action_holder)

        key_card.add(muted("密钥（文字）"))
        self.key_text = TextArea(64, read_only=True)
        key_card.add(self.key_text)

        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        key_card.add(self.status)

        show_card = Card("十六进制与 Base64")
        self.add_widget(show_card)
        self.hex_view = TextArea(56, read_only=True)
        show_card.add(_labeled("十六进制", self.hex_view, self._copy_hex))
        self.b64_view = TextArea(56, read_only=True)
        show_card.add(_labeled("Base64", self.b64_view, self._copy_b64))
        show_card.add(hint("密钥里可能含空格、引号和反斜杠，要粘到别的程序时用十六进制或 Base64 更稳。"))

        save_card = Card("保存到文件")
        self.add_widget(save_card)
        self.path_field = PathField("保存位置", file_filter="AES 密钥 (*.aes);;所有文件 (*.*)")
        self.path_field.set_path(aes.default_key_path(bits))
        save_card.add(self.path_field)

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACE["sm"])
        save_row.addWidget(make_button("保存到文件", "primary", self._save))
        save_row.addStretch(1)
        save_holder = QWidget()
        save_holder.setLayout(save_row)
        save_card.add(save_holder)
        save_card.add(hint("原版固定保存到当前目录的 keys\\aes_key_%d.aes，这里的默认路径相同；"
                           "同名文件会被直接覆盖。" % bits))

        self.message = QLabel("")
        self.message.setWordWrap(True)
        save_card.add(self.message)

        self._generate()

    # ───────────── 交互 ─────────────

    def _say(self, text, color=None):
        self.status.setText(text)
        self.status.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _generate(self):
        self.key = aes.random_key(self.bits)
        self.key_text.setPlainText(aes.key_text(self.key))
        self.hex_view.setPlainText(aes.hex_text(self.key))
        self.b64_view.setPlainText(aes.base64_text(self.key))
        self._say("已生成 %d 字节密钥，可以复制或保存。" % len(self.key), C.success)

    def _copy_key(self):
        text = self.key_text.toPlainText()
        copy_with_toast(self.key_text, text)
        self._say("密钥已复制（%d 个字符）" % len(text), C.success)

    def _copy_hex(self):
        copy_with_toast(self.hex_view, self.hex_view.toPlainText())
        self._say("十六进制已复制", C.success)

    def _copy_b64(self):
        copy_with_toast(self.b64_view, self.b64_view.toPlainText())
        self._say("Base64 已复制", C.success)

    def _save(self):
        path = self.path_field.path()
        if not path:
            self.message.setText("请先填写保存位置")
            self.message.setStyleSheet("color: %s;" % C.danger)
            return
        try:
            aes.save_key(path, self.key)
        except OSError as exc:
            self.message.setText("保存失败：%s" % exc)
            self.message.setStyleSheet("color: %s;" % C.danger)
            return
        self.path_field.set_path(path)
        self.message.setText("已保存到 %s（%d 字节）" % (path, len(self.key)))
        self.message.setStyleSheet("color: %s;" % C.success)


class AesKey128Page(AesKeyPage):
    def __init__(self):
        super().__init__(128)


class AesKey256Page(AesKeyPage):
    def __init__(self):
        super().__init__(256)
