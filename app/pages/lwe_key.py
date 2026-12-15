# -*- coding: utf-8 -*-
"""创建 LWE 密钥页：调 n、m、q、sigma，生成 A、b、s，公钥存 .lwepub、私钥存 .lwepk。"""
import time

from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox,
    QWidget,
)

from app.core import lattice
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, form_grid, form_row, hint, make_button,
    muted, show_toast,
)


def _password_edit(placeholder):
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText(placeholder)
    return edit


def _format_vector(values, count):
    items = [str(int(value)) for value in values[:count]]
    suffix = " …" if len(values) > count else ""
    return " ".join(items) + suffix


def public_preview(params, keys):
    matrix, vector = keys["A"], keys["b"]
    rows = min(4, params.m)
    columns = min(8, params.n)
    lines = ["参数：" + params.summary(), "",
             "A（%d 行 × %d 列，只显示前 %d 行、前 %d 列）："
             % (params.m, params.n, rows, columns)]
    for index in range(rows):
        lines.append("  " + _format_vector(matrix[index], columns))
    if params.m > rows:
        lines.append("  …")
    lines.append("")
    lines.append("b（%d 个，只显示前 16 个）：" % params.m)
    lines.append("  " + _format_vector(vector, 16))
    return "\n".join(lines)


def secret_preview(params, keys):
    lines = ["参数：" + params.summary(), "",
             "s（%d 个，只显示前 16 个）：" % params.n,
             "  " + _format_vector(keys["s"], 16)]
    return "\n".join(lines)


def public_text(params, keys):
    rows = min(4, params.m)
    columns = min(8, params.n)
    lines = ["LWE 公钥摘要", "参数：" + params.summary(), "",
             "A（%d 行 × %d 列，只给前 %d 行、前 %d 列）："
             % (params.m, params.n, rows, columns)]
    for index in range(rows):
        lines.append("  " + _format_vector(keys["A"][index], columns))
    lines.append("")
    lines.append("b（%d 个，只给前 16 个）：" % params.m)
    lines.append("  " + _format_vector(keys["b"], 16))
    lines.append("")
    lines.append("完整公钥请分享 .lwepub 文件；摘要和文件里都没有私钥 s。")
    return "\n".join(lines)


def secret_text(params, keys):
    return ("LWE 私钥（敏感内容）\n参数：%s\ns（空格分隔）：\n%s\n"
            "注意：私钥是明文保存的，只用于教学演示。拿到它的人都能解密，别和公钥一起发出去。"
            % (params.summary(), " ".join(str(int(value)) for value in keys["s"])))


class LweKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "创建 LWE 密钥",
            "这是公钥加密，属于非对称密码，密钥分公私两半。"
            "A 均匀随机，s 均匀随机，e 服从离散高斯，b = A·s + e (mod q)。"
            "公钥是 (A, b)，存 .lwepub；私钥是 s，存 .lwepk。两个文件分开保存，"
            "公钥可以发给别人，私钥不要发。")

        self.params = None
        self.keys = None
        self._busy = False

        param_card = Card("① 参数")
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

        self.sigma_note = hint("")
        param_card.add(self.sigma_note)
        param_card.add(hint("sigma 常用范围 0.5–50；调到 50 以上只是演示，噪声越大，"
                            "解密时 c−a·s 的余量越接近 q/4，越容易翻转比特。"))

        key_card = Card("② 生成公钥与私钥")
        self.add_widget(key_card)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成密钥", "primary", self._generate)
        self.copy_public_button = make_button("复制公钥", "ghost", self._copy_public)
        self.copy_secret_button = make_button("复制私钥", "ghost", self._copy_secret)
        actions.addWidget(self.generate_button)
        actions.addWidget(self.copy_public_button)
        actions.addWidget(self.copy_secret_button)
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        key_card.add(action_holder)

        self.status = QLabel("尚未生成密钥")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
        key_card.add(self.status)

        key_card.add(muted("公钥（A 与 b，截断显示）"))
        self.pub_view = TextArea(230, read_only=True)
        self.pub_view.setPlaceholderText("生成后显示公钥")
        key_card.add(self.pub_view)

        key_card.add(muted("私钥（s，截断显示）"))
        self.sec_view = TextArea(96, read_only=True)
        self.sec_view.setPlaceholderText("生成后显示私钥")
        key_card.add(self.sec_view)
        key_card.add(hint("页面只显示前几行；复制公钥给的是 A、b 的摘要，复制私钥给的是完整 s。"
                          "私钥明文保存在内存和文件里，只适合教学，别用来保护真实文件。"))

        save_card = Card("③ 保存到文件")
        self.add_widget(save_card)
        self.public_field = PathField("公钥保存位置（.lwepub）",
                                      file_filter="LWE 公钥 (*.lwepub);;所有文件 (*.*)")
        self.public_field.set_path(lattice.default_public_path())
        save_card.add(self.public_field)
        self.secret_field = PathField("私钥保存位置（.lwepk）",
                                      file_filter="LWE 私钥 (*.lwepk);;所有文件 (*.*)")
        self.secret_field.set_path(lattice.default_secret_path())
        save_card.add(self.secret_field)

        self.secret_password = _password_edit("可留空表示不加密")
        self.secret_password_confirm = _password_edit("再次输入私钥口令")
        save_card.add(form_row("私钥口令", self.secret_password))
        save_card.add(form_row("确认私钥口令", self.secret_password_confirm))

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACE["sm"])
        save_row.addWidget(make_button("保存公钥", "primary", self._save_public))
        save_row.addWidget(make_button("保存私钥", "primary", self._save_secret))
        save_row.addStretch(1)
        save_holder = QWidget()
        save_holder.setLayout(save_row)
        save_card.add(save_holder)

        self.pub_message = QLabel("")
        self.pub_message.setWordWrap(True)
        save_card.add(self.pub_message)
        self.sec_message = QLabel("")
        self.sec_message.setWordWrap(True)
        save_card.add(self.sec_message)
        save_card.add(hint("两个文件内容严格分开：.lwepub 只有 params、sigma、A、b，"
                           ".lwepk 只有 params、sigma、s。公钥文件里绝对没有 s，可以放心发给别人；"
                           "私钥文件是敏感内容。给私钥设置口令时，.lwepk 改用 Encrypted: "
                           "文本容器保存，载入时需要输入同一口令。同名文件会被覆盖。"))

        self.n_value.valueChanged.connect(self._sync_m)
        self.sigma_value.valueChanged.connect(self._sync_sigma)
        self._sync_m()
        self._sync_sigma()

    def _params(self):
        return lattice.LweParams(
            self.n_value.value(), self.m_value.value(),
            int(self.q_box.currentText()), self.sigma_value.value())

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_m(self, *_):
        n = self.n_value.value()
        self.m_value.setRange(2 * n, 4 * n)
        if self.m_value.value() < 2 * n:
            self.m_value.setValue(2 * n)
        elif self.m_value.value() > 4 * n:
            self.m_value.setValue(4 * n)

    def _sync_sigma(self, *_):
        if self.sigma_value.value() > lattice.RECOMMENDED_SIGMA_MAX:
            self.sigma_note.setText("sigma 已超过常用上限 50：这是极端噪声演示，"
                                    "解密大概率出错。")
            self.sigma_note.setStyleSheet("color: %s;" % C.warning)
        else:
            self.sigma_note.setText("")
            self.sigma_note.setStyleSheet("color: %s;" % C.text_muted)

    def _generate(self):
        if self._busy:
            return
        try:
            params = self._params()
        except ValueError as exc:
            self._say(self.status, "参数错误：%s" % exc, C.danger)
            return
        self._busy = True
        self.generate_button.setEnabled(False)
        self.generate_button.setText("生成中…")
        self.pub_view.clear()
        self.sec_view.clear()
        self._say(self.status, "正在生成 %s …" % params.summary())

        def work():
            started = time.perf_counter()
            keys = lattice.keygen(params)
            return params, keys, (time.perf_counter() - started) * 1000.0

        run_async(self, work, self._generated)

    def _generated(self, result, error):
        self._busy = False
        self.generate_button.setEnabled(True)
        self.generate_button.setText("生成密钥")
        if error is not None:
            self._say(self.status, "生成失败：%s" % error, C.danger)
            return
        params, keys, elapsed = result
        self.params = params
        self.keys = keys
        if not self.public_field.path():
            self.public_field.set_path(lattice.default_public_path())
        if not self.secret_field.path():
            self.secret_field.set_path(lattice.default_secret_path())
        self.pub_view.setPlainText(public_preview(params, keys))
        self.sec_view.setPlainText(secret_preview(params, keys))
        self._say(self.status, "生成完成：%s，耗时 %.1f ms。A 是 %d×%d 的 int64 矩阵；"
                  "保存时公钥写 .lwepub，私钥写 .lwepk。"
                  % (params.summary(), elapsed, params.m, params.n), C.success)

    def _copy_public(self):
        if self.keys is None:
            self._say(self.status, "还没有可复制的公钥，请先生成", C.warning)
            return
        text = public_text(self.params, self.keys)
        copy_with_toast(self.pub_view, text)
        self._say(self.status, "公钥摘要已复制（%d 个字符，只有 A、b，不含私钥 s）"
                  % len(text), C.success)

    def _copy_secret(self):
        if self.keys is None:
            self._say(self.status, "还没有可复制的私钥，请先生成", C.warning)
            return
        text = secret_text(self.params, self.keys)
        copy_with_toast(self.sec_view, text)
        self._say(self.status, "私钥已复制（%d 个字符）；这是敏感内容，别发给别人"
                  % len(text), C.warning)

    def _save_public(self):
        if self.params is None or self.keys is None:
            self._say(self.pub_message, "保存失败：请先生成密钥", C.danger)
            return
        path = self.public_field.path()
        if not path:
            self._say(self.pub_message, "保存失败：请先填写公钥保存位置", C.danger)
            return
        try:
            target = lattice.save_public(path, self.params, self.keys)
        except (OSError, ValueError) as exc:
            self._say(self.pub_message, "保存失败：%s" % exc, C.danger)
            return
        self.public_field.set_path(target)
        self._say(self.pub_message, "公钥已保存到 %s（只含 A、b，不含 s，可以发给别人）"
                  % target, C.success)
        show_toast(self, "公钥已保存")

    def _save_secret(self):
        if self.params is None or self.keys is None:
            self._say(self.sec_message, "保存失败：请先生成密钥", C.danger)
            return
        path = self.secret_field.path()
        if not path:
            self._say(self.sec_message, "保存失败：请先填写私钥保存位置", C.danger)
            return
        password = self.secret_password.text()
        try:
            lattice.check_password_pair(password, self.secret_password_confirm.text())
            target = lattice.save_secret(path, self.params, self.keys, password=password)
        except (OSError, ValueError) as exc:
            self._say(self.sec_message, "保存失败：%s" % exc, C.danger)
            return
        self.secret_field.set_path(target)
        state = "已用口令加密" if password else "未设置口令"
        self._say(self.sec_message, "私钥已保存到 %s（%s）；这是敏感内容，别发给别人"
                  % (target, state), C.warning)
        show_toast(self, "私钥已保存")
