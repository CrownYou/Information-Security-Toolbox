# -*- coding: utf-8 -*-
"""CKKS 同态加密的两个页面：创建密钥（对称 / 非对称）与给私钥设置口令。"""
import os

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import ckks
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)


def _labeled_row(title, widget, width=110):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(title)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(width)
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


def _preview(data, limit=500):
    """密钥太长，只显示开头和结尾，和原版一样中间省略。"""
    text = data.decode("utf-8", "replace")
    lines = text.splitlines()
    if len(text) <= limit or len(lines) < 3:
        return text
    body = lines[1]
    if len(body) > limit:
        body = body[:limit] + "\n…（共 %d 字节，后面已省略）…" % len(data)
    return "\n".join([lines[0], body, lines[-1]])


class CkksKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "创建同态加密密钥",
            "CKKS 同态加密的密钥：对称密钥 .he 一个文件完成加解密，非对称公钥 .hepk 加密、"
            "私钥 .hesk 解密。文件用 Base85 保存，格式与原版互通；需要先安装 TenSEAL。")
        self.symmetric = None
        self.public = None
        self.private = None
        self._busy = False

        setup = Card("密钥参数")
        self.add_widget(setup)

        self.scale = QComboBox()
        for bits in ckks.SCALE_CHOICES:
            self.scale.addItem("2^%d" % bits, bits)
        self.scale.setCurrentText("2^%d" % ckks.DEFAULT_SCALE_BITS)
        setup.add(_labeled_row("全局缩放因子", self.scale))

        self.symmetric_button = make_button("生成对称密钥", "primary", self._generate_symmetric)
        self.pair_button = make_button("生成非对称密钥对", "secondary", self._generate_pair)
        setup.add(_button_row(self.symmetric_button, self.pair_button))

        self.status = QLabel("")
        self.status.setWordWrap(True)
        setup.add(self.status)
        setup.add(hint("原版默认 2^30，这里也默认 2^30。值越大精度越高，密钥也越大。"
                       "实际加密时用 2^40，这样密文乘法才解得回正确数量级；密钥文件里记录的仍是生成时选的缩放因子。"))
        setup.add(hint("非对称密钥对包含 8192 个 Galois 密钥，公钥文件约 44 MB，生成和读取都要几秒；"
                       "生成过程放在后台线程，界面不会卡住。"))

        content = Card("密钥内容")
        self.add_widget(content)

        content.add(muted("对称加密密钥（.he）"))
        self.symmetric_field = PathField("保存位置", file_filter="CKKS 对称密钥 (*.he);;所有文件 (*.*)")
        content.add(self.symmetric_field)
        self.symmetric_view = TextArea(96, read_only=True)
        content.add(_labeled_area("内容预览", self.symmetric_view, self._copy_symmetric))

        pair_row = QHBoxLayout()
        pair_row.setSpacing(SPACE["md"])
        pair_row.addWidget(muted("非对称公钥（.hepk）"), 1)
        pair_row.addWidget(muted("非对称私钥（.hesk）"), 1)
        pair_holder = QWidget()
        pair_holder.setLayout(pair_row)
        content.add(pair_holder)

        field_row = QHBoxLayout()
        field_row.setSpacing(SPACE["md"])
        self.public_field = PathField("保存位置", file_filter="CKKS 公钥 (*.hepk);;所有文件 (*.*)")
        self.private_field = PathField("保存位置", file_filter="CKKS 私钥 (*.hesk);;所有文件 (*.*)")
        field_row.addWidget(self.public_field, 1)
        field_row.addWidget(self.private_field, 1)
        field_holder = QWidget()
        field_holder.setLayout(field_row)
        content.add(field_holder)

        view_row = QHBoxLayout()
        view_row.setSpacing(SPACE["md"])
        self.public_view = TextArea(96, read_only=True)
        self.private_view = TextArea(96, read_only=True)
        view_row.addWidget(_labeled_area("公钥预览", self.public_view, self._copy_public), 1)
        view_row.addWidget(_labeled_area("私钥预览", self.private_view, self._copy_private), 1)
        view_holder = QWidget()
        view_holder.setLayout(view_row)
        content.add(view_holder)

        save = Card("保存到文件")
        self.add_widget(save)
        save.add(_button_row(make_button("保存到文件", "primary", self._save)))
        self.message = QLabel("")
        self.message.setWordWrap(True)
        save.add(self.message)
        save.add(hint("原版把密钥固定在当前目录的 keys\\ 下：对称密钥叫 CKKS_key_<缩放>.he，"
                      "公钥 CKKS_public_key_<缩放>.hepk，私钥 CKKS_private_key_<缩放>.hesk；"
                      "这里的默认路径相同，同名文件会被直接覆盖。"))

        self.scale.currentIndexChanged.connect(self._sync_paths)
        self._sync_paths()
        if not ckks.is_available():
            self._say(ckks.INSTALL_HINT, C.warning)

    # ───────────── 交互 ─────────────

    def _say(self, text, color=None, label=None):
        (label or self.status).setText(text)
        (label or self.status).setStyleSheet("color: %s;" % (color or C.text_muted))

    def _scale_bits(self):
        value = self.scale.currentData()
        return ckks.check_scale_bits(value)

    def _sync_paths(self, *_):
        try:
            bits = self._scale_bits()
        except ValueError:
            return
        if self.symmetric is None:
            self.symmetric_field.set_path(ckks.default_symmetric_path(bits))
        if self.public is None and self.private is None:
            self.public_field.set_path(ckks.default_public_path(bits))
            self.private_field.set_path(ckks.default_private_path(bits))

    def _started(self):
        self._busy = True
        self.symmetric_button.setEnabled(False)
        self.pair_button.setEnabled(False)
        self._say("正在生成 CKKS 密钥（8192 阶多项式，约 3 秒）…")

    def _finished(self):
        self._busy = False
        self.symmetric_button.setEnabled(True)
        self.pair_button.setEnabled(True)

    def _generate_symmetric(self):
        self._generate(self._apply_symmetric)

    def _generate_pair(self):
        self._generate(self._apply_pair)

    def _generate(self, apply):
        self.message.setText("")
        if self._busy:
            return
        try:
            bits = self._scale_bits()
        except ValueError as exc:
            self._say("无法生成：%s" % exc, C.danger)
            return
        if not ckks.is_available():
            self._say(ckks.INSTALL_HINT, C.danger)
            return
        self._started()
        run_async(self, lambda: ckks.generate_keys(bits),
                  lambda keys, error: self._generated(apply, keys, error))

    def _generated(self, apply, keys, error):
        self._finished()
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        apply(keys)

    def _apply_symmetric(self, keys):
        self.symmetric = keys.symmetric
        self.symmetric_field.set_path(ckks.default_symmetric_path(keys.scale_bits))
        self.symmetric_view.setPlainText(_preview(keys.symmetric))
        self._say("已生成 2^%d 对称密钥（%s 字节），可以复制或保存。"
                  % (keys.scale_bits, format(len(keys.symmetric), ",")), C.success)

    def _apply_pair(self, keys):
        self.public = keys.public
        self.private = keys.private
        self.public_field.set_path(ckks.default_public_path(keys.scale_bits))
        self.private_field.set_path(ckks.default_private_path(keys.scale_bits))
        self.public_view.setPlainText(_preview(keys.public))
        self.private_view.setPlainText(_preview(keys.private))
        self._say("已生成 2^%d 非对称密钥对（公钥 %s 字节，私钥 %s 字节），可以保存。"
                  % (keys.scale_bits, format(len(keys.public), ","),
                     format(len(keys.private), ",")), C.success)

    def _copy(self, view, name):
        text = view.toPlainText()
        if not text:
            self._say("还没有可复制的%s" % name, C.warning)
            return
        copy_with_toast(view, text)
        self._say("%s预览已复制到剪贴板（超过预览长度的部分不在其中）" % name, C.success)

    def _copy_symmetric(self):
        self._copy(self.symmetric_view, "对称密钥")

    def _copy_public(self):
        self._copy(self.public_view, "公钥")

    def _copy_private(self):
        self._copy(self.private_view, "私钥")

    def _save(self):
        self._say("", label=self.message)
        entries = []
        if self.symmetric is not None:
            entries.append((self.symmetric_field, self.symmetric, "对称密钥"))
        if self.public is not None:
            entries.append((self.public_field, self.public, "公钥"))
        if self.private is not None:
            entries.append((self.private_field, self.private, "私钥"))
        if not entries:
            self._say("请先生成密钥", C.warning, self.message)
            return
        paths = []
        for field, _, name in entries:
            path = field.path()
            if not path:
                self._say("%s的保存位置没有填写" % name, C.danger, self.message)
                return
            paths.append(os.path.abspath(path))
        if len(paths) != len(set(paths)):
            self._say("对称密钥、公钥和私钥不能保存到同一个文件", C.danger, self.message)
            return
        lines = []
        for field, data, name in entries:
            try:
                ckks.save_key(field.path(), data)
            except OSError as exc:
                self._say("%s保存失败：%s" % (name, exc), C.danger, self.message)
                return
            lines.append("%s已保存到 %s" % (name, field.path()))
        self._say("\n".join(lines), C.success, self.message)


class CkksPwdPage(PageBase):
    def __init__(self):
        super().__init__(
            "同态私钥设置密码",
            "给 .hesk 同态私钥添加、去除或修改口令，格式与原版的 "
            "\"BEGIN CKKS PRIVATE KEY / Encrypted:\" 一致。这一步只用 AES，不需要 TenSEAL。")
        self.key = b""

        key_card = Card("私钥文件")
        self.add_widget(key_card)
        self.path_field = PathField("私钥文件", file_filter="CKKS 私钥 (*.hesk);;所有文件 (*.*)")
        key_card.add(self.path_field)
        key_card.add(_button_row(make_button("读取并预览", "secondary", self._preview),
                                 make_button("重置", "ghost", self._reset)))
        key_card.add(muted("文件内容（私钥太长时只显示开头，和原版一样）"))
        self.view = TextArea(200, read_only=True)
        key_card.add(self.view)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        key_card.add(self.status)

        ops = Card("口令")
        self.add_widget(ops)
        self.old_password = QLineEdit()
        self.old_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.old_password.setPlaceholderText("去除或修改时填当前口令")
        self.new_password = QLineEdit()
        self.new_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.new_password.setPlaceholderText("添加或修改时填新口令")
        self.confirm_new_password = QLineEdit()
        self.confirm_new_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_new_password.setPlaceholderText("再次输入新口令")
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
                     "写法和原版一致，改过的文件原版也能读。"))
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
        data = ckks.read_key(path)
        if ckks.PRIVATE_BEGIN not in data:
            raise ValueError("这不是 CKKS 私钥（缺少 BEGIN CKKS PRIVATE KEY）")
        self.key = data
        self.view.setPlainText(_preview(data))
        state = "已带口令" if ckks.is_encrypted_key(data) else "没有口令"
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
            ckks.save_key(path, data)
        except OSError as exc:
            self._forget()
            self._say(self.message, "写入失败：%s" % exc, C.danger)
            return False
        self.key = data
        self.view.setPlainText(_preview(data))
        self._say(self.status, "文件已更新：%s" % path)
        self._say(self.message, message, C.success)
        return True

    def _add(self):
        self._say(self.message, "")
        if not self._check_new_password("添加口令"):
            return
        try:
            data = self._load()
            if ckks.is_encrypted_key(data):
                raise ValueError("这个私钥已经带口令，不能重复添加")
            encrypted = ckks.encrypt_private_key(data, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "添加口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "已添加口令，私钥文件已更新。")

    def _remove(self):
        self._say(self.message, "")
        try:
            data = self._load()
            plain = ckks.decrypt_private_key(data, self.old_password.text())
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
            plain = ckks.decrypt_private_key(data, self.old_password.text())
            encrypted = ckks.encrypt_private_key(plain, self.new_password.text())
        except (ValueError, OSError) as exc:
            self._say(self.message, "修改口令失败：%s" % exc, C.danger)
            return
        self._write(encrypted, "口令已修改，私钥文件已更新。")
