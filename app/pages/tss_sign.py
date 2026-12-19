# -*- coding: utf-8 -*-
"""门限数字签名与验签页：t 份份额生成 Schnorr 签名，组公钥独立验签。"""
import os

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QRadioButton, QWidget,
)

from app.core import threshold as tss
from app.pages.base import PageBase
from app.pages.tss_common import SharePanel
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, mono_font, muted,
    show_toast,
)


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


class TssSignPage(PageBase):
    def __init__(self):
        super().__init__(
            "数字签名与验签",
            "t 份份额各算一个部分签名，聚合成 130 个十六进制字符的 Schnorr 签名；"
            "验证方只需要组公钥，签名看起来和单人签名没有区别。")

        self._busy = False
        self._sign_file_mode = False
        self._verify_file_mode = False
        self.panel = SharePanel(on_change=self._sync_public)
        self.add_widget(self.panel)

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        left = Card("① 用 t 份份额签名")
        right = Card("② 验证签名")
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 签名 ─────────────

        left.add(muted("待签名内容"))
        self.sign_word_radio = QRadioButton("签名文字")
        self.sign_file_radio = QRadioButton("签名文件")
        self.sign_word_radio.setChecked(True)
        left.add(_radio_row(self.sign_word_radio, self.sign_file_radio))

        self.message = TextArea(100)
        self.message.setPlaceholderText("要签名的消息")
        left.add(self.message)

        self.sign_file_field = PathField("待签名文件", file_filter="所有文件 (*.*)")
        self.sign_file_field.setVisible(False)
        left.add(self.sign_file_field)

        self.sign_button = make_button("生成签名", "primary", self._sign)
        left.add(_button_row(self.sign_button, make_button("重置", "ghost", self._reset_sign)))

        left.add(muted("签名结果（e / R / z / 部分签名）"))
        self.result_view = TextArea(210, read_only=True)
        self.result_view.setPlaceholderText("签名后显示挑战 e、聚合点 R、标量 z 与每一方的部分签名")
        left.add(self.result_view)

        left.add(muted("完整签名（130 个十六进制字符，r + z）"))
        signature_row = QHBoxLayout()
        signature_row.setSpacing(SPACE["sm"])
        self.signature_edit = QLineEdit()
        self.signature_edit.setReadOnly(True)
        self.signature_edit.setFont(mono_font())
        self.signature_edit.setPlaceholderText("生成的完整签名")
        signature_row.addWidget(self.signature_edit, 1)
        signature_row.addWidget(make_button("复制签名", "ghost", self._copy_signature))
        signature_holder = QWidget()
        signature_holder.setLayout(signature_row)
        left.add(signature_holder)

        self.save_button = make_button("保存签名到文件", "ghost", self._save_signature)
        left.add(_button_row(self.save_button))

        self.sign_message = self._message_label()
        left.add(self.sign_message)
        left.add(hint("签名用的挑战是 SHA-256(R ‖ 组公钥 ‖ 消息)，不是 BIP340；"
                      "每次签名都会重新生成随机数，重复 nonce 会泄露私钥。"
                      "「签名文件」先把文件内容按 8 MiB 分块算 SHA-384，取 48 字节原始摘要"
                      "当作消息，结果里会列出摘要的十六进制，可以和 "
                      "certutil -hashfile <文件> SHA384 或本软件「哈希校验文件」页对照。"))

        # ───────────── 验签 ─────────────

        right.add(muted("待验证内容"))
        self.verify_word_radio = QRadioButton("验证文字")
        self.verify_file_radio = QRadioButton("验证文件")
        self.verify_word_radio.setChecked(True)
        right.add(_radio_row(self.verify_word_radio, self.verify_file_radio))

        self.verify_message_input = TextArea(100)
        self.verify_message_input.setPlaceholderText("要验签的消息")
        right.add(self.verify_message_input)

        self.verify_file_field = PathField("待验证文件", file_filter="所有文件 (*.*)")
        self.verify_file_field.setVisible(False)
        right.add(self.verify_file_field)

        right.add(muted("签名（130 个十六进制字符，r + z）"))
        self.signature_text_radio = QRadioButton("输入数字签名")
        self.signature_file_radio = QRadioButton("选择签名文件")
        self.signature_text_radio.setChecked(True)
        right.add(_radio_row(self.signature_text_radio, self.signature_file_radio))

        self.signature_input = TextArea(80)
        self.signature_input.setPlaceholderText("粘贴 130 个十六进制字符的完整 r+z 签名")
        right.add(self.signature_input)

        self.signature_field = PathField("签名文件",
                                         file_filter="门限签名 (*.sign);;所有文件 (*.*)")
        self.signature_field.setVisible(False)
        right.add(self.signature_field)

        right.add(muted("组公钥"))
        self.pub_edit = QLineEdit()
        self.pub_edit.setFont(mono_font())
        self.pub_edit.setPlaceholderText("签名方所在的组公钥，可以用上方份额自动填入")
        right.add(self.pub_edit)

        self.verify_button = make_button("验签", "primary", self._verify)
        right.add(_button_row(self.verify_button, make_button("重置", "ghost", self._reset_verify)))

        self.verify_result = QLabel("等待验签")
        self.verify_result.setWordWrap(True)
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.verify_result)
        self.verify_message = self._message_label()
        right.add(self.verify_message)
        right.add(hint("数字签名可粘贴 130 个十六进制字符（r+z），也可选择保存签名时写出的 "
                       ".sign 文件；文件里允许首尾空白与换行，读取后同样校验 130 位十六进制。"
                       "选「选择签名文件」时可以直接选原文件旁边的 <文件名>.sign。"
                       "签名被改动、消息被改动或组公钥不对，都会判定为未通过。"
                       "「验证文件」对同一文件按 8 MiB 分块重算 SHA-384 再验签，"
                       "文件改动一个字节就会失败。"))

        self.sign_file_radio.toggled.connect(self._sync_sign_target)
        self.verify_file_radio.toggled.connect(self._sync_verify_target)
        self.signature_file_radio.toggled.connect(self._sync_signature_source)
        self._sync_public()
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

    def _sync_public(self):
        public_key = self.panel.public_key()
        if public_key:
            self.pub_edit.setText(public_key)

    def _sync_sign_target(self, *_):
        file_mode = self.sign_file_radio.isChecked()
        self.message.setVisible(not file_mode)
        self.sign_file_field.setVisible(file_mode)

    def _sync_verify_target(self, *_):
        file_mode = self.verify_file_radio.isChecked()
        self.verify_message_input.setVisible(not file_mode)
        self.verify_file_field.setVisible(file_mode)

    def _sync_signature_source(self, *_):
        file_mode = self.signature_file_radio.isChecked()
        self.signature_input.setVisible(not file_mode)
        self.signature_field.setVisible(file_mode)

    def _set_busy(self, busy, action=None):
        for button in (self.sign_button, self.verify_button):
            button.setEnabled(not busy)
        if busy:
            target = self.sign_button if action == "签名" else self.verify_button
            target.setText(action + "中…")
        else:
            self.sign_button.setText("生成签名")
            self.verify_button.setText("验签")

    # ───────────── 签名 ─────────────

    def _sign(self):
        self._say(self.sign_message, "")
        file_mode = self.sign_file_radio.isChecked()
        if file_mode:
            path = self.sign_file_field.path()
            if not path:
                self._say(self.sign_message, "签名失败：请先选择要签名的文件", C.danger)
                return
            if not os.path.isfile(path):
                self._say(self.sign_message, "签名失败：待签名的文件不存在：%s" % path, C.danger)
                return
        else:
            message = self.message.toPlainText()
            if not message:
                self._say(self.sign_message, "签名失败：请先输入待签名的消息", C.danger)
                return
        reason = self.panel.shortage()
        if reason:
            self._say(self.sign_message, "签名失败：%s" % reason, C.danger)
            return

        shares = self.panel.selected_shares()
        self._sign_file_mode = file_mode
        self._set_busy(True, "签名")
        self.result_view.clear()
        self.signature_edit.clear()
        if file_mode:
            self._say(self.sign_message, "正在按 8 MiB 分块计算 SHA-384 摘要并签名…")
            work = lambda: tss.sign_file(path, shares)   # noqa: E731
        else:
            self._say(self.sign_message, "正在签名…")
            work = lambda: tss.threshold_sign(message, shares)   # noqa: E731
        run_async(self, work, self._signed)

    def _signed(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.sign_message, "签名失败：%s" % error, C.danger)
            return
        if not result.get("ok"):
            self._say(self.sign_message, "签名失败：%s" % result.get("error", "未知原因"), C.danger)
            return

        lines = ["e = " + str(result["e"]),
                 "R = " + str(result["r"]),
                 "z = " + str(result["z"]),
                 "签名(130 hex) = " + str(result["signature"])]
        if result.get("digest"):
            lines.append("SHA-384(文件) = " + str(result["digest"]))
        lines.append("—— 部分签名 ——")
        for partial in result.get("partials", []):
            lines.append("参与方 %-2d λ=%s z=%s%s" % (
                partial.get("index"), tss.short(partial.get("lambda"), 10, 6),
                tss.short(partial.get("z"), 10, 6), "" if partial.get("valid") else " 无效"))
        self.result_view.setPlainText("\n".join(lines))
        self.signature_edit.setText(str(result["signature"]))
        if self._sign_file_mode:
            self._say(self.sign_message,
                      "文件签名完成：SHA-384 摘要的 48 字节原始值已签名，摘要列在结果里；"
                      "可用右侧「验证文件」确认", C.success)
        else:
            self._say(self.sign_message, "签名完成，结果已通过自校验；可用右侧「验签」确认", C.success)

        if not self.signature_input.toPlainText().strip():
            self.signature_input.setPlainText(str(result["signature"]))
        if self._sign_file_mode:
            if not self.verify_file_field.path():
                self.verify_file_field.set_path(self.sign_file_field.path())
        elif not self.verify_message_input.toPlainText():
            self.verify_message_input.setPlainText(self.message.toPlainText())

    def _copy_signature(self):
        text = self.signature_edit.text()
        if not text:
            self._say(self.sign_message, "还没有可复制的签名", C.warning)
            return
        copy_with_toast(self.signature_edit, text)
        self._say(self.sign_message, "签名已复制到剪贴板", C.success)

    def _suggested_signature_path(self):
        """文件签名沿用 <原文件名>.sign；文字签名没有文件名，用 签名.sign。"""
        if self.sign_file_radio.isChecked():
            target = self.sign_file_field.path()
            if target:
                return tss.signature_path(target)
        return os.path.join(os.path.expanduser("~"), "签名" + tss.SIGN_SUFFIX)

    def _save_signature(self):
        text = self.signature_edit.text()
        if not text:
            self._say(self.sign_message, "还没有可保存的签名", C.warning)
            return
        path, _selected = QFileDialog.getSaveFileName(
            self, "保存签名", self._suggested_signature_path(),
            "签名文件 (*.sign);;所有文件 (*.*)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += tss.SIGN_SUFFIX
        try:
            tss.save_signature(path, text)
        except (OSError, ValueError) as exc:
            self._say(self.sign_message, "保存失败：%s" % exc, C.danger)
            return
        self._say(self.sign_message, "签名已保存：%s" % path, C.success)
        show_toast(self.signature_edit, "已保存")

    # ───────────── 验签 ─────────────

    def _signature_text(self):
        if self.signature_file_radio.isChecked():
            path = self.signature_field.path()
            if not path:
                raise ValueError("请先选择签名文件")
            if not os.path.isfile(path):
                raise ValueError("签名文件不存在：%s" % path)
            return tss.read_signature(path)
        return "".join(self.signature_input.toPlainText().split()).lower()

    def _verify(self):
        self._say(self.verify_message, "")
        public_key = self.pub_edit.text().strip().lower()
        if not public_key:
            self._say(self.verify_message, "验签失败：请填写组公钥，或使用上方份额取得组公钥",
                      C.danger)
            return
        try:
            signature = self._signature_text()
            tss.split_signature(signature)
        except ValueError as exc:
            self.verify_result.setText("验签未完成")
            self.verify_result.setStyleSheet("color: %s;" % C.danger)
            self._say(self.verify_message, "验签失败：%s" % exc, C.danger)
            return

        file_mode = self.verify_file_radio.isChecked()
        if file_mode:
            path = self.verify_file_field.path()
            if not path:
                self._say(self.verify_message, "验签失败：请先选择要验证的文件", C.danger)
                return
            if not os.path.isfile(path):
                self._say(self.verify_message, "验签失败：待验证的文件不存在：%s" % path, C.danger)
                return
            work = lambda: tss.verify_file(public_key, path, signature)   # noqa: E731
            self._say(self.verify_message, "正在按 8 MiB 分块计算 SHA-384 摘要并验签…")
        else:
            message = self.verify_message_input.toPlainText()
            work = lambda: tss.threshold_verify(public_key, message, signature)   # noqa: E731
            self._say(self.verify_message, "正在验签…")

        self._verify_file_mode = file_mode
        self._set_busy(True, "验签")
        self.verify_result.setText("正在验签…")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        run_async(self, work, self._verified)

    def _verified(self, ok, error):
        self._set_busy(False)
        if error is not None:
            self.verify_result.setText("验签未完成")
            self.verify_result.setStyleSheet("color: %s;" % C.danger)
            self._say(self.verify_message, "验签失败：%s" % error, C.danger)
            return
        if ok:
            self.verify_result.setText("数字签名验证通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.success)
            if self._verify_file_mode:
                self._say(self.verify_message,
                          "文件的 SHA-384 摘要一致，z·G == R + e·组公钥 成立："
                          "这个文件确实由该组签发，且未被篡改。", C.success)
            else:
                self._say(self.verify_message,
                          "z·G == R + e·组公钥 成立：这条消息确实由该组签发，且未被篡改。",
                          C.success)
        else:
            self.verify_result.setText("数字签名验证未能通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.danger)
            if self._verify_file_mode:
                self._say(self.verify_message,
                          "文件的 SHA-384 摘要、签名或组公钥至少有一项不匹配。", C.danger)
            else:
                self._say(self.verify_message, "消息、签名或组公钥至少有一项不匹配。", C.danger)

    # ───────────── 重置 ─────────────

    def _reset_sign(self):
        self.message.clear()
        self.sign_file_field.set_path("")
        self.result_view.clear()
        self.signature_edit.clear()
        self._say(self.sign_message, "")

    def _reset_verify(self):
        self.verify_message_input.clear()
        self.verify_file_field.set_path("")
        self.signature_input.clear()
        self.signature_field.set_path("")
        self.verify_result.setText("等待验签")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        self._say(self.verify_message, "")
