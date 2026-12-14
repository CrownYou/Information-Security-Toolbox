# -*- coding: utf-8 -*-
"""文字同态加密页：加密 V1/V2，密文做加法、减法或乘法，再解密看结果。"""
import os

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from app.core import ckks
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, muted,
)

MODE_SYMMETRIC = "对称加密"
MODE_ASYMMETRIC = "非对称加密"
TYPE_TEXT = "文字"
TYPE_VECTOR = "向量"
OP_ADD = "A + B"
OP_SUB = "A − B"
OP_MUL = "A × 乘数"
OPS = (OP_ADD, OP_SUB, OP_MUL)


def _labeled_row(title, widget, width=96):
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


def _read(path):
    if not os.path.isfile(path):
        raise ValueError("文件不存在：%s" % path)
    return ckks.read_key(path)


def _parse_factor(text):
    raw = (text or "").strip()
    if not raw:
        raise ValueError("请填写乘数（数字或 [1, 2, 3] 这样的向量）")
    try:
        return float(raw)
    except ValueError:
        return ckks.parse_plain_vector(raw)


def _run_encrypt(job):
    if job["mode"] == MODE_SYMMETRIC:
        context = ckks.load_symmetric_context(_read(job["key"]))
    else:
        context = ckks.load_public_context(_read(job["public"]))
    values = (ckks.text_to_vector(job["text"]) if job["type"] == TYPE_TEXT
              else ckks.parse_plain_vector(job["text"]))
    payload = ckks.encrypt_vector(values, context)
    ckks.save_key(job["out"], payload)
    return len(values), len(payload)


def _run_compute(job):
    if job["mode"] == MODE_SYMMETRIC:
        context = ckks.load_symmetric_context(_read(job["key"]))
    else:
        context = ckks.load_public_context(_read(job["public"]))
    first = _read(job["a"])
    if job["op"] == OP_MUL:
        payload = ckks.multiply(first, job["factor"], context)
    else:
        second = _read(job["b"])
        first_cipher = ckks.load_cipher(first, context)
        second_cipher = ckks.load_cipher(second, context)
        if first_cipher.size() != second_cipher.size():
            raise ValueError("两个密文长度不同（A 有 %d 个数字，B 有 %d 个），"
                             "同态加减要求长度一致，请用长度相同的明文重新加密。"
                             % (first_cipher.size(), second_cipher.size()))
        payload = (ckks.add(first, second, context) if job["op"] == OP_ADD
                   else ckks.subtract(first, second, context))
    ckks.save_key(job["out"], payload)
    return len(payload)


def _run_decrypt(job):
    if job["mode"] == MODE_SYMMETRIC:
        context = ckks.load_symmetric_context(_read(job["key"]))
        secret = None
    else:
        context, secret = ckks.load_private_context(_read(job["private"]), job["password"])
    return ckks.decrypt_vector(_read(job["cipher"]), context, secret)


class CkksWordPage(PageBase):
    def __init__(self):
        super().__init__(
            "文字同态加密",
            "用 CKKS 把文字或向量加密，密文之间可以直接相加、相减或乘一个明文数，"
            "解密后再还原结果。密钥与密文格式和原版一致。")
        self._busy = False

        keys = Card("密钥与方式")
        self.add_widget(keys)
        self.mode = QComboBox()
        self.mode.addItems([MODE_SYMMETRIC, MODE_ASYMMETRIC])
        keys.add(_labeled_row("密钥方式", self.mode))

        symmetric = QWidget()
        symmetric_layout = QVBoxLayout(symmetric)
        symmetric_layout.setContentsMargins(0, 0, 0, 0)
        symmetric_layout.setSpacing(SPACE["sm"])
        self.symmetric_field = PathField("CKKS 对称密钥（.he）",
                                         file_filter="CKKS 对称密钥 (*.he);;所有文件 (*.*)")
        symmetric_layout.addWidget(self.symmetric_field)
        self.symmetric_holder = symmetric
        keys.add(self.symmetric_holder)

        asymmetric = QWidget()
        asymmetric_layout = QVBoxLayout(asymmetric)
        asymmetric_layout.setContentsMargins(0, 0, 0, 0)
        asymmetric_layout.setSpacing(SPACE["sm"])
        self.public_field = PathField("加密用的公钥（.hepk）",
                                      file_filter="CKKS 公钥 (*.hepk);;所有文件 (*.*)")
        self.private_field = PathField("解密用的私钥（.hesk）",
                                       file_filter="CKKS 私钥 (*.hesk);;所有文件 (*.*)")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("私钥带口令时填，没有口令就留空")
        for field, path in (
                (self.symmetric_field, ckks.default_symmetric_path(ckks.DEFAULT_SCALE_BITS)),
                (self.public_field, ckks.default_public_path(ckks.DEFAULT_SCALE_BITS)),
                (self.private_field, ckks.default_private_path(ckks.DEFAULT_SCALE_BITS))):
            if os.path.isfile(path):
                field.set_path(path)
        asymmetric_layout.addWidget(self.public_field)
        asymmetric_layout.addWidget(self.private_field)
        asymmetric_layout.addWidget(_labeled_row("私钥口令", self.password))
        self.asymmetric_holder = asymmetric
        keys.add(self.asymmetric_holder)

        keys.add(hint("对称密钥一个文件就能加解密；非对称方式用公钥加密、私钥解密。"
                      "私钥带口令时在解密前填上口令，添加口令请用「同态私钥设置密码」页。"))

        left = Card("加密 V1")
        right = Card("加密 V2")
        self.add_row(left, right)

        self.types = []
        self.inputs = []
        self.lengths = []
        self.out_fields = []
        self.encrypt_buttons = []
        self.encrypt_messages = []
        for index, (card, title) in enumerate(((left, "V1"), (right, "V2"))):
            kind = QComboBox()
            kind.addItems([TYPE_TEXT, TYPE_VECTOR])
            card.add(_labeled_row("明文类型", kind, 72))
            area = TextArea(110)
            area.setPlaceholderText("要加密的文字，或 [1, 2, 3] 这样的向量")
            card.add(area)
            length = muted("长度：0")
            card.add(length)
            button = make_button("加密并保存密文", "primary", lambda _=index: self._encrypt(_))
            card.add(_button_row(button))
            field = PathField("密文文件", file_filter="CKKS 密文 (*.txt);;所有文件 (*.*)")
            default = ckks.default_vector_path("HE(%s).txt" % title)
            field.set_path(default)
            card.add(field)
            message = QLabel("")
            message.setWordWrap(True)
            message.setStyleSheet("color: %s;" % C.text_muted)
            card.add(message)

            self.types.append(kind)
            self.inputs.append(area)
            self.lengths.append(length)
            self.out_fields.append(field)
            self.encrypt_buttons.append(button)
            self.encrypt_messages.append(message)

            kind.currentTextChanged.connect(lambda _=None, i=index: self._update_length(i))
            area.textChanged.connect(lambda i=index: self._update_length(i))

        ops = Card("同态运算与解密")
        self.add_widget(ops)

        pair_row = QHBoxLayout()
        pair_row.setSpacing(SPACE["md"])
        self.a_field = PathField("密文 A", file_filter="CKKS 密文 (*.txt);;所有文件 (*.*)")
        self.b_field = PathField("密文 B", file_filter="CKKS 密文 (*.txt);;所有文件 (*.*)")
        self.a_field.set_path(ckks.default_vector_path("HE(V1).txt"))
        self.b_field.set_path(ckks.default_vector_path("HE(V2).txt"))
        pair_row.addWidget(self.a_field, 1)
        pair_row.addWidget(self.b_field, 1)
        pair_holder = QWidget()
        pair_holder.setLayout(pair_row)
        ops.add(pair_holder)

        self.op = QComboBox()
        self.op.addItems(list(OPS))
        ops.add(_labeled_row("运算", self.op, 72))

        self.factor = QLineEdit()
        self.factor.setPlaceholderText("如 2 或 [1, 2, 3]，只有 A × 乘数时用到")
        factor_row = _labeled_row("乘数", self.factor, 72)
        self.factor_holder = factor_row
        ops.add(self.factor_holder)

        self.compute_button = make_button("计算并保存结果密文", "primary", self._compute)
        self.decrypt_button = make_button("解密结果", "secondary", self._decrypt_result)
        self.decrypt_a_button = make_button("解密 A", "ghost", self._decrypt_a)
        ops.add(_button_row(self.compute_button, self.decrypt_button, self.decrypt_a_button))

        self.result_field = PathField("结果密文", file_filter="CKKS 密文 (*.txt);;所有文件 (*.*)")
        ops.add(self.result_field)

        self.result_view = TextArea(100, read_only=True)
        ops.add(_labeled_result("解密结果（四舍五入为整数）", self.result_view, self._copy_result))
        self.restored = TextArea(64, read_only=True)
        ops.add(_labeled_result("按文字还原", self.restored, self._copy_restored))

        self.status = QLabel("")
        self.status.setWordWrap(True)
        ops.add(self.status)
        ops.add(hint("CKKS 是近似加密，解密结果有约 1e-6 的误差，这里按四舍五入显示整数。"
                     "文字会先转成 Base32 的整数向量再加解密；两段文字密文直接相加一般不再是一段文字，"
                     "原版也是先做减法再还原文字。"))
        ops.add(hint("密文文件就是 Base85 文本，和原版 CKKS_Vectors 里的 .txt 相同，两边可以互相读取。"))

        self.mode.currentTextChanged.connect(self._sync_mode)
        self.op.currentTextChanged.connect(self._sync_op)
        self._sync_mode()
        self._sync_op()
        if not ckks.is_available():
            self._say(ckks.INSTALL_HINT, C.warning)

    # ───────────── 界面状态 ─────────────

    def _say(self, text, color=None):
        self.status.setText(text)
        self.status.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _say_at(self, index, text, color=None):
        label = self.encrypt_messages[index]
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_mode(self, *_):
        symmetric = self.mode.currentText() == MODE_SYMMETRIC
        self.symmetric_holder.setVisible(symmetric)
        self.asymmetric_holder.setVisible(not symmetric)

    def _sync_op(self, *_):
        self.factor_holder.setVisible(self.op.currentText() == OP_MUL)
        name = {OP_ADD: "HE(V1)_plus_HE(V2).txt",
                OP_SUB: "HE(V1)_minus_HE(V2).txt",
                OP_MUL: "HE(V1)_times_factor.txt"}.get(self.op.currentText(), "HE(result).txt")
        current = self.result_field.path()
        if not current or os.path.basename(current).startswith("HE("):
            self.result_field.set_path(ckks.default_vector_path(name))

    def _update_length(self, index):
        text = self.inputs[index].toPlainText().strip()
        if not text:
            self.lengths[index].setText("长度：0")
            return
        kind = self.types[index].currentText()
        try:
            values = (ckks.text_to_vector(text) if kind == TYPE_TEXT
                      else ckks.parse_plain_vector(text))
        except ValueError:
            self.lengths[index].setText("长度：格式错误")
            return
        self.lengths[index].setText("长度：%d" % len(values))

    def _busy_start(self, text):
        self._busy = True
        for button in (self.encrypt_buttons[0], self.encrypt_buttons[1], self.compute_button,
                       self.decrypt_button, self.decrypt_a_button):
            button.setEnabled(False)
        self._say(text)

    def _busy_end(self):
        self._busy = False
        for button in (self.encrypt_buttons[0], self.encrypt_buttons[1], self.compute_button,
                       self.decrypt_button, self.decrypt_a_button):
            button.setEnabled(True)

    # ───────────── 取参数 ─────────────

    def _require(self, field, what):
        path = field.path()
        if not path:
            raise ValueError("请先选择%s" % what)
        if not os.path.isfile(path):
            raise ValueError("%s不存在：%s" % (what, path))
        return path

    def _encrypt_job(self, index):
        text = self.inputs[index].toPlainText().strip()
        if not text:
            raise ValueError("请先输入要加密的明文")
        out = self.out_fields[index].path()
        if not out:
            raise ValueError("请填写密文保存位置")
        job = {"mode": self.mode.currentText(), "type": self.types[index].currentText(),
               "text": text, "out": out}
        if job["mode"] == MODE_SYMMETRIC:
            job["key"] = self._require(self.symmetric_field, "CKKS 对称密钥")
        else:
            job["public"] = self._require(self.public_field, "加密用的公钥")
        return job

    def _compute_job(self):
        job = {"mode": self.mode.currentText(), "op": self.op.currentText(),
               "a": self._require(self.a_field, "密文 A"),
               "out": self.result_field.path()}
        if not job["out"]:
            raise ValueError("请填写结果密文的保存位置")
        if job["mode"] == MODE_SYMMETRIC:
            job["key"] = self._require(self.symmetric_field, "CKKS 对称密钥")
        else:
            job["public"] = self._require(self.public_field, "加密用的公钥")
        if job["op"] == OP_MUL:
            job["factor"] = _parse_factor(self.factor.text())
        else:
            job["b"] = self._require(self.b_field, "密文 B")
        return job

    def _decrypt_job(self, path):
        job = {"mode": self.mode.currentText(), "cipher": path}
        if job["mode"] == MODE_SYMMETRIC:
            job["key"] = self._require(self.symmetric_field, "CKKS 对称密钥")
        else:
            job["private"] = self._require(self.private_field, "解密用的私钥")
            job["password"] = self.password.text()
        return job

    # ───────────── 动作 ─────────────

    def _encrypt(self, index):
        if self._busy:
            return
        self._say_at(index, "")
        try:
            job = self._encrypt_job(index)
        except ValueError as exc:
            self._say_at(index, "加密失败：%s" % exc, C.danger)
            return
        self._busy_start("正在读取密钥并加密……")
        run_async(self, lambda: _run_encrypt(job),
                  lambda value, error: self._encrypted(index, value, error))

    def _encrypted(self, index, value, error):
        self._busy_end()
        if error is not None:
            self._say_at(index, "加密失败：%s" % error, C.danger)
            return
        count, size = value
        self._say_at(index, "已加密 %d 个数字，密文 %s 字节，保存在 %s"
                     % (count, format(size, ","), self.out_fields[index].path()), C.success)
        self._say("V%d 的密文已保存，可以继续加密另一段或做同态运算。" % (index + 1), C.success)

    def _compute(self):
        if self._busy:
            return
        self._say("")
        try:
            job = self._compute_job()
        except ValueError as exc:
            self._say("运算失败：%s" % exc, C.danger)
            return
        self._busy_start("正在读取密钥和密文并计算……")
        run_async(self, lambda: _run_compute(job),
                  lambda value, error: self._computed(job, value, error))

    def _computed(self, job, value, error):
        self._busy_end()
        if error is not None:
            self._say("运算失败：%s" % error, C.danger)
            return
        self.result_field.set_path(job["out"])
        self._say("已按「%s」计算结果，密文 %s 字节，保存在 %s"
                  % (job["op"], format(value, ","), job["out"]), C.success)

    def _decrypt_result(self):
        self._decrypt_from(self.result_field.path())

    def _decrypt_a(self):
        self._decrypt_from(self.a_field.path())

    def _decrypt_from(self, path):
        if self._busy:
            return
        self._say("")
        if not path:
            self._say("请先选择要解密的密文文件", C.danger)
            return
        try:
            job = self._decrypt_job(path)
        except ValueError as exc:
            self._say("解密失败：%s" % exc, C.danger)
            return
        self._busy_start("正在读取密钥并解密……")
        run_async(self, lambda: _run_decrypt(job),
                  lambda value, error: self._decrypted(path, value, error))

    def _decrypted(self, path, value, error):
        self._busy_end()
        if error is not None:
            self.result_view.clear()
            self.restored.clear()
            self._say("解密失败：%s" % error, C.danger)
            return
        rounded = ckks.round_vector(value)
        self.result_view.setPlainText(ckks.format_vector(rounded))
        try:
            text = ckks.vector_to_text(rounded)
        except ValueError:
            self.restored.setPlainText("（这组数字不是文字编码，无法还原成文字）")
            note = "解密得到 %d 个数字。" % len(rounded)
        else:
            self.restored.setPlainText(text)
            note = "解密得到 %d 个数字，能还原成文字。" % len(rounded)
        self._say("已解密 %s：%s" % (os.path.basename(path), note), C.success)

    def _copy(self, area, name):
        text = area.toPlainText()
        if not text:
            self._say("还没有可复制的%s" % name, C.warning)
            return
        copy_with_toast(area, text)
        self._say("%s已复制到剪贴板" % name, C.success)

    def _copy_result(self):
        self._copy(self.result_view, "解密结果")

    def _copy_restored(self):
        self._copy(self.restored, "还原的文字")
