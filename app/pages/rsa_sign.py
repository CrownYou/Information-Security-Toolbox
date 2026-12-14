# -*- coding: utf-8 -*-
"""RSA 数字签名与验签页：私钥签名、公钥验签，摘要与编码对齐原版。"""
import os

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QRadioButton, QVBoxLayout, QWidget,
)

from app.core import rsa
from app.pages.aes_file import page_qss
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted, show_toast,
)


def _labeled_row(title, widget):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(title)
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


def _radio_row(*radios):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["md"])
    for radio in radios:
        layout.addWidget(radio)
    layout.addStretch(1)
    return holder


def _labeled_result(title, area, on_copy):
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["xs"])

    head = QHBoxLayout()
    head.setSpacing(SPACE["sm"])
    head.addWidget(muted(title))
    head.addStretch(1)
    head.addWidget(make_button("复制", "ghost", on_copy))
    layout.addLayout(head)
    layout.addWidget(area)
    return holder


def _first_existing(builder):
    for bits in rsa.BITS_CHOICES:
        path = builder(bits)
        if os.path.isfile(path):
            return path
    return ""


class RsaSignPage(PageBase):
    def __init__(self):
        super().__init__(
            "RSA 数字签名与验签",
            "私钥对信息的 SHA-384 摘要签名，公钥验证签名；文字和文件都支持，"
            "签名用 PKCS#1 v1.5 生成、Base64 表示，与原版可以互相验签。")
        self.setStyleSheet(page_qss())

        left = Card("RSA 数字签名")
        right = Card("RSA 验证签名")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 签名 ─────────────

        self.private_field = PathField("签名用私钥",
                                       file_filter="RSA 私钥 (*.pem);;所有文件 (*.*)")
        default_private = _first_existing(rsa.default_private_path)
        if default_private:
            self.private_field.set_path(default_private)
        left.add(self.private_field)

        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("私钥没有口令时留空")
        left.add(_labeled_row("私钥口令", self.password))

        self.sign_word_radio = QRadioButton("签名文字")
        self.sign_file_radio = QRadioButton("签名文件")
        self.sign_word_radio.setChecked(True)
        left.add(_radio_row(self.sign_word_radio, self.sign_file_radio))

        self.sign_text = TextArea(110)
        self.sign_text.setPlaceholderText("要签名的文字")
        left.add(self.sign_text)

        self.sign_target_field = PathField("待签名文件",
                                           file_filter="所有文件 (*.*)")
        self.sign_target_field.setVisible(False)
        left.add(self.sign_target_field)

        self.sign_button = make_button("签名", "primary", self._sign)
        left.add(_button_row(self.sign_button, make_button("重置", "ghost", self._reset_sign)))

        self.signature_out = TextArea(96, read_only=True)
        self.signature_out.setPlaceholderText("签名结果")
        left.add(_labeled_result("签名结果（Base64）", self.signature_out, self._copy_signature))

        self.save_button = make_button("保存签名到文件", "ghost", self._save_signature)
        left.add(_button_row(self.save_button))

        self.sign_message = self._message_label()
        left.add(self.sign_message)
        left.add(hint("摘要算法固定为 SHA-384。文字签名前会去掉结尾换行，和原版一致；"
                      "文件签名会另存为原文件旁边的 <文件名>.sign。签名结果也可以用"
                      "「保存签名到文件」写成 Base64 的 .sign 文件，内容与复制出来的一致。"))

        # ───────────── 验签 ─────────────

        self.public_field = PathField("签名方公钥",
                                      file_filter="RSA 公钥 (*.pem);;所有文件 (*.*)")
        default_public = _first_existing(rsa.default_public_path)
        if default_public:
            self.public_field.set_path(default_public)
        right.add(self.public_field)

        self.verify_word_radio = QRadioButton("验证文字")
        self.verify_file_radio = QRadioButton("验证文件")
        self.verify_word_radio.setChecked(True)
        right.add(_radio_row(self.verify_word_radio, self.verify_file_radio))

        self.verify_text = TextArea(90)
        self.verify_text.setPlaceholderText("要验签的文字")
        right.add(self.verify_text)

        self.verify_target_field = PathField("待验签文件",
                                             file_filter="所有文件 (*.*)")
        self.verify_target_field.setVisible(False)
        right.add(self.verify_target_field)

        self.signature_text_radio = QRadioButton("输入数字签名")
        self.signature_file_radio = QRadioButton("选择签名文件")
        self.signature_text_radio.setChecked(True)
        right.add(_radio_row(self.signature_text_radio, self.signature_file_radio))

        self.signature_text = TextArea(80)
        self.signature_text.setPlaceholderText("粘贴要验证的数字签名")
        right.add(self.signature_text)

        self.signature_field = PathField("签名文件",
                                         file_filter="RSA 签名 (*.sign);;所有文件 (*.*)")
        self.signature_field.setVisible(False)
        right.add(self.signature_field)

        self.verify_button = make_button("验签", "primary", self._verify)
        right.add(_button_row(self.verify_button, make_button("重置", "ghost", self._reset_verify)))

        self.verify_result = QLabel("等待验签")
        self.verify_result.setWordWrap(True)
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.verify_result)
        self.verify_message = self._message_label()
        right.add(self.verify_message)
        right.add(hint("验签只改不改原文件；签名被改动、文件被改动或公钥不对，都会判定为未通过。"
                       "选「选择签名文件」时可以直接选原文件旁边的 <文件名>.sign。"))

        self.sign_file_radio.toggled.connect(self._sync_sign_target)
        self.verify_file_radio.toggled.connect(self._sync_verify_target)
        self.signature_file_radio.toggled.connect(self._sync_signature_source)
        self._sync_sign_target()
        self._sync_verify_target()
        self._sync_signature_source()

    # ───────────── 界面状态 ─────────────

    def _message_label(self):
        label = QLabel("")
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_sign_target(self, *_):
        file_mode = self.sign_file_radio.isChecked()
        self.sign_text.setVisible(not file_mode)
        self.sign_target_field.setVisible(file_mode)

    def _sync_verify_target(self, *_):
        file_mode = self.verify_file_radio.isChecked()
        self.verify_text.setVisible(not file_mode)
        self.verify_target_field.setVisible(file_mode)

    def _sync_signature_source(self, *_):
        file_mode = self.signature_file_radio.isChecked()
        self.signature_text.setVisible(not file_mode)
        self.signature_field.setVisible(file_mode)

    def _set_busy(self, busy, action=None):
        for button in (self.sign_button, self.verify_button):
            button.setEnabled(not busy)
        if busy:
            target = self.sign_button if action == "签名" else self.verify_button
            target.setText(action + "中…")
        else:
            self.sign_button.setText("签名")
            self.verify_button.setText("验签")

    # ───────────── 密钥与输入 ─────────────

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

    def _signature(self):
        if self.signature_file_radio.isChecked():
            path = self.signature_field.path()
            if not path:
                raise ValueError("请先选择签名文件")
            if not os.path.isfile(path):
                raise ValueError("签名文件不存在：%s" % path)
            return rsa.read_signature(path)
        text = self.signature_text.toPlainText().strip()
        if not text:
            raise ValueError("请先输入数字签名")
        return text

    # ───────────── 签名与验签 ─────────────

    def _sign(self):
        self._say(self.sign_message, "")
        text_mode = self.sign_word_radio.isChecked()
        try:
            private_pem = self._private_pem()
            password = self.password.text()
            if text_mode:
                text = self.sign_text.toPlainText()
                if not text.strip():
                    raise ValueError("请先输入要签名的文字")
                work = lambda: rsa.sign_text(text, private_pem, password)   # noqa: E731
            else:
                path = self.sign_target_field.path()
                if not path:
                    raise ValueError("请先选择要签名的文件")
                if not os.path.isfile(path):
                    raise ValueError("待签名的文件不存在：%s" % path)
                work = lambda: rsa.sign_file(path, private_pem, password)   # noqa: E731
        except ValueError as exc:
            self._say(self.sign_message, "签名失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "签名")
        self._say(self.sign_message, "正在签名…")
        run_async(self, work, self._on_signed)

    def _on_signed(self, value, error):
        self._set_busy(False)
        if error is not None:
            self.signature_out.clear()
            self._say(self.sign_message, "签名失败：%s" % error, C.danger)
            return
        if isinstance(value, rsa.SignedFile):
            self.signature_out.setPlainText(value.signature)
            self._say(self.sign_message,
                      "签名成功：摘要算法 SHA-384，签名文件 %s" % os.path.basename(value.path),
                      C.success)
            return
        self.signature_out.setPlainText(value)
        self._say(self.sign_message,
                  "签名成功：摘要算法 SHA-384，签名 %d 字符。" % len(value), C.success)

    def _verify(self):
        self._say(self.verify_message, "")
        self.verify_result.setText("正在验签…")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        text_mode = self.verify_word_radio.isChecked()
        try:
            public_pem = self._public_pem()
            signature = self._signature()
            if text_mode:
                text = self.verify_text.toPlainText()
                if not text.strip():
                    raise ValueError("请先输入要验签的文字")
                work = lambda: rsa.verify_text(text, signature, public_pem)   # noqa: E731
            else:
                path = self.verify_target_field.path()
                if not path:
                    raise ValueError("请先选择要验签的文件")
                if not os.path.isfile(path):
                    raise ValueError("待验签的文件不存在：%s" % path)
                work = lambda: rsa.verify_file(path, signature, public_pem)   # noqa: E731
        except ValueError as exc:
            self.verify_result.setText("验签未完成")
            self._say(self.verify_message, "验签失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "验签")
        self._say(self.verify_message, "正在验签…")
        run_async(self, work, self._on_verified)

    def _on_verified(self, ok, error):
        self._set_busy(False)
        if error is not None:
            self.verify_result.setText("验签未完成")
            self.verify_result.setStyleSheet("color: %s;" % C.danger)
            self._say(self.verify_message, "验签失败：%s" % error, C.danger)
            return
        if ok:
            self.verify_result.setText("数字签名验证通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.success)
            self._say(self.verify_message,
                      "原信息的 SHA-384 摘要与数字签名内容一致。", C.success)
        else:
            self.verify_result.setText("数字签名验证未能通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.danger)
            self._say(self.verify_message,
                      "原信息的 SHA-384 摘要与数字签名内容不一致。", C.danger)

    # ───────────── 复制与重置 ─────────────

    def _copy_signature(self):
        text = self.signature_out.toPlainText()
        if not text:
            self._say(self.sign_message, "还没有可复制的签名", C.warning)
            return
        copy_with_toast(self.signature_out, text)
        self._say(self.sign_message, "签名已复制到剪贴板", C.success)

    def _suggested_signature_path(self):
        """文件签名沿用 <原文件名>.sign；文字签名没有文件名，用 签名.sign。"""
        if self.sign_file_radio.isChecked():
            target = self.sign_target_field.path()
            if target:
                return target + rsa.SIGN_SUFFIX
        return os.path.join(os.path.expanduser("~"), "签名" + rsa.SIGN_SUFFIX)

    def _save_signature(self):
        text = self.signature_out.toPlainText()
        if not text:
            self._say(self.sign_message, "还没有可保存的签名", C.warning)
            return
        path, _selected = QFileDialog.getSaveFileName(
            self, "保存签名", self._suggested_signature_path(),
            "签名文件 (*.sign);;所有文件 (*.*)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += rsa.SIGN_SUFFIX
        try:
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(text)
        except OSError as exc:
            self._say(self.sign_message, "保存失败：%s" % exc, C.danger)
            return
        self._say(self.sign_message, "签名已保存：%s" % path, C.success)
        show_toast(self.signature_out, "已保存")

    def _reset_sign(self):
        self.sign_text.clear()
        self.sign_target_field.set_path("")
        self.signature_out.clear()
        self._say(self.sign_message, "")

    def _reset_verify(self):
        self.verify_text.clear()
        self.verify_target_field.set_path("")
        self.signature_text.clear()
        self.signature_field.set_path("")
        self.verify_result.setText("等待验签")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        self._say(self.verify_message, "")
