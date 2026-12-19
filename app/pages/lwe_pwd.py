# -*- coding: utf-8 -*-
"""LWE 私钥设置使用密码页：添加、去除或修改 .lwepk 口令。"""
import os

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from app.core import lattice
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


class LwePwdPage(PageBase):
    def __init__(self):
        super().__init__(
            "LWE 私钥设置使用密码",
            "给 .lwepk 私钥添加、去除或修改口令。加密后的私钥仍是 "
            "\"BEGIN LWE PRIVATE KEY / Encrypted:\" 文本容器，LWE 文字页与文件页"
            "载入私钥时仍要输入同一口令。")
        self.params = None
        self.keys = None
        self.encrypted = False

        key_card = Card("私钥文件")
        self.add_widget(key_card)
        self.path_field = PathField("LWE 私钥文件", file_filter="LWE 私钥 (*.lwepk);;所有文件 (*.*)")
        key_card.add(self.path_field)
        key_card.add(_button_row(make_button("读取并预览", "secondary", self._preview),
                                 make_button("重置", "ghost", self._reset)))
        key_card.add(muted("文件内容摘要"))
        self.view = TextArea(200, read_only=True)
        key_card.add(self.view)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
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
                     "写法与 LWE 密钥读写函数一致。"))
        ops.add(hint("操作会直接覆盖这个私钥文件，建议先备份；口令区分大小写。"
                     "私钥默认不带口令，给私钥加口令后，LWE 文字页与文件页载入它时要填同一口令。"))

        self.path_field.edit.textChanged.connect(self._forget)

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _forget(self, *_):
        self.params = None
        self.keys = None
        self.encrypted = False
        self.view.clear()
        self._say(self.status, "")

    def _path(self):
        path = self.path_field.path()
        if not path:
            raise ValueError("请先选择私钥文件")
        if not os.path.isfile(path):
            raise ValueError("私钥文件不存在：%s" % path)
        if not path.lower().endswith(lattice.SECRET_EXT):
            raise ValueError("私钥文件必须是 .lwepk")
        return path

    def _summary(self, path, encrypted, params=None, keys=None):
        lines = [
            "LWE 私钥摘要",
            "文件：%s" % path,
            "大小：%d 字节" % os.path.getsize(path),
            "口令：%s" % ("已带口令" if encrypted else "没有口令"),
        ]
        if params is not None and keys is not None:
            values = " ".join(str(int(value)) for value in keys["s"][:16])
            lines += [
                "",
                "参数：" + params.summary(),
                "",
                "s（%d 个，只显示前 16 个）：" % params.n,
                "  " + values,
            ]
        else:
            try:
                with open(path, "rb") as stream:
                    preview = stream.read(4096).decode("utf-8", "replace")
                lines += ["", "文件开头："] + preview.strip().splitlines()[:4]
            except OSError:
                pass
            if encrypted:
                lines.append("输入当前口令后可显示参数与私钥 s 的摘要。")
        return "\n".join(lines)

    def _show(self, path, encrypted, params=None, keys=None):
        self.params = params
        self.keys = keys
        self.encrypted = encrypted
        self.view.setPlainText(self._summary(path, encrypted, params, keys))

    def _inspect(self):
        path = self._path()
        encrypted = lattice.secret_is_encrypted(path)
        params = None
        keys = None
        note = ""
        if encrypted:
            password = self.old_password.text()
            if password:
                try:
                    params, keys = lattice.load_secret(path, password=password)
                except (OSError, ValueError) as exc:
                    note = "；当前口令未能解开：%s" % exc
            else:
                note = "；输入当前口令后可显示参数与 s 摘要"
        else:
            params, keys = lattice.load_secret(path)
        self._show(path, encrypted, params, keys)
        self._say(self.status, "已读取 %s（%s）%s"
                  % (path, "已带口令" if encrypted else "没有口令", note))
        return path, encrypted, params, keys

    def _preview(self):
        try:
            self._inspect()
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
        try:
            lattice.check_password_pair(self.new_password.text(),
                                        self.confirm_new_password.text())
        except ValueError as exc:
            self._say(self.message, "%s失败：%s" % (action, exc), C.danger)
            return False
        if not self.new_password.text().strip():
            self._say(self.message, "%s失败：新口令不能为空" % action, C.danger)
            return False
        return True

    def _write(self, path, params, keys, password, encrypted, message):
        try:
            target = lattice.save_secret(path, params, keys, password=password)
        except (OSError, ValueError) as exc:
            self._say(self.message, "写入失败：%s" % exc, C.danger)
            return False
        self._show(target, encrypted, params, keys)
        self._say(self.status, "文件已更新：%s" % target)
        self._say(self.message, message, C.success)
        return True

    def _add(self):
        self._say(self.message, "")
        if not self._check_new_password("添加口令"):
            return
        try:
            path = self._path()
            if lattice.secret_is_encrypted(path):
                raise ValueError("这把私钥已经带口令，不能重复添加")
            params, keys = lattice.load_secret(path)
        except (ValueError, OSError) as exc:
            self._say(self.message, "添加口令失败：%s" % exc, C.danger)
            return
        self._write(path, params, keys, self.new_password.text(), True,
                    "已添加口令，私钥文件已更新。")

    def _remove(self):
        self._say(self.message, "")
        try:
            path = self._path()
            if not lattice.secret_is_encrypted(path):
                raise ValueError("这把私钥没有口令，无需去除")
            params, keys = lattice.load_secret(path, password=self.old_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "去除口令失败：%s" % exc, C.danger)
            return
        self._write(path, params, keys, "", False, "已去除口令，私钥文件已更新。")

    def _change(self):
        self._say(self.message, "")
        if not self._check_new_password("修改口令"):
            return
        try:
            path = self._path()
            if not lattice.secret_is_encrypted(path):
                raise ValueError("这把私钥没有口令，不能修改；请先用「添加口令」")
            params, keys = lattice.load_secret(path, password=self.old_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "修改口令失败：%s" % exc, C.danger)
            return
        self._write(path, params, keys, self.new_password.text(), True,
                    "口令已修改，私钥文件已更新。")
