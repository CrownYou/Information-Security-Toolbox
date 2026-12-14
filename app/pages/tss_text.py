# -*- coding: utf-8 -*-
"""门限文字加解密页：组公钥加密文字，t 份份额协作解密并列出 D_i。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.core import threshold as tss
from app.core.encoding import CIPHER_ENCODINGS
from app.pages.base import PageBase
from app.pages.tss_common import SharePanel
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, TextArea, copy_with_toast, form_row, hint, make_button, mono_font, muted,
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


class TssTextPage(PageBase):
    def __init__(self):
        super().__init__(
            "文字加解密",
            "用组公钥加密一段文字，得到 Base64 或 emoji 密文；解密时至少需要 t 份份额，"
            "页面会列出每一方的 D_i 和还原出来的明文。")

        self._busy = False
        self.panel = SharePanel(on_change=self._sync_public)
        self.add_widget(self.panel)

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        left = Card("① 加密文字")
        right = Card("② 解密密文")
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 加密 ─────────────

        self.cipher_encoding = QComboBox()
        self.cipher_encoding.addItems(CIPHER_ENCODINGS)
        left.add(form_row("密文编码", self.cipher_encoding))
        left.add(hint("Base64 和 emoji 只是密文的外观，解密时要选同一个；切换编码不会清空已有文字。"))

        left.add(muted("组公钥（来自上方份额或会话缓存）"))
        self.pub_edit = QLineEdit()
        self.pub_edit.setReadOnly(True)
        self.pub_edit.setFont(mono_font())
        self.pub_edit.setPlaceholderText("生成密钥对或导入份额文件后自动填入")
        left.add(self.pub_edit)

        left.add(muted("待加密文字"))
        self.plain = TextArea(120)
        self.plain.setPlaceholderText("要加密的文字")
        left.add(self.plain)

        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        left.add(_button_row(self.encrypt_button, make_button("重置", "ghost", self._reset_encrypt)))

        self.cipher_out = TextArea(150, read_only=True)
        self.cipher_out.setPlaceholderText("加密结果（Base64 或 emoji）")
        left.add(_labeled_result("密文（可整段复制）", self.cipher_out, self._copy_cipher))
        self.enc_message = self._message_label()
        left.add(self.enc_message)
        left.add(hint("密文是门限密文包的 Base64 表示（emoji 只是换一层外观）；同一段文字每次加密结果都不同，"
                      "解密需要至少 t 份同一组的份额。"))

        # ───────────── 解密 ─────────────

        right.add(muted("粘贴密文（Base64 或 emoji）"))
        self.cipher_in = TextArea(120)
        self.cipher_in.setPlaceholderText("粘贴要解密的密文")
        right.add(self.cipher_in)

        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        right.add(_button_row(self.decrypt_button, make_button("重置", "ghost", self._reset_decrypt)))

        right.add(muted("解密份额（D_i = s_i·u）"))
        self.partials = TextArea(90, read_only=True)
        self.partials.setPlaceholderText("每方用自己那份算出的 D_i")
        right.add(self.partials)

        self.plain_out = TextArea(110, read_only=True)
        self.plain_out.setPlaceholderText("还原的明文")
        right.add(_labeled_result("还原的明文", self.plain_out, self._copy_plain))
        self.dec_message = self._message_label()
        right.add(self.dec_message)
        right.add(hint("先「导入份额文件」选中至少 t 份，再点「解密」；少于 t 份会直接告诉你还差几份。"))

        self._sync_public()

    # ───────────── 状态 ─────────────

    def _message_label(self):
        label = QLabel("")
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_public(self):
        self.pub_edit.setText(self.panel.public_key())

    def _set_busy(self, busy, action=None):
        for button in (self.encrypt_button, self.decrypt_button):
            button.setEnabled(not busy)
        if busy:
            target = self.encrypt_button if action == "加密" else self.decrypt_button
            target.setText(action + "中…")
        else:
            self.encrypt_button.setText("加密")
            self.decrypt_button.setText("解密")

    # ───────────── 加密 ─────────────

    def _encrypt(self):
        self._say(self.enc_message, "")
        public_key = self.panel.public_key()
        if not public_key:
            self._say(self.enc_message,
                      "加密失败：请先使用上方「使用刚生成的份额」，或导入份额文件取得组公钥",
                      C.danger)
            return
        message = self.plain.toPlainText()
        if not message:
            self._say(self.enc_message, "加密失败：请先输入要加密的文字", C.danger)
            return

        self._set_busy(True, "加密")
        self._say(self.enc_message, "正在加密…")
        run_async(self, lambda: tss.threshold_encrypt(public_key, message), self._encrypted)

    def _encrypted(self, package, error):
        self._set_busy(False)
        if error is not None:
            self.cipher_out.clear()
            self._say(self.enc_message, "加密失败：%s" % error, C.danger)
            return
        if not package.get("ok"):
            self.cipher_out.clear()
            self._say(self.enc_message, "加密失败：%s" % package.get("error", "未知原因"), C.danger)
            return
        encoded = tss.package_to_text(package, self.cipher_encoding.currentText())
        self.cipher_out.setPlainText(encoded)
        plain_bytes = len(self.plain.toPlainText().encode("utf-8"))
        self._say(self.enc_message, "加密完成：明文 %d 字节，密文 %d 字符，可复制到右侧解密"
                  % (plain_bytes, len(encoded)), C.success)

    # ───────────── 解密 ─────────────

    def _decrypt(self):
        self._say(self.dec_message, "")
        code = self.cipher_in.toPlainText().strip()
        if not code:
            self._say(self.dec_message, "解密失败：请先在右侧粘贴密文", C.danger)
            return
        reason = self.panel.shortage()
        if reason:
            self._say(self.dec_message, "解密失败：%s" % reason, C.danger)
            return
        try:
            package = tss.package_from_text(code, self.cipher_encoding.currentText())
        except ValueError as exc:
            self._say(self.dec_message, "解密失败：%s" % exc, C.danger)
            return

        shares = self.panel.selected_shares()
        self._set_busy(True, "解密")
        self._say(self.dec_message, "正在解密…")
        self.partials.clear()
        self.plain_out.clear()
        run_async(self, lambda: tss.threshold_decrypt(package, shares), self._decrypted)

    def _decrypted(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.dec_message, "解密失败：%s" % error, C.danger)
            return
        if not result.get("ok"):
            self._say(self.dec_message, "解密失败：%s" % result.get("error", "未知原因"), C.danger)
            return
        lines = ["参与方 %-2d  D_i = %s" % (partial.get("index"),
                                            tss.short(partial.get("value"), 16, 12))
                 for partial in result.get("partials", [])]
        self.partials.setPlainText("\n".join(lines) if lines else "（没有返回解密份额）")
        plaintext = result.get("plaintext", b"")
        try:
            text = plaintext.decode("utf-8")
        except UnicodeDecodeError:
            text = "（不是 UTF-8 文本，按十六进制显示）\n" + plaintext.hex()
        self.plain_out.setPlainText(text)
        self._say(self.dec_message, "解密成功，明文 %d 字节" % len(plaintext), C.success)

    # ───────────── 复制与重置 ─────────────

    def _copy_cipher(self):
        self._copy(self.cipher_out, self.enc_message)

    def _copy_plain(self):
        self._copy(self.plain_out, self.dec_message)

    def _copy(self, area, message_label):
        text = area.toPlainText()
        if not text:
            self._say(message_label, "还没有可复制的内容", C.warning)
            return
        copy_with_toast(area, text)
        self._say(message_label, "已复制到剪贴板", C.success)

    def _reset_encrypt(self):
        self.plain.clear()
        self.cipher_out.clear()
        self._say(self.enc_message, "")

    def _reset_decrypt(self):
        self.cipher_in.clear()
        self.partials.clear()
        self.plain_out.clear()
        self._say(self.dec_message, "")
