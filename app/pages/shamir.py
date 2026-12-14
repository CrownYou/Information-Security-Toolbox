# -*- coding: utf-8 -*-
"""Shamir 秘密分享页：左边把会话密钥拆成 n 片，右边凭 t 片拼回。"""
import os

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QWidget,
)

from app.core import shamir
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    Card, PathField, TextArea, copy_with_toast, hint, make_button, mono_font, muted,
)

SHARE_FILTER = "Shamir 碎片 (*%s);;所有文件 (*.*)" % shamir.SHARE_SUFFIX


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


class ShamirPage(PageBase):
    def __init__(self):
        super().__init__(
            "Shamir 秘密分享",
            "把一把 16 字节的会话密钥拆成 n 片，任意 t 片可以拼回，少于 t 片拼出来的是乱码。"
            "碎片文件是 .shamir，格式和原版一致。")

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        left = Card("① 拆分并分发密钥")
        right = Card("② 拼凑密钥")
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 拆分 ─────────────

        key_row = QHBoxLayout()
        key_row.setSpacing(SPACE["sm"])
        key_label = QLabel("会话密钥（Base64）")
        key_label.setObjectName("SectionLabel")
        key_row.addWidget(key_label)
        self.key = QLineEdit()
        self.key.setReadOnly(True)
        self.key.setFont(mono_font())
        key_row.addWidget(self.key, 1)
        key_row.addWidget(make_button("刷新", "ghost", self._refresh_key))
        key_row.addWidget(make_button("复制", "ghost", self._copy_key))
        key_holder = QWidget()
        key_holder.setLayout(key_row)
        left.add(key_holder)

        params = QHBoxLayout()
        params.setSpacing(SPACE["md"])
        self.count = QSpinBox()
        self.count.setRange(2, 255)
        self.count.setValue(5)
        self.threshold = QSpinBox()
        self.threshold.setRange(2, 255)
        self.threshold.setValue(3)
        params.addWidget(_labeled_row("碎片数量 n", self.count, 76), 1)
        params.addWidget(_labeled_row("拼回门限 t", self.threshold, 76), 1)
        params_holder = QWidget()
        params_holder.setLayout(params)
        left.add(params_holder)

        self.folder = PathField("碎片保存到文件夹", folder=True)
        self.folder.set_path(shamir.default_folder())
        left.add(self.folder)

        self.split_button = make_button("生成密钥碎片", "primary", self._split)
        left.add(_button_row(self.split_button,
                             make_button("重置", "ghost", self._reset_split)))

        self.split_status = QLabel("等待生成碎片")
        self.split_status.setWordWrap(True)
        self.split_status.setStyleSheet("color: %s;" % C.text_muted)
        left.add(self.split_status)
        left.add(hint("文件名是 Shamir_share_<序号>.shamir，和原版互相认。"
                      "密钥本身只是这次会话的临时密钥，16 字节，Base64 后 24 个字符。"))
        left.body.addStretch(1)

        # ───────────── 拼凑 ─────────────

        right.add(muted("密钥碎片路径（每行一个，也可以用逗号分隔）"))
        self.paths_input = TextArea(140)
        self.paths_input.setPlaceholderText("点下面的按钮选择 .shamir 文件，或粘贴完整路径")
        right.add(self.paths_input)

        self.browse_button = make_button("选择碎片文件…", "ghost", self._browse)
        self.combine_button = make_button("拼凑密钥", "primary", self._combine)
        right.add(_button_row(self.browse_button, self.combine_button,
                              make_button("重置", "ghost", self._reset_combine)))

        right.add(muted("拼出来的会话密钥（Base64）"))
        key_out_row = QHBoxLayout()
        key_out_row.setSpacing(SPACE["sm"])
        self.combined = QLineEdit()
        self.combined.setReadOnly(True)
        self.combined.setFont(mono_font())
        self.combined.setPlaceholderText("拼凑成功后显示")
        key_out_row.addWidget(self.combined, 1)
        key_out_row.addWidget(make_button("复制", "ghost", self._copy_combined))
        key_out_holder = QWidget()
        key_out_holder.setLayout(key_out_row)
        right.add(key_out_holder)

        self.combine_status = QLabel("等待选择碎片")
        self.combine_status.setWordWrap(True)
        self.combine_status.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.combine_status)
        right.add(hint("至少选 t 片才能拼回原密钥；选少了不会报错，但结果是错的。"
                       "碎片来自不同批次时拼出来也不对。"))
        right.body.addStretch(1)

        self._refresh_key()

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _refresh_key(self):
        self.key.setText(shamir.new_key_text())

    def _split(self):
        threshold = self.threshold.value()
        count = self.count.value()
        if threshold > count:
            self._say(self.split_status,
                      "参数错误：门限 t 不能大于碎片数量 n（t=%d，n=%d）" % (threshold, count),
                      C.danger)
            return
        try:
            raw = shamir.key_bytes(self.key.text())
            shares = shamir.split(raw, threshold, count)
            paths = shamir.save_shares(shares, self.folder.path())
        except (OSError, ValueError) as exc:
            self._say(self.split_status, "生成失败：%s" % exc, C.danger)
            return
        self._say(self.split_status,
                  "已拆成 %d 片（%d 片可拼回），保存在：%s\n例如 %s"
                  % (count, threshold, os.path.dirname(paths[0]), paths[0]), C.success)

    def _reset_split(self):
        self._refresh_key()
        self.count.setValue(5)
        self.threshold.setValue(3)
        self.folder.set_path(shamir.default_folder())
        self._say(self.split_status, "等待生成碎片")

    def _browse(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 Shamir 碎片", "", SHARE_FILTER)
        if not paths:
            return
        existing = self.paths_input.toPlainText().strip()
        joined = "\n".join(paths)
        self.paths_input.setPlainText(existing + "\n" + joined if existing else joined)

    def _combine(self):
        try:
            paths = shamir.parse_share_paths(self.paths_input.toPlainText())
            shares = shamir.load_shares(paths)
            raw = shamir.combine(shares)
        except ValueError as exc:
            self._say(self.combine_status, "拼凑失败：%s" % exc, C.danger)
            return
        self.combined.setText(shamir.key_text(raw))
        self._say(self.combine_status, "已用 %d 片拼回 16 字节密钥。" % len(shares), C.success)

    def _reset_combine(self):
        self.paths_input.clear()
        self.combined.clear()
        self._say(self.combine_status, "等待选择碎片")

    def _copy_key(self):
        copy_with_toast(self.key, self.key.text())
        self._say(self.split_status, "会话密钥已复制到剪贴板", C.success)

    def _copy_combined(self):
        text = self.combined.text().strip()
        if not text:
            self._say(self.combine_status, "还没有可复制的密钥", C.warning)
            return
        copy_with_toast(self.combined, text)
        self._say(self.combine_status, "会话密钥已复制到剪贴板", C.success)
