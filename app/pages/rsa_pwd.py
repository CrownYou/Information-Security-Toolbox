# -*- coding: utf-8 -*-
"""RSA 私钥设置密码页：添加、去除或修改私钥口令。"""
import os

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import rsa
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, PathField, TextArea, hint, make_button, muted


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


def _password_edit(placeholder):
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText(placeholder)
    return edit


def _button_row(*buttons):
    layout = QHBoxLayout()
    layout.setSpacing(SPACE["sm"])
    for button in buttons:
        layout.addWidget(button)
    layout.addStretch(1)
    holder = QWidget()
    holder.setLayout(layout)
    return holder


class RsaPwdPage(PageBase):
    def __init__(self):
        super().__init__(
            "RSA 私钥设置密码",
            "给 PEM 私钥添加、去除或修改口令。加密后的文件仍是原版的 "
            "\"BEGIN RSA PRIVATE KEY / Encrypted:\" 格式，两边可以互相读取。")
        self.key = b""

        key_card = Card("私钥文件")
        self.add_widget(key_card)
        self.path_field = PathField("私钥文件", file_filter="RSA 私钥 (*.pem);;所有文件 (*.*)")
        key_card.add(self.path_field)

        key_card.add(_button_row(make_button("读取并预览", "secondary", self._preview),
                                 make_button("重置", "ghost", self._reset)))

        key_card.add(muted("文件内容（原样显示）"))
        self.view = TextArea(200, read_only=True)
        key_card.add(self.view)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        key_card.add(self.status)

        ops = Card("口令")
        self.add_widget(ops)
        self.old_password = _password_edit("去除或修改时填当前口令")
        self.new_password = _password_edit("添加或修改时填新口令")
        self.confirm_new_password = _password_edit("再次输入新口令")
        ops.add(_labeled_row("当前口令", self.old_password))
        ops.add(_labeled_row("新口令", self.new_password))
        ops.add(_labeled_row("确认新口令", self.confirm_new_password))
        ops.add(_button_row(make_button("添加口令", "primary", self._add),
                            make_button("去除口令", "secondary", self._remove),
                            make_button("修改口令", "secondary", self._change)))
        self.message = QLabel("")
        self.message.setWordWrap(True)
        ops.add(self.message)
        ops.add(hint("添加和修改口令时，两次输入的新口令必须一致；去除和修改要填当前口令。"
                     "口令经 SHA-256 派生 AES-256 密钥，再用固定 IV 做 CBC 加密，"
                     "写法与原版一致，改过的文件原版也能读。"))
        ops.add(hint("操作会直接覆盖这个私钥文件，建议先备份；口令区分大小写。"))

        self.path_field.edit.textChanged.connect(self._forget)

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _forget(self, *_):
        self.key = b""
        self.view.clear()
        self._say(self.status, "")

    def _load(self):
        path = self.path_field.path()
        if not path:
            raise ValueError("请先选择私钥文件")
        if not os.path.isfile(path):
            raise ValueError("私钥文件不存在：%s" % path)
        data = rsa.read_private(path)
        self.key = data
        self.view.setPlainText(data.decode("utf-8", "replace"))
        state = "已带口令" if rsa.is_encrypted(data) else "没有口令"
        self._say(self.status, "已读取 %s（%s）" % (path, state))
        return data

    def _preview(self):
        try:
            self._load()
        except (ValueError, OSError) as exc:
            self._say(self.status, "读取失败：%s" % exc, C.danger)

    def _reset(self):
        self.path_field.set_path("")
        self.old_password.clear()
        self.new_password.clear()
        self.confirm_new_password.clear()
        self._forget()
        self._say(self.message, "")

    def _check_new_password(self, action):
        if self.new_password.text() != self.confirm_new_password.text():
            self._say(self.message, "%s失败：两次输入的新口令不一致" % action, C.danger)
            return False
        return True

    def _write(self, data, message):
        path = self.path_field.path()
        try:
            rsa.save_key(path, data)
        except OSError as exc:
            self._forget()
            self._say(self.message, "写入失败：%s" % exc, C.danger)
            return False
        self.key = data
        self.view.setPlainText(data.decode("utf-8", "replace"))
        self._say(self.status, "文件已更新：%s" % path)
        self._say(self.message, message, C.success)
        return True

    def _add(self):
        self._say(self.message, "")
        if not self._check_new_password("添加口令"):
            return
        try:
            data = self._load()
            if rsa.is_encrypted(data):
                raise ValueError("这把私钥已经带口令，不能重复添加")
            encrypted = rsa.encrypt_private(data, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "添加口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "已添加口令，私钥文件已更新。")

    def _remove(self):
        self._say(self.message, "")
        try:
            data = self._load()
            plain = rsa.decrypt_private(data, self.old_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "去除口令失败：%s" % exc, C.danger)
            return
        self._write(plain, "已去除口令，私钥文件已更新。")

    def _change(self):
        self._say(self.message, "")
        if not self._check_new_password("修改口令"):
            return
        try:
            data = self._load()
            plain = rsa.decrypt_private(data, self.old_password.text())
            encrypted = rsa.encrypt_private(plain, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "修改口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "口令已修改，私钥文件已更新。")
