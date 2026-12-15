# -*- coding: utf-8 -*-
"""LWE 文字加解密页：左边用公钥逐比特加密，右边用私钥解回来并看噪声余量。"""
import hashlib
import time

from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox,
    QVBoxLayout, QWidget,
)

from app.core import lattice
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, form_grid, hint, make_button, muted,
)

MAX_TEXT_BYTES = 512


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
    holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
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


def margin_report(stats, q):
    bits = stats["bits"]
    margins = stats["margins"]
    threshold = q // 4
    lines = []
    if stats["success_bits"] is None:
        lines.append("未载入私钥：无法试解，成功比特数未知。")
    else:
        lines.append("试解成功：%d / %d 比特（%.1f%%）"
                     % (stats["success_bits"], bits, stats["success_rate"] * 100.0))
    if margins:
        lines.append("余量（|c−a·s| 到 0 或 q/2 的距离）：平均 %.1f，最小 %d，最大 %d；"
                     "判定边界 q/4 = %d"
                     % (stats["avg_margin"], stats["min_margin"], max(margins), threshold))
        safe = sum(1 for value in margins if value < threshold // 2)
        near = sum(1 for value in margins if threshold // 2 <= value < threshold)
        edge = sum(1 for value in margins if value >= threshold)
        lines.append("余量分布：< q/8 有 %d 比特，q/8–q/4 有 %d 比特，≥ q/4 有 %d 比特。"
                     % (safe, near, edge))
        lines.append("前 32 个比特的余量：" + " ".join(str(value) for value in margins[:32]))
    return "\n".join(lines)


class LweTextPage(PageBase):
    def __init__(self):
        super().__init__(
            "LWE 文字加解密",
            "左边用公钥 (A, b) 逐比特加密，右边用私钥 s 解回来。公钥从 .lwepub 载入，"
            "私钥从 .lwepk 载入，两个文件分开保存。密文是 Base64 编码的紧凑二进制，"
            "每个比特带一个 a 向量和 c；噪声调大后解密开始出错。")

        self.params = None
        self.public = None
        self.secret = None
        self._busy = False
        self._syncing = False
        self._public_dirty = False
        self._secret_dirty = False

        param_card = Card("参数与密钥")
        self.add_widget(param_card)

        self.n_value = QSpinBox()
        self.n_value.setRange(lattice.MIN_N, lattice.MAX_N)
        self.n_value.setValue(lattice.DEFAULT_N)
        self.m_value = QSpinBox()
        self.m_value.setRange(2 * lattice.DEFAULT_N, 4 * lattice.DEFAULT_N)
        self.m_value.setValue(lattice.DEFAULT_M)
        self.q_box = QComboBox()
        for value in lattice.Q_CHOICES:
            self.q_box.addItem(str(value))
        self.q_box.setCurrentText(str(lattice.DEFAULT_Q))
        self.sigma_value = QDoubleSpinBox()
        self.sigma_value.setRange(lattice.MIN_SIGMA, lattice.MAX_SIGMA)
        self.sigma_value.setDecimals(1)
        self.sigma_value.setSingleStep(0.5)
        self.sigma_value.setValue(lattice.DEFAULT_SIGMA)

        for widget, width in ((self.n_value, 110), (self.m_value, 110),
                              (self.q_box, 120), (self.sigma_value, 110)):
            widget.setObjectName("ParamInput")
            widget.setFixedWidth(width)
            widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        param_card.add(form_grid((
            ("n（128–512）", self.n_value),
            ("m（2n–4n）", self.m_value),
            ("q（教学模数）", self.q_box),
            ("sigma（噪声）", self.sigma_value),
        )))

        action_row = QHBoxLayout()
        action_row.setSpacing(SPACE["sm"])
        self.generate_button = make_button("临时生成密钥对", "primary", self._temp_keypair)
        action_row.addWidget(self.generate_button)
        action_row.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(action_row)
        param_card.add(action_holder)

        self.key_status = QLabel("尚未载入密钥，也没有临时密钥")
        self.key_status.setWordWrap(True)
        self.key_status.setStyleSheet("color: %s;" % C.text_muted)
        param_card.add(self.key_status)
        param_card.add(hint("σ 只在生成密钥时进入噪声 e，所以改完参数要重新生成密钥才会影响结果。"
                            "调大到 50 以上属于极端噪声，解密会开始翻转比特。"))

        left = Card("① 加密（公钥）")
        right = Card("② 解密（私钥）")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.pub_field = PathField("公钥文件（.lwepub）",
                                   file_filter="LWE 公钥 (*.lwepub);;旧格式 (*.lwekey);;"
                                               "所有文件 (*.*)")
        self.pub_field.set_path(lattice.default_public_path())
        left.add(self.pub_field)
        left.add(_button_row(make_button("载入公钥", "ghost", self._load_public)))
        self.pub_status = QLabel("公钥未载入")
        self.pub_status.setWordWrap(True)
        self.pub_status.setStyleSheet("color: %s;" % C.text_muted)
        left.add(self.pub_status)

        left.add(muted("明文（UTF-8，单次最多 %d 字节）" % MAX_TEXT_BYTES))
        self.plain = TextArea(88)
        self.plain.setPlaceholderText("要加密的文字")
        left.add(self.plain)

        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        left.add(_button_row(self.encrypt_button,
                             make_button("重置", "ghost", self._reset_encrypt)))

        self.cipher_out = TextArea(96, read_only=True)
        left.add(_labeled_result("密文（Base64）", self.cipher_out, self._copy_cipher))

        left.add(muted("每比特噪声余量与试解结果"))
        self.stats_view = TextArea(100, read_only=True)
        self.stats_view.setPlaceholderText("加密后显示余量统计；载入私钥时还会试解并给出成功率")
        left.add(self.stats_view)

        self.encrypt_message = QLabel("")
        self.encrypt_message.setWordWrap(True)
        self.encrypt_message.setStyleSheet("color: %s;" % C.text_muted)
        self.encrypt_message.setVisible(False)
        left.add(self.encrypt_message)
        left.add(hint("噪声调大后解密开始出错：判断一个比特只需要 c−a·s 离 0 还是离 q/2 更近，"
                      "噪声足够大时它会被推到另一个中心，比特就翻转了。右边会显示余量统计，"
                      "但逐比特 LWE 没有完整性校验，是否全对还要用原文核对。"))
        left.body.addStretch(1)

        self.sec_field = PathField("私钥文件（.lwepk）",
                                   file_filter="LWE 私钥 (*.lwepk);;所有文件 (*.*)")
        self.sec_field.set_path(lattice.default_secret_path())
        right.add(self.sec_field)
        self.sec_password = QLineEdit()
        self.sec_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.sec_password.setPlaceholderText("私钥带口令时填写")
        right.add(_labeled_row("私钥口令", self.sec_password))
        right.add(_button_row(make_button("载入私钥", "ghost", self._load_private)))
        self.sec_status = QLabel("私钥未载入")
        self.sec_status.setWordWrap(True)
        self.sec_status.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.sec_status)

        right.add(muted("密文（Base64）"))
        self.cipher_in = TextArea(88)
        self.cipher_in.setPlaceholderText("粘贴左边生成的 Base64 密文")
        right.add(self.cipher_in)

        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        right.add(_button_row(self.decrypt_button,
                              make_button("重置", "ghost", self._reset_decrypt)))

        self.plain_out = TextArea(96, read_only=True)
        right.add(_labeled_result("明文", self.plain_out, self._copy_plain))

        self.decrypt_stats = QLabel("")
        self.decrypt_stats.setWordWrap(True)
        self.decrypt_stats.setStyleSheet("color: %s;" % C.text_muted)
        self.decrypt_stats.setVisible(False)
        right.add(self.decrypt_stats)

        self.decrypt_message = QLabel("")
        self.decrypt_message.setWordWrap(True)
        self.decrypt_message.setStyleSheet("color: %s;" % C.text_muted)
        self.decrypt_message.setVisible(False)
        right.add(self.decrypt_message)
        right.add(hint("逐比特 LWE 没有完整性校验：噪声大到翻转比特时，解出来仍可能是"
                       "一段合法但错误的文字。右边会显示平均余量，是否全对还要用原文核对。"))
        right.body.addStretch(1)

        for widget in (self.n_value, self.m_value, self.sigma_value):
            widget.valueChanged.connect(self._params_changed)
        self.q_box.currentTextChanged.connect(self._params_changed)
        self.n_value.valueChanged.connect(self._sync_m)
        self.pub_field.edit.textChanged.connect(self._public_path_changed)
        self.sec_field.edit.textChanged.connect(self._secret_path_changed)
        self.sec_password.textChanged.connect(self._secret_password_changed)

    def _params(self):
        return lattice.LweParams(
            self.n_value.value(), self.m_value.value(),
            int(self.q_box.currentText()), self.sigma_value.value())

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))
        label.setVisible(bool(text))

    def _sync_m(self, *_):
        n = self.n_value.value()
        self.m_value.setRange(2 * n, 4 * n)
        if self.m_value.value() < 2 * n:
            self.m_value.setValue(2 * n)
        elif self.m_value.value() > 4 * n:
            self.m_value.setValue(4 * n)

    def _set_busy(self, busy):
        self._busy = busy
        for button in (self.generate_button, self.encrypt_button, self.decrypt_button):
            button.setEnabled(not busy)

    def _params_changed(self, *_):
        if self._syncing or self.params is None:
            return
        self.params = None
        self.public = None
        self.secret = None
        self.key_status.setText("参数已修改：请重新生成密钥对，或重新载入密钥文件。")
        self.key_status.setStyleSheet("color: %s;" % C.warning)
        self.pub_status.setText("公钥未载入")
        self.sec_status.setText("私钥未载入")

    def _sync_params(self, params):
        self._syncing = True
        self.n_value.setValue(params.n)
        self.m_value.setValue(params.m)
        self.q_box.setCurrentText(str(params.q))
        self.sigma_value.setValue(params.sigma)
        self._syncing = False

    def _apply_public(self, params, keys, source):
        self.params = params
        self.public = keys
        self.secret = None
        self._sync_params(params)
        digest = hashlib.sha256(keys["A"].tobytes()).hexdigest()[:8]
        shape = "旧格式 .lwekey，已剔除 s" if keys.get("legacy") else "新格式 .lwepub，不含 s"
        self.key_status.setText("当前公钥：%s；A 指纹 %s（%s；%s）"
                                % (params.summary(), digest, source, shape))
        self.key_status.setStyleSheet("color: %s;" % C.success)
        self.pub_status.setText("公钥已就绪：A %d×%d，b %d 个；加密只需要它"
                                % (params.m, params.n, params.m))
        self.sec_status.setText("私钥未载入：解密需要 .lwepk")

    def _apply_secret(self, params, keys, source):
        self.params = params
        self.secret = keys["s"]
        self._sync_params(params)
        self.key_status.setText("当前私钥：%s（%s）；s 只用于解密，公钥另外载入"
                                % (params.summary(), source))
        self.key_status.setStyleSheet("color: %s;" % C.success)
        self.sec_status.setText("私钥已就绪：s %d 个（右边用它解密）" % params.n)
        if self.public is None:
            self.pub_status.setText("公钥未载入：加密需要 .lwepub")

    def _apply_keypair(self, params, keys, source):
        self.params = params
        self.public = keys
        self.secret = keys["s"]
        self._sync_params(params)
        digest = hashlib.sha256(keys["A"].tobytes()).hexdigest()[:8]
        self.key_status.setText("当前密钥：%s；A 指纹 %s（%s）"
                                % (params.summary(), digest, source))
        self.key_status.setStyleSheet("color: %s;" % C.success)
        self.pub_status.setText("公钥已就绪：A %d×%d，b %d 个（左边用它加密）"
                                % (params.m, params.n, params.m))
        self.sec_status.setText("私钥已就绪：s %d 个（右边用它解密）" % params.n)

    def _temp_keypair(self):
        if self._busy:
            return
        try:
            params = self._params()
        except ValueError as exc:
            self._say(self.key_status, "参数错误：%s" % exc, C.danger)
            return
        self._set_busy(True)
        self.generate_button.setText("生成中…")
        self._say(self.key_status, "正在临时生成 %s 的密钥对…" % params.summary())

        def work():
            started = time.perf_counter()
            keys = lattice.keygen(params)
            return params, keys, (time.perf_counter() - started) * 1000.0

        run_async(self, work, self._temp_generated)

    def _temp_generated(self, result, error):
        self._set_busy(False)
        self.generate_button.setText("临时生成密钥对")
        if error is not None:
            self._say(self.key_status, "生成失败：%s" % error, C.danger)
            return
        params, keys, elapsed = result
        self._apply_keypair(params, keys, "临时生成，未落盘")
        self._say(self.key_status, "临时密钥对已就绪：%s；生成耗时 %.1f ms。左右两边可以直接用。"
                  % (params.summary(), elapsed), C.success)

    def _public_path_changed(self, *_):
        if not self.pub_field.path():
            self._public_dirty = False
            return
        self._public_dirty = True
        self._load_public()

    def _secret_path_changed(self, *_):
        if not self.sec_field.path():
            self._secret_dirty = False
            return
        self._secret_dirty = True
        self._load_private()

    def _secret_password_changed(self, *_):
        if not self.sec_field.path():
            return
        self._secret_dirty = True
        self._load_private()

    def _load_public(self):
        path = self.pub_field.path()
        error = ""
        if not path:
            error = "请先填写公钥文件的位置"
        elif path.lower().endswith(lattice.SECRET_EXT):
            error = "加密只需要公钥：这是私钥文件（.lwepk），请选择 .lwepub"
        else:
            try:
                params, keys = lattice.load_public(path)
            except (OSError, ValueError) as exc:
                error = "载入失败：%s" % exc
        if error:
            self.public = None
            self.pub_status.setText("公钥未载入")
            self._say(self.encrypt_message, error, C.danger)
            return False
        self._apply_public(params, keys, "来自 " + path)
        self._public_dirty = False
        if keys.get("legacy"):
            self._say(self.encrypt_message,
                      "已载入旧格式 .lwekey：私钥 s 已丢弃，只保留 A、b。"
                      "这是旧格式，建议重新导出为 .lwepub。", C.warning)
        else:
            self._say(self.encrypt_message, "已载入公钥文件：%s（不含私钥 s）" % path,
                      C.success)
        return True

    def _load_private(self):
        path = self.sec_field.path()
        error = ""
        if not path:
            error = "请先填写私钥文件的位置"
        elif path.lower().endswith(lattice.PUBLIC_EXT):
            error = "解密需要私钥：这是公钥文件（.lwepub），请选择 .lwepk"
        else:
            try:
                params, keys = lattice.load_secret(path, password=self.sec_password.text())
            except (OSError, ValueError) as exc:
                error = "载入失败：%s" % exc
        if error:
            self.secret = None
            self.sec_status.setText("私钥未载入")
            self._say(self.decrypt_message, error, C.danger)
            return False
        self._apply_secret(params, keys, "来自 " + path)
        self._secret_dirty = False
        self._say(self.decrypt_message, "已载入私钥文件：%s（只用于解密）" % path, C.success)
        return True

    def _encrypt(self):
        if self._busy:
            return
        if self._public_dirty and self.pub_field.path():
            if not self._load_public():
                return
        if self.params is None or self.public is None:
            if self.secret is not None:
                self._say(self.encrypt_message,
                          "加密只需要公钥：当前只载入了私钥，请载入 .lwepub，"
                          "或点「临时生成密钥对」", C.danger)
            else:
                self._say(self.encrypt_message,
                          "请先载入公钥（.lwepub），或点「临时生成密钥对」", C.danger)
            return
        data = self.plain.toPlainText().encode("utf-8")
        if not data:
            self._say(self.encrypt_message, "请先输入要加密的文字", C.danger)
            return
        if len(data) > MAX_TEXT_BYTES:
            self._say(self.encrypt_message, "文字太长：UTF-8 编码后 %d 字节，最多 %d 字节"
                      % (len(data), MAX_TEXT_BYTES), C.danger)
            return
        params, public, secret = self.params, self.public, self.secret
        self._set_busy(True)
        self._say(self.encrypt_message, "正在加密 %d 个比特…" % (len(data) * 8))

        def work():
            started = time.perf_counter()
            ciphertexts, info = lattice.encrypt_bytes(params, public, data)
            encoded = lattice.ciphertext_to_base64(params, ciphertexts, len(data))
            stats = None
            if secret is not None:
                _plain, stats = lattice.decrypt_bytes(
                    params, secret, ciphertexts, length=len(data), expected=data)
            return (encoded, stats, info, (time.perf_counter() - started) * 1000.0,
                    params.q)

        run_async(self, work, self._encrypted)

    def _encrypted(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.encrypt_message, "加密失败：%s" % error, C.danger)
            return
        encoded, stats, info, elapsed, q = result
        self.cipher_out.setPlainText(encoded)
        if stats is not None:
            self.stats_view.setPlainText(margin_report(stats, q))
            success = stats["success_bits"]
            total = stats["bits"]
            if success == total:
                self._say(self.encrypt_message,
                          "加密完成：%d 字节 → %d 比特，密文 Base64 %d 字符，耗时 %.0f ms；"
                          "用私钥试解 %d/%d 比特全部正确。"
                          % (info["bytes"], info["bits"], len(encoded), elapsed, success, total),
                          C.success)
            else:
                self._say(self.encrypt_message,
                          "加密完成，但试解只对 %d/%d 比特：噪声已经让 %d 个比特翻转，"
                          "调大 sigma 就是在制造这种局面。" % (success, total, total - success),
                          C.danger)
        else:
            self.stats_view.setPlainText("未载入私钥：无法试解，成功率未知。载入私钥后重新加密即可看到。")
            self._say(self.encrypt_message,
                      "加密完成：%d 字节 → %d 比特，密文 Base64 %d 字符，耗时 %.0f ms。"
                      % (info["bytes"], info["bits"], len(encoded), elapsed), C.success)

    def _decrypt(self):
        if self._busy:
            return
        if self._secret_dirty and self.sec_field.path():
            if not self._load_private():
                return
        if self.secret is None:
            if self.public is not None:
                self._say(self.decrypt_message,
                          "解密只需要私钥：当前只载入了公钥，请载入 .lwepk", C.danger)
            else:
                self._say(self.decrypt_message,
                          "请先在右侧载入私钥（.lwepk），或点「临时生成密钥对」", C.danger)
            return
        text = self.cipher_in.toPlainText().strip()
        if not text:
            self._say(self.decrypt_message, "请先粘贴要解密的密文", C.danger)
            return
        try:
            params, ciphertexts, length = lattice.ciphertext_from_base64(text)
        except ValueError as exc:
            self._say(self.decrypt_message, "密文解析失败：%s" % exc, C.danger)
            return
        secret = self.secret
        if len(secret) != params.n:
            self._say(self.decrypt_message,
                      "密文与私钥参数不匹配：密文 n=%d，私钥 n=%d"
                      % (params.n, len(secret)), C.danger)
            return
        self._set_busy(True)
        q = params.q
        self._say(self.decrypt_message, "正在解密 %d 个比特…" % (length * 8))

        def work():
            started = time.perf_counter()
            data, stats = lattice.decrypt_bytes(params, secret, ciphertexts, length=length)
            return data, stats, q, (time.perf_counter() - started) * 1000.0

        run_async(self, work, self._decrypted)

    def _decrypted(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.decrypt_message, "解密失败：%s" % error, C.danger)
            return
        data, stats, q, elapsed = result
        noisy = stats["avg_margin"] > q // 8
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            self.plain_out.setPlainText(data.hex())
            self._say(self.decrypt_message,
                      "解密结果不是有效的 UTF-8：噪声可能已经翻转了比特。下面显示十六进制。",
                      C.danger)
        else:
            self.plain_out.setPlainText(text)
            if noisy:
                self._say(self.decrypt_message,
                          "解密完成：%d 字节，耗时 %.0f ms；但平均余量已经超过 q/8，"
                          "噪声很大，结果很可能有错，请核对原文。"
                          % (len(data), elapsed), C.warning)
            else:
                self._say(self.decrypt_message,
                          "解密完成：%d 字节，耗时 %.0f ms。逐比特加密没有完整性校验，请核对原文。"
                          % (len(data), elapsed), C.success)
        self.decrypt_stats.setText(
            "共 %d 比特，平均余量 %.1f，最小 %d，最大 %d；判定中心是 0 和 q/2，"
            "q/4 = %d 是两者的分界。"
            % (stats["bits"], stats["avg_margin"], stats["min_margin"],
               max(stats["margins"]) if stats["margins"] else 0, q // 4))
        self.decrypt_stats.setStyleSheet(
            "color: %s;" % (C.warning if noisy else C.success))
        self.decrypt_stats.setVisible(True)

    def _copy_cipher(self):
        text = self.cipher_out.toPlainText()
        if not text:
            self._say(self.encrypt_message, "还没有可复制的密文", C.warning)
            return
        copy_with_toast(self.cipher_out, text)
        self._say(self.encrypt_message, "密文已复制（%d 个字符）" % len(text), C.success)

    def _copy_plain(self):
        text = self.plain_out.toPlainText()
        if not text:
            self._say(self.decrypt_message, "还没有可复制的明文", C.warning)
            return
        copy_with_toast(self.plain_out, text)
        self._say(self.decrypt_message, "明文已复制", C.success)

    def _reset_encrypt(self):
        self.plain.clear()
        self.cipher_out.clear()
        self.stats_view.clear()
        self._say(self.encrypt_message, "")

    def _reset_decrypt(self):
        self.cipher_in.clear()
        self.plain_out.clear()
        self.decrypt_stats.setText("")
        self.decrypt_stats.setVisible(False)
        self._say(self.decrypt_message, "")
