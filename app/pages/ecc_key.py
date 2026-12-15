# -*- coding: utf-8 -*-
"""创建 ECC 密钥对页与 ECC 私钥设置密码页：对应原版的两个菜单项。"""
import os

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from app.core import ecc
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


def _labeled_area(title, area, on_copy):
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


def _button_row(*buttons):
    layout = QHBoxLayout()
    layout.setSpacing(SPACE["sm"])
    for button in buttons:
        layout.addWidget(button)
    layout.addStretch(1)
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _password_edit(placeholder):
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText(placeholder)
    return edit


class EccKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "创建 ECC 密钥对",
            "生成 SECP256K1 椭圆曲线密钥对，按原版格式保存成 PEM：公钥是 "
            "\"BEGIN PUBLIC KEY\"，私钥是 \"BEGIN EC PRIVATE KEY\"，公钥加密、私钥解密。")
        self.pair = None

        setup = Card("曲线与生成")
        self.add_widget(setup)

        self.curve = QComboBox()
        self.curve.addItems(list(ecc.CURVES))
        setup.add(_labeled_row("曲线", self.curve))

        setup.add(_button_row(make_button("生成新密钥对", "primary", self._generate)))
        self.status = QLabel("")
        self.status.setWordWrap(True)
        setup.add(self.status)
        setup.add(hint("原版只提供 SECP256K1，兼顾安全性、速度和兼容性。原版生成的私钥本体固定带 "
                       "\"1234\" 口令（OpenSSL 的 Proc-Type 头部），这里保持一致，原版可以直接读；"
                       "要再加自己的口令，请用「ECC 私钥设置密码」页。"))

        content = Card("密钥内容")
        self.add_widget(content)
        self.public_view = TextArea(200, read_only=True)
        self.private_view = TextArea(200, read_only=True)
        content_row = QHBoxLayout()
        content_row.setSpacing(SPACE["md"])
        content_row.addWidget(_labeled_area("公钥（PEM）", self.public_view, self._copy_public), 1)
        content_row.addWidget(_labeled_area("私钥（PEM）", self.private_view, self._copy_private), 1)
        content_holder = QWidget()
        content_holder.setLayout(content_row)
        content.add(content_holder)
        content.add(hint("私钥正文里带 Proc-Type / DEK-Info 头部是正常的，那是原版加的内置口令。"))

        save = Card("保存到文件")
        self.add_widget(save)
        self.public_field = PathField("公钥保存位置", file_filter="ECC 公钥 (*.pem);;所有文件 (*.*)")
        self.private_field = PathField("私钥保存位置", file_filter="ECC 私钥 (*.pem);;所有文件 (*.*)")
        save.add(self.public_field)
        save.add(self.private_field)
        save.add(_button_row(make_button("保存到文件", "primary", self._save)))
        self.message = QLabel("")
        self.message.setWordWrap(True)
        save.add(self.message)
        save.add(hint("原版固定保存到当前目录的 keys\\ECC_public_key_SECP256K1.pem 与 "
                      "ECC_private_key_SECP256K1.pem，这里的默认路径相同；同名文件会被直接覆盖。"))

        try:
            pair = ecc.generate_key_pair(ecc.DEFAULT_CURVE)
        except Exception as exc:          # noqa: BLE001 - 构造期失败也要让页面能打开
            self._say(self.status, "生成失败：%s" % exc, C.danger)
        else:
            self._apply(pair)

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _apply(self, pair):
        self.pair = pair
        self.public_view.setPlainText(pair.public_pem.decode("utf-8"))
        self.private_view.setPlainText(pair.private_pem.decode("utf-8"))
        self.public_field.set_path(ecc.default_public_path(pair.curve))
        self.private_field.set_path(ecc.default_private_path(pair.curve))
        self._say(self.status, "已生成 %s 密钥对，可以复制或保存。" % pair.curve, C.success)

    def _generate(self):
        try:
            pair = ecc.generate_key_pair(self.curve.currentText())
        except Exception as exc:          # noqa: BLE001
            self._say(self.status, "生成失败：%s" % exc, C.danger)
            return
        self._apply(pair)

    def _copy(self, area, name):
        text = area.toPlainText()
        if not text:
            self._say(self.status, "还没有可复制的%s" % name, C.warning)
            return
        copy_with_toast(area, text)
        self._say(self.status, "%s已复制到剪贴板" % name, C.success)

    def _copy_public(self):
        self._copy(self.public_view, "公钥")

    def _copy_private(self):
        self._copy(self.private_view, "私钥")

    def _save(self):
        self._say(self.message, "")
        if self.pair is None:
            self._say(self.message, "请先生成密钥对", C.warning)
            return
        public_path = self.public_field.path()
        private_path = self.private_field.path()
        if not public_path or not private_path:
            self._say(self.message, "公钥和私钥的保存位置都要填写", C.danger)
            return
        if os.path.abspath(public_path) == os.path.abspath(private_path):
            self._say(self.message, "公钥和私钥不能保存到同一个文件", C.danger)
            return
        try:
            ecc.save_key(public_path, self.pair.public_pem)
            ecc.save_key(private_path, self.pair.private_pem)
        except OSError as exc:
            self._say(self.message, "保存失败：%s" % exc, C.danger)
            return
        self._say(self.message, "公钥已保存到 %s\n私钥已保存到 %s" % (public_path, private_path),
                  C.success)


class EccPwdPage(PageBase):
    def __init__(self):
        super().__init__(
            "ECC 私钥设置密码",
            "给 ECC 私钥添加、去除或修改「使用密码」。加密后仍是原版的 "
            "\"BEGIN EC PRIVATE KEY / Encrypted:\" 格式，两边可以互相读取。")
        self.key = b""

        key_card = Card("私钥文件")
        self.add_widget(key_card)
        self.path_field = PathField("私钥文件", file_filter="ECC 私钥 (*.pem);;所有文件 (*.*)")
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
        ops.add(hint("注意：原版生成的私钥本体固定带 \"1234\" 口令，这一页加的是外层「使用密码」，"
                     "去除后本体仍需要 1234；读取密钥时程序会自动用 1234 解本体。"))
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
        data = ecc.read_private(path)
        self.key = data
        self.view.setPlainText(data.decode("utf-8", "replace"))
        state = "已带使用密码" if ecc.is_encrypted(data) else "没有使用密码"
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
            ecc.save_key(path, data)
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
            if ecc.is_encrypted(data):
                raise ValueError("这把私钥已经带使用密码，不能重复添加")
            encrypted = ecc.encrypt_private(data, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "添加口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "已添加口令，私钥文件已更新。")

    def _remove(self):
        self._say(self.message, "")
        try:
            data = self._load()
            plain = ecc.decrypt_private(data, self.old_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "去除口令失败：%s" % exc, C.danger)
            return
        self._write(plain, "已去除外层口令，私钥文件已更新（本体仍带 1234）。")

    def _change(self):
        self._say(self.message, "")
        if not self._check_new_password("修改口令"):
            return
        try:
            data = self._load()
            plain = ecc.decrypt_private(data, self.old_password.text())
            encrypted = ecc.encrypt_private(plain, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "修改口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "口令已修改，私钥文件已更新。")
