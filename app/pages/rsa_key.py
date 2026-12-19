# -*- coding: utf-8 -*-
"""创建 RSA 密钥对页：选长度、生成、预览并保存公钥与私钥。"""
import os

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from app.core import rsa
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)

CUSTOM = "自定义"
MAX_UI_BITS = 4096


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


class RsaKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "创建 RSA 密钥对",
            "生成 1024、2048、3072 或 4096 位的密钥对，按原版格式保存成 PEM 文件，"
            "公钥用来加密、私钥用来解密，两边可以互相读取。")
        self.pair = None
        self._busy = False

        setup = Card("密钥参数")
        self.add_widget(setup)

        self.bits = QComboBox()
        self.bits.addItems([str(bits) for bits in rsa.BITS_CHOICES] + [CUSTOM])
        self.custom_bits = QSpinBox()
        self.custom_bits.setRange(rsa.MIN_BITS, MAX_UI_BITS)
        self.custom_bits.setSingleStep(256)
        self.custom_bits.setValue(3072)
        self.custom_bits.setToolTip("自定义位数最多 %d 位" % MAX_UI_BITS)
        self.custom_bits.setEnabled(False)

        param_row = QHBoxLayout()
        param_row.setSpacing(SPACE["md"])
        param_row.addWidget(_labeled_row("密钥长度（位）", self.bits), 1)
        param_row.addWidget(_labeled_row("自定义位数", self.custom_bits), 1)
        param_holder = QWidget()
        param_holder.setLayout(param_row)
        setup.add(param_holder)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成新密钥对", "primary", self._generate)
        actions.addWidget(self.generate_button)
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        setup.add(action_holder)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        setup.add(self.status)
        setup.add(hint("原版默认 1024 位，也可以填任意不小于 1024 的长度；这里的自定义项最多 %d 位，"
                       "超过的值会被拒绝；位数越大生成越慢，生成过程放在后台线程，界面不会卡住。"
                       % MAX_UI_BITS))

        save = Card("保存到文件")
        self.add_widget(save)
        self.public_field = PathField("公钥保存位置", file_filter="RSA 公钥 (*.pem);;所有文件 (*.*)")
        self.private_field = PathField("私钥保存位置", file_filter="RSA 私钥 (*.pem);;所有文件 (*.*)")
        save.add(self.public_field)
        save.add(self.private_field)

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACE["sm"])
        save_row.addWidget(make_button("保存到文件", "primary", self._save))
        save_row.addStretch(1)
        save_holder = QWidget()
        save_holder.setLayout(save_row)
        save.add(save_holder)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        save.add(self.message)
        save.add(hint("原版固定保存到当前目录的 keys\\RSA_public_key_<位数>.pem 与 "
                      "RSA_private_key_<位数>.pem，这里的默认路径相同；同名文件会被直接覆盖。"))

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
        content.add(hint("这里的私钥没有口令；要加口令请用「RSA 私钥设置密码」页。"))

        self.bits.currentTextChanged.connect(self._sync_bits)
        self.custom_bits.valueChanged.connect(self._sync_default_paths)
        self.custom_bits.lineEdit().textChanged.connect(self._custom_bits_text_changed)
        self._sync_bits()
        try:
            pair = rsa.generate_key_pair(rsa.DEFAULT_BITS)
        except Exception as exc:          # noqa: BLE001 - 构造期失败也要让页面能打开
            self._say("生成失败：%s" % exc, C.danger)
        else:
            self._apply(pair)

    # ───────────── 交互 ─────────────

    def _say(self, text, color=None):
        self.status.setText(text)
        self.status.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _custom_bits_text_changed(self, text):
        digits = text.replace(",", "").strip()
        if digits.isdigit() and int(digits) > MAX_UI_BITS:
            self._say("自定义位数最多 %d 位，超过的值会被拒绝。" % MAX_UI_BITS, C.danger)

    def _selected_bits(self):
        text = self.bits.currentText()
        if text == CUSTOM:
            value = self.custom_bits.value()
            if value > MAX_UI_BITS:
                raise ValueError("密钥长度最多 %d 位" % MAX_UI_BITS)
            return rsa.check_bits(value)
        return rsa.check_bits(int(text))

    def _sync_bits(self, *_):
        self.custom_bits.setEnabled(self.bits.currentText() == CUSTOM)
        self._sync_default_paths()

    def _sync_default_paths(self, *_):
        if self.pair is not None:
            return
        try:
            bits = self._selected_bits()
        except ValueError:
            return
        self.public_field.set_path(rsa.default_public_path(bits))
        self.private_field.set_path(rsa.default_private_path(bits))

    def _apply(self, pair):
        self.pair = pair
        self.public_view.setPlainText(pair.public_pem.decode("utf-8"))
        self.private_view.setPlainText(pair.private_pem.decode("utf-8"))
        self.public_field.set_path(rsa.default_public_path(pair.bits))
        self.private_field.set_path(rsa.default_private_path(pair.bits))
        self._say("已生成 %d 位密钥对，可以复制或保存。" % pair.bits, C.success)

    def _generate(self):
        if self._busy:
            return
        try:
            bits = self._selected_bits()
        except ValueError as exc:
            self._say("无法生成：%s" % exc, C.danger)
            return
        self._busy = True
        self.generate_button.setEnabled(False)
        self._say("正在生成 %d 位密钥对，请稍候…" % bits)
        run_async(self, lambda: rsa.generate_key_pair(bits), self._generated)

    def _generated(self, pair, error):
        self._busy = False
        self.generate_button.setEnabled(True)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._apply(pair)

    def _copy_public(self):
        self._copy(self.public_view, "公钥")

    def _copy_private(self):
        self._copy(self.private_view, "私钥")

    def _copy(self, area, name):
        text = area.toPlainText()
        if not text:
            self._say("还没有可复制的%s" % name, C.warning)
            return
        copy_with_toast(area, text)
        self._say("%s已复制到剪贴板" % name, C.success)

    def _save(self):
        self.message.setText("")
        if self.pair is None:
            self.message.setStyleSheet("color: %s;" % C.warning)
            self.message.setText("请先生成密钥对")
            return
        public_path = self.public_field.path()
        private_path = self.private_field.path()
        if not public_path or not private_path:
            self.message.setStyleSheet("color: %s;" % C.danger)
            self.message.setText("公钥和私钥的保存位置都要填写")
            return
        if os.path.abspath(public_path) == os.path.abspath(private_path):
            self.message.setStyleSheet("color: %s;" % C.danger)
            self.message.setText("公钥和私钥不能保存到同一个文件")
            return
        try:
            rsa.save_key(public_path, self.pair.public_pem)
            rsa.save_key(private_path, self.pair.private_pem)
        except OSError as exc:
            self.message.setStyleSheet("color: %s;" % C.danger)
            self.message.setText("保存失败：%s" % exc)
            return
        self.public_field.set_path(public_path)
        self.private_field.set_path(private_path)
        self.message.setStyleSheet("color: %s;" % C.success)
        self.message.setText("公钥已保存到 %s\n私钥已保存到 %s" % (public_path, private_path))
