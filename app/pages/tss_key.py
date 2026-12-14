# -*- coding: utf-8 -*-
"""创建门限密钥对页：填 t、n 生成组公钥与 n 份份额，逐份自校验并导出 .tshare。"""
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSpinBox, QWidget

from app.core import threshold as tss
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, mono_font, muted,
)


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


class TssKeyPage(PageBase):
    def __init__(self):
        super().__init__(
            "创建密钥对",
            "t-of-n 门限签名：填好门限值 t 和参与方数量 n，生成组公钥与 n 份份额；"
            "任意 t 份可以签名和解密，少于 t 份什么也做不了。")

        self.group = None
        self._busy = False

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        left = Card("① 生成密钥对")
        right = Card("② 导出全部份额")
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 生成 ─────────────

        params = QHBoxLayout()
        params.setSpacing(SPACE["md"])
        self.t_value = QSpinBox()
        self.t_value.setRange(tss.MIN_PARTIES, tss.MAX_PARTIES)
        self.t_value.setValue(tss.DEFAULT_T)
        self.n_value = QSpinBox()
        self.n_value.setRange(tss.MIN_PARTIES, tss.MAX_PARTIES)
        self.n_value.setValue(tss.DEFAULT_N)
        params.addWidget(_labeled_row("门限值 t", self.t_value, 64), 1)
        params.addWidget(_labeled_row("参与方 n", self.n_value, 64), 1)
        params_holder = QWidget()
        params_holder.setLayout(params)
        left.add(params_holder)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成份额", "primary", self._generate)
        actions.addWidget(self.generate_button)
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        left.add(action_holder)

        left.add(muted("组公钥（第一个承诺）"))
        pub_row = QHBoxLayout()
        pub_row.setSpacing(SPACE["sm"])
        self.pub_edit = QLineEdit()
        self.pub_edit.setReadOnly(True)
        self.pub_edit.setFont(mono_font())
        self.pub_edit.setPlaceholderText("生成后显示组公钥")
        pub_row.addWidget(self.pub_edit, 1)
        pub_row.addWidget(make_button("复制", "ghost", self._copy_public))
        pub_holder = QWidget()
        pub_holder.setLayout(pub_row)
        left.add(pub_holder)

        left.add(muted("参与方份额（编号 / 份额 / 自校验）"))
        self.shares_view = TextArea(250, read_only=True)
        self.shares_view.setPlaceholderText("生成后显示每份份额与自校验结果")
        left.add(self.shares_view)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        left.add(self.status)
        left.add(hint("t 和 n 都在 2 到 9 之间，且 t 不能大于 n。生成用可信发起方的 Feldman VSS 一次性分发，"
                      "不是无中心的 DKG；整个过程在后台线程，界面不会卡住。"))

        # ───────────── 导出 ─────────────

        self.session_label = muted("")
        right.add(self.session_label)

        self.folder = PathField("导出到文件夹", folder=True)
        self.folder.set_path(tss.default_export_folder())
        right.add(self.folder)

        export_row = QHBoxLayout()
        export_row.setSpacing(SPACE["sm"])
        self.export_button = make_button("导出全部份额到文件夹", "primary", self._export)
        export_row.addWidget(self.export_button)
        export_row.addStretch(1)
        export_holder = QWidget()
        export_holder.setLayout(export_row)
        right.add(export_holder)

        self.message = QLabel("尚未生成份额")
        self.message.setWordWrap(True)
        right.add(self.message)
        right.add(hint("导出文件名：share_<编号>_of_<n>.tshare。导出后可在其它电脑上重新导入，"
                       "用于文字、文件、签名页。"))
        right.add(hint("注意：份额里的私密标量是明文十六进制，仅用于教学演示，"
                       "请勿把真实环境的份额文件交给他人。"))

        left.body.addStretch(1)
        right.body.addStretch(1)
        self._refresh_session()
        if tss.session_group() is not None:
            self._show(tss.session_group(), fresh=False)

    # ───────────── 生成 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _generate(self):
        if self._busy:
            return
        t = self.t_value.value()
        n = self.n_value.value()
        if t > n:
            self._say(self.status, "参数错误：门限值 t 不能大于参与方数量 n（t=%d，n=%d）"
                      % (t, n), C.danger)
            return
        self._busy = True
        self.generate_button.setEnabled(False)
        self.generate_button.setText("生成中…")
        self.shares_view.clear()
        self._say(self.status, "正在生成 %d-of-%d 份额…" % (t, n))
        run_async(self, lambda: tss.generate_dealer_key(t, n), self._generated)

    def _generated(self, group, error):
        self._busy = False
        self.generate_button.setEnabled(True)
        self.generate_button.setText("生成份额")
        if error is not None:
            self._say(self.status, "生成失败：%s" % error, C.danger)
            return
        self._show(group, fresh=True)

    def _show(self, group, fresh=True):
        self.group = tss.remember_group(group)
        self.pub_edit.setText(group["group_public_key"])
        lines = ["%d-of-%d，共 %d 个份额（份额显示前 12 位…后 8 位）"
                 % (group["t"], group["n"], len(group["shares"]))]
        passed = 0
        for share in group["shares"]:
            ok = tss.verify_share(share)
            passed += int(ok)
            lines.append("参与方 %-2d  %s  %s"
                         % (share["index"], tss.short(share["share"]), "通过" if ok else "失败"))
        lines.append("自校验通过 %d / %d" % (passed, len(group["shares"])))
        self.shares_view.setPlainText("\n".join(lines))
        self._say(self.message, "自校验通过 %d / %d" % (passed, len(group["shares"])),
                  C.success if passed == len(group["shares"]) else C.danger)
        self._refresh_session()
        if fresh:
            self._say(self.status, "生成完成，已缓存到本次会话；可直接去文字、文件、签名页使用", C.success)
        else:
            self._say(self.status, "已载入本次会话缓存的密钥对，可直接导出或继续使用", C.success)

    # ───────────── 导出与复制 ─────────────

    def _refresh_session(self):
        self.session_label.setText("会话缓存：" + tss.session_summary())

    def _export(self):
        group = self.group or tss.session_group()
        if not group:
            self._say(self.message, "导出失败：请先生成份额", C.danger)
            return
        folder = self.folder.path()
        if not folder:
            self._say(self.message, "导出失败：请先选择导出份额的文件夹", C.danger)
            return
        try:
            paths = tss.export_group(folder, group)
        except Exception as exc:      # noqa: BLE001 - 写盘失败原因直接给用户看
            self._say(self.message, "导出失败：%s" % exc, C.danger)
            return
        self._say(self.message, "已导出 %d 个份额文件到：%s\n%s"
                  % (len(paths), folder, paths[0]), C.success)
        self._refresh_session()

    def _copy_public(self):
        text = self.pub_edit.text()
        if not text:
            self._say(self.status, "还没有可复制的组公钥", C.warning)
            return
        copy_with_toast(self.pub_edit, text)
        self._say(self.status, "组公钥已复制到剪贴板", C.success)
