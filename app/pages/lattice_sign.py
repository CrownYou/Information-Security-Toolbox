# -*- coding: utf-8 -*-
"""ML-DSA 后量子数字签名与验签页：支持 ML-DSA-44/65/87、文字和文件。"""
import os

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QRadioButton, QVBoxLayout,
    QWidget,
)

from app.core import mldsa
from app.pages.aes_file import page_qss
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted, show_toast,
)


PUBLIC_FILTER = "ML-DSA 公钥 (*.mldsapub)"
PRIVATE_FILTER = "ML-DSA 私钥 (*.mldsask)"
SIGNATURE_FILTER = "ML-DSA 签名 (*.sign)"
PARAMETER_NOTE = (
    "ML-DSA-44 / 65 / 87 是 NIST FIPS 204 的三组标准参数，分别对应 NIST 安全等级 "
    "2 / 3 / 5。等级越高越安全，密钥和签名也越大、越慢；默认 ML-DSA-65。")

mldsa.refresh_backends()
PQC_AVAILABLE = any(mldsa.available(name) for name in mldsa.ALGORITHMS)
PQC_ERROR = ""
if not PQC_AVAILABLE:
    PQC_ERROR = (mldsa.dependency_error(mldsa.DEFAULT_ALGORITHM)
                 + "按钮已禁用；先执行 pip install pqcrypto，再重新打开本页。")


def _labeled_row(title, widget):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(title)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(96)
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


def _sizes_text(algorithm):
    sizes = mldsa.PARAMETERS[algorithm]
    return ("长度（%s）：公钥 %d B｜私钥 %d B｜签名 %d B"
            % (algorithm, sizes.public_bytes, sizes.secret_bytes, sizes.signature_bytes))


def _all_sizes_text():
    lines = ["三组参数的公钥 / 私钥 / 签名字节数："]
    for name in mldsa.ALGORITHMS:
        sizes = mldsa.PARAMETERS[name]
        lines.append("%s：公钥 %d B｜私钥 %d B｜签名 %d B"
                     % (name, sizes.public_bytes, sizes.secret_bytes, sizes.signature_bytes))
    return "\n".join(lines)


def _password_edit(placeholder):
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText(placeholder)
    return edit


def _private_path_for(public_path):
    base, extension = os.path.splitext(public_path)
    if extension.lower() == mldsa.PUBLIC_SUFFIX:
        return base + mldsa.PRIVATE_SUFFIX
    return public_path + mldsa.PRIVATE_SUFFIX


class LatticeSignPage(PageBase):
    def __init__(self):
        super().__init__(
            "ML-DSA 数字签名与验签",
            "用 pqcrypto 的 ML-DSA-44 / ML-DSA-65 / ML-DSA-87 做后量子数字签名，默认 ML-DSA-65。"
            "私钥可设口令；左侧选文字或文件、用私钥生成 Base64 签名；右侧用公钥验签并显示通过或未通过。")
        self.setStyleSheet(page_qss())
        self._busy = False
        self.timings = {}
        mldsa.refresh_backends()
        available_algorithms = [name for name in mldsa.ALGORITHMS if mldsa.available(name)]
        self.pqc_available = bool(available_algorithms)

        left = Card("数字签名")
        right = Card("验证签名")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.algorithm = QComboBox()
        self.algorithm.addItems(available_algorithms or list(mldsa.ALGORITHMS))
        if mldsa.DEFAULT_ALGORITHM in available_algorithms:
            self.algorithm.setCurrentText(mldsa.DEFAULT_ALGORITHM)
        elif not available_algorithms:
            self.algorithm.setCurrentText(mldsa.DEFAULT_ALGORITHM)
        self.algorithm.setToolTip(PARAMETER_NOTE)
        left.add(_labeled_row("参数集", self.algorithm))
        self.parameter_help = hint(PARAMETER_NOTE)
        left.add(self.parameter_help)
        self.parameter_sizes_label = hint(_all_sizes_text())
        self.parameter_sizes_label.setToolTip(
            "ML-DSA-44 对应 NIST 安全等级 2，ML-DSA-65 对应 3，ML-DSA-87 对应 5。")
        left.add(self.parameter_sizes_label)

        self.generate_password = _password_edit("生成密钥时给私钥设置口令，留空表示不加密")
        self.generate_password_confirm = _password_edit("再次输入生成用私钥口令")
        self.generate_password.setToolTip("只用于即将生成的密钥对；留空表示私钥不加密。")
        self.generate_password_confirm.setToolTip("两次输入必须一致，否则不会生成密钥。")
        left.add(_labeled_row("私钥口令", self.generate_password))
        left.add(_labeled_row("确认私钥口令", self.generate_password_confirm))
        self.generate_button = make_button("生成密钥对并保存…", "primary", self._generate_keypair)
        left.add(_button_row(self.generate_button))

        self.private_field = PathField("签名用私钥", file_filter=PRIVATE_FILTER)
        left.add(self.private_field)
        self.sign_password = _password_edit("私钥没有口令时留空")
        left.add(_labeled_row("私钥口令", self.sign_password))

        self.sign_word_radio = QRadioButton("签名文字")
        self.sign_file_radio = QRadioButton("签名文件")
        self.sign_word_radio.setChecked(True)
        left.add(_radio_row(self.sign_word_radio, self.sign_file_radio))

        self.sign_text = TextArea(86)
        self.sign_text.setPlaceholderText("要签名的文字（按 UTF-8 原始字节签名）")
        left.add(self.sign_text)

        self.sign_target_field = PathField("待签名文件", file_filter="所有文件 (*.*)")
        self.sign_target_field.setVisible(False)
        left.add(self.sign_target_field)

        self.sign_button = make_button("生成签名", "primary", self._sign)
        left.add(_button_row(self.sign_button, make_button("重置", "ghost", self._reset_sign)))

        self.signature_out = TextArea(96, read_only=True)
        self.signature_out.setPlaceholderText("签名结果（Base64）")
        left.add(_labeled_result("签名结果（Base64）", self.signature_out, self._copy_signature))

        self.save_button = make_button("保存签名到文件", "ghost", self._save_signature)
        left.add(_button_row(self.save_button))

        self.sign_message = self._message_label()
        left.add(self.sign_message)

        self.sizes_label = QLabel(_sizes_text(self.algorithm.currentText()))
        self.sizes_label.setWordWrap(True)
        left.add(self.sizes_label)
        self.timing_label = QLabel("耗时：尚未运行")
        self.timing_label.setWordWrap(True)
        left.add(self.timing_label)

        self.dependency_note = QLabel(PQC_ERROR)
        self.dependency_note.setWordWrap(True)
        self.dependency_note.setStyleSheet("color: %s;" % C.danger)
        if self.pqc_available:
            left.add(hint("pqcrypto 接口：keygen() 返回 (pk, sk)，sign(sk, msg) 返回签名字节，"
                          "verify(pk, msg, sig) 成功返回 None、失败抛异常；验签失败在这里显示为未通过。"))
        else:
            left.add(self.dependency_note)
        left.add(hint("ML-DSA 直接签完整消息：文字按 UTF-8 编码并保留换行，文件按原始字节读取，"
                      "都不先做摘要。签名是原始签名字节的 Base64；保存成 .sign 后内容与复制的一致。"
                      "ML-DSA 与 LWE 是两套不同的算法：LWE 的 .lwepk 不能用于这里的签名，"
                      "请使用本页生成的 .mldsask 私钥。生成时设置「私钥口令」后，私钥保存为 Encrypted: "
                      "文本容器，签名时要输入同一口令；留空则私钥不加密，请妥善保管。"
                      "已有 .mldsask 可到「ML-DSA 私钥设置使用密码」页添加、去除或修改口令。"))

        self.public_field = PathField("签名方公钥", file_filter=PUBLIC_FILTER)
        right.add(self.public_field)

        self.verify_word_radio = QRadioButton("验证文字")
        self.verify_file_radio = QRadioButton("验证文件")
        self.verify_word_radio.setChecked(True)
        right.add(_radio_row(self.verify_word_radio, self.verify_file_radio))

        self.verify_text = TextArea(86)
        self.verify_text.setPlaceholderText("要验签的文字（与签名时的文字完全一致）")
        right.add(self.verify_text)

        self.verify_target_field = PathField("待验签文件", file_filter="所有文件 (*.*)")
        self.verify_target_field.setVisible(False)
        right.add(self.verify_target_field)

        self.signature_text_radio = QRadioButton("输入数字签名")
        self.signature_file_radio = QRadioButton("选择签名文件")
        self.signature_text_radio.setChecked(True)
        right.add(_radio_row(self.signature_text_radio, self.signature_file_radio))

        self.signature_text = TextArea(72)
        self.signature_text.setPlaceholderText("粘贴 Base64 数字签名，可以带换行")
        right.add(self.signature_text)

        self.signature_field = PathField("签名文件", file_filter=SIGNATURE_FILTER)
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
        right.add(hint("公钥文件头带有参数集，验签时会自动使用对应的 ML-DSA-44 / 65 / 87，"
                       "不需要和左侧下拉框保持一致。签名、原文或公钥任一不匹配都会判定为未通过；"
                       "验签只读取文件，不会改动原文。选「选择签名文件」时可选择原文件旁的 <文件名>.sign。"))

        self.sign_file_radio.toggled.connect(self._sync_sign_target)
        self.verify_file_radio.toggled.connect(self._sync_verify_target)
        self.signature_file_radio.toggled.connect(self._sync_signature_source)
        self.algorithm.currentTextChanged.connect(self._algorithm_changed)
        self._sync_sign_target()
        self._sync_verify_target()
        self._sync_signature_source()
        self._refresh_actions()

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

    def _render_timings(self):
        parts = ["%s %.2f ms" % (label, self.timings[key])
                 for key, label in (("keygen", "密钥生成"), ("sign", "签名"), ("verify", "验签"))
                 if key in self.timings]
        self.timing_label.setText("耗时：" + "｜".join(parts) if parts else "耗时：尚未运行")

    def _render_sizes(self, algorithm):
        if algorithm in mldsa.PARAMETERS:
            self.sizes_label.setText(_sizes_text(algorithm))

    def _refresh_actions(self):
        ready = self.pqc_available and not self._busy
        for button in (self.generate_button, self.sign_button, self.verify_button):
            button.setEnabled(ready)
        self.algorithm.setEnabled(ready)
        self.save_button.setEnabled(ready and bool(self.signature_out.toPlainText()))

    def _set_busy(self, busy, action=None):
        self._busy = busy
        self.generate_button.setText(
            "生成中…" if busy and action == "生成密钥" else "生成密钥对并保存…")
        self.sign_button.setText("签名中…" if busy and action == "签名" else "生成签名")
        self.verify_button.setText("验签中…" if busy and action == "验签" else "验签")
        self._refresh_actions()

    def _algorithm_changed(self, text):
        self.timings.clear()
        self._render_timings()
        self._render_sizes(text)
        if self.signature_out.toPlainText():
            self.signature_out.clear()
        self._refresh_actions()
        self._say(self.sign_message,
                  "已切换为 %s：之后生成密钥将使用这个参数集，已填的密钥路径不受影响。" % text)

    def _generate_keypair(self):
        if not self.pqc_available or self._busy:
            return
        algorithm = self.algorithm.currentText()
        password = self.generate_password.text()
        try:
            mldsa.check_password_pair(password, self.generate_password_confirm.text())
        except ValueError as exc:
            self._say(self.sign_message,
                      "生成失败：%s，本次没有生成密钥。" % exc, C.danger)
            return
        if password and not password.strip():
            self._say(self.sign_message,
                      "生成失败：口令不能为空；不设口令时请把两行都留空。", C.danger)
            return
        default_public = mldsa.default_public_path(algorithm)
        public_path, _selected = QFileDialog.getSaveFileName(
            self, "生成 ML-DSA 密钥对并保存公钥", default_public,
            PUBLIC_FILTER)
        if not public_path:
            return
        if not os.path.splitext(public_path)[1]:
            public_path += mldsa.PUBLIC_SUFFIX
        private_path = _private_path_for(public_path)
        self.signature_out.clear()
        self.timings.clear()
        self._render_timings()
        self._set_busy(True, "生成密钥")
        self._say(self.sign_message, "正在生成 %s 密钥对并保存…" % algorithm)

        def work():
            pair = mldsa.keygen(algorithm)
            for path in (public_path, private_path):
                folder = os.path.dirname(os.path.abspath(path))
                if folder:
                    os.makedirs(folder, exist_ok=True)
            mldsa.save_public_key(public_path, pair.algorithm, pair.public_key)
            mldsa.save_private_key(private_path, pair.algorithm, pair.secret_key,
                                   password=password)
            return pair, public_path, private_path, bool(password)

        run_async(self, work, self._on_generated)

    def _on_generated(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.sign_message, "生成或保存失败：%s" % error, C.danger)
            return
        pair, public_path, private_path, protected = result
        self.private_field.set_path(private_path)
        self.public_field.set_path(public_path)
        self._reset_verify()
        self._render_sizes(pair.algorithm)
        self.timings["keygen"] = pair.elapsed_ms
        self._render_timings()
        password_note = ("私钥已用口令加密，签名时请在「私钥口令」输入框填入同一口令。"
                         if protected else "私钥没有口令，签名时把「私钥口令」留空即可。")
        self._say(self.sign_message,
                  "密钥对已生成并保存：%s，公钥 %d 字节、私钥 %d 字节，耗时 %.2f ms。"
                  "公钥已填入右侧，私钥已填入签名用私钥。%s"
                  % (pair.algorithm, pair.public_bytes, pair.secret_bytes, pair.elapsed_ms,
                     password_note),
                  C.success)

    def _sign(self):
        if not self.pqc_available or self._busy:
            return
        self.signature_out.clear()
        self._refresh_actions()
        self._say(self.sign_message, "")
        text_mode = self.sign_word_radio.isChecked()
        try:
            path = self.private_field.path()
            if not path:
                raise ValueError("请先选择私钥文件")
            if not os.path.isfile(path):
                raise ValueError("私钥文件不存在：%s" % path)
            private_key = mldsa.read_private_key(path, self.sign_password.text())
            if text_mode:
                text = self.sign_text.toPlainText()
                if not text.strip():
                    raise ValueError("请先输入要签名的文字")
                work = lambda: mldsa.sign_text(text, private_key.key,   # noqa: E731
                                                private_key.algorithm)
            else:
                target = self.sign_target_field.path()
                if not target:
                    raise ValueError("请先选择要签名的文件")
                if not os.path.isfile(target):
                    raise ValueError("待签名的文件不存在：%s" % target)
                work = lambda: mldsa.sign_file(target, private_key.key,   # noqa: E731
                                                private_key.algorithm)
        except (OSError, ValueError, mldsa.MlDsaUnavailableError) as exc:
            self._say(self.sign_message, "签名失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "签名")
        self._say(self.sign_message, "正在签名…")
        run_async(self, work, self._on_signed)

    def _on_signed(self, result, error):
        self._set_busy(False)
        if error is not None:
            self.signature_out.clear()
            self._refresh_actions()
            self._say(self.sign_message, "签名失败：%s" % error, C.danger)
            return
        self.signature_out.setPlainText(result.signature_b64)
        self.timings["sign"] = result.elapsed_ms
        self._render_timings()
        self._render_sizes(result.algorithm)
        self._refresh_actions()
        self._say(self.sign_message,
                  "签名成功：%s，签名 %d 字节（%d 个 Base64 字符），耗时 %.2f ms。"
                  % (result.algorithm, result.signature_bytes,
                     len(result.signature_b64), result.elapsed_ms), C.success)

    def _verify(self):
        if not self.pqc_available or self._busy:
            return
        self._say(self.verify_message, "")
        self.verify_result.setText("正在验签…")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        text_mode = self.verify_word_radio.isChecked()
        try:
            path = self.public_field.path()
            if not path:
                raise ValueError("请先选择公钥文件")
            if not os.path.isfile(path):
                raise ValueError("公钥文件不存在：%s" % path)
            public_key = mldsa.read_public_key(path)
            if self.signature_file_radio.isChecked():
                signature_path = self.signature_field.path()
                if not signature_path:
                    raise ValueError("请先选择签名文件")
                if not os.path.isfile(signature_path):
                    raise ValueError("签名文件不存在：%s" % signature_path)
                signature = mldsa.read_signature(signature_path)
            else:
                signature_text = self.signature_text.toPlainText()
                if not signature_text.strip():
                    raise ValueError("请先输入数字签名")
                signature = mldsa.signature_from_text(signature_text)
            if text_mode:
                text = self.verify_text.toPlainText()
                if not text.strip():
                    raise ValueError("请先输入要验签的文字")
                work = lambda: mldsa.verify_text(text, signature, public_key.key,   # noqa: E731
                                                public_key.algorithm)
            else:
                target = self.verify_target_field.path()
                if not target:
                    raise ValueError("请先选择要验签的文件")
                if not os.path.isfile(target):
                    raise ValueError("待验签的文件不存在：%s" % target)
                work = lambda: mldsa.verify_file(target, signature, public_key.key,   # noqa: E731
                                                public_key.algorithm)
        except (OSError, ValueError, mldsa.MlDsaUnavailableError) as exc:
            self.verify_result.setText("验签未完成")
            self.verify_result.setStyleSheet("color: %s;" % C.danger)
            self._say(self.verify_message, "验签失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "验签")
        self._say(self.verify_message, "正在验签…")
        run_async(self, work, self._on_verified)

    def _on_verified(self, result, error):
        self._set_busy(False)
        if error is not None:
            self.verify_result.setText("验签未完成")
            self.verify_result.setStyleSheet("color: %s;" % C.danger)
            self._say(self.verify_message, "验签失败：%s" % error, C.danger)
            return
        self.timings["verify"] = result.elapsed_ms
        self._render_timings()
        self._render_sizes(result.algorithm)
        if result.ok:
            self.verify_result.setText("数字签名验证通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.success)
            self._say(self.verify_message,
                      "验签通过：%s，公钥 %d 字节、签名 %d 字节，耗时 %.2f ms；"
                      "原文完整，签名与公钥匹配。"
                      % (result.algorithm, result.public_bytes,
                         result.signature_bytes, result.elapsed_ms), C.success)
        else:
            self.verify_result.setText("数字签名验证未能通过")
            self.verify_result.setStyleSheet("color: %s; font-weight: 600;" % C.danger)
            self._say(self.verify_message,
                      "验签未通过：%s；耗时 %.2f ms。"
                      % (result.reason or "签名、原文或公钥不匹配", result.elapsed_ms),
                      C.danger)

    def _copy_signature(self):
        text = self.signature_out.toPlainText()
        if not text:
            self._say(self.sign_message, "还没有可复制的签名", C.warning)
            return
        copy_with_toast(self.signature_out, text)
        self._say(self.sign_message, "签名已复制到剪贴板", C.success)

    def _suggested_signature_path(self):
        if self.sign_file_radio.isChecked():
            target = self.sign_target_field.path()
            if target:
                return target + mldsa.SIGN_SUFFIX
        return os.path.join(os.path.expanduser("~"), "签名" + mldsa.SIGN_SUFFIX)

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
            path += mldsa.SIGN_SUFFIX
        try:
            mldsa.save_signature(path, text)
        except (OSError, ValueError) as exc:
            self._say(self.sign_message, "保存失败：%s" % exc, C.danger)
            return
        self._say(self.sign_message, "签名已保存：%s" % path, C.success)
        show_toast(self.signature_out, "已保存")

    def _reset_sign(self):
        self.sign_text.clear()
        self.sign_target_field.set_path("")
        self.signature_out.clear()
        self.timings.pop("sign", None)
        self._render_timings()
        self._refresh_actions()
        self._say(self.sign_message, "")

    def _reset_verify(self):
        self.verify_text.clear()
        self.verify_target_field.set_path("")
        self.signature_text.clear()
        self.signature_field.set_path("")
        self.timings.pop("verify", None)
        self._render_timings()
        self.verify_result.setText("等待验签")
        self.verify_result.setStyleSheet("color: %s;" % C.text_muted)
        self._say(self.verify_message, "")
