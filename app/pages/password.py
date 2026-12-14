# -*- coding: utf-8 -*-
"""强密码生成器页。"""
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QVBoxLayout, QWidget,
)

from app.core import password
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, copy_with_toast, make_button, muted


class PasswordPage(PageBase):
    def __init__(self):
        super().__init__("强密码生成器",
                         "选择字符集与长度，一次生成 5 条。用系统随机源，生成结果只在本机存在。")

        settings = self.add_card("生成选项")
        self.checks = {}
        grid_holder = QWidget()
        grid = QHBoxLayout(grid_holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(SPACE["md"])
        for key, label, _table in password.GROUPS:
            box = QCheckBox(label)
            box.setChecked(key in ("digits", "upper_en", "lower_en", "specials"))
            self.checks[key] = box
            grid.addWidget(box)
        grid.addStretch(1)
        settings.add(grid_holder)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(SPACE["sm"])
        self.custom_check = QCheckBox("自定义字符集")
        custom_row.addWidget(self.custom_check)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("例如：中文、越南语字母")
        custom_row.addWidget(self.custom, 1)
        custom_holder = QWidget()
        custom_holder.setLayout(custom_row)
        settings.add(custom_holder)

        exclude_row = QHBoxLayout()
        exclude_row.setSpacing(SPACE["sm"])
        exclude_label = QLabel("不包含这些字符")
        exclude_label.setObjectName("SectionLabel")
        exclude_row.addWidget(exclude_label)
        self.exclude = QLineEdit()
        self.exclude.setPlaceholderText("例如：0O1lI，避免看起来相近的字符")
        exclude_row.addWidget(self.exclude, 1)
        exclude_holder = QWidget()
        exclude_holder.setLayout(exclude_row)
        settings.add(exclude_holder)

        length_row = QHBoxLayout()
        length_row.setSpacing(SPACE["sm"])
        length_label = QLabel("长度")
        length_label.setObjectName("SectionLabel")
        length_row.addWidget(length_label)
        self.length = QSpinBox()
        self.length.setRange(1, 4096)
        self.length.setValue(20)
        length_row.addWidget(self.length)
        length_row.addStretch(1)
        length_holder = QWidget()
        length_holder.setLayout(length_row)
        settings.add(length_holder)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("生成", "primary", self._generate))
        actions.addWidget(make_button("全选", "ghost", lambda: self._toggle(True)))
        actions.addWidget(make_button("取消全选", "ghost", lambda: self._toggle(False)))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        settings.add(action_holder)

        results = self.add_card("生成结果")
        self.output = QVBoxLayout()
        self.output.setSpacing(SPACE["xs"])
        self.rows = []
        for index in range(5):
            row = QHBoxLayout()
            row.setSpacing(SPACE["sm"])
            field = QLineEdit()
            field.setReadOnly(True)
            field.setFont(self._mono())
            field.setPlaceholderText("第 %d 条" % (index + 1))
            row.addWidget(field, 1)
            copy_button = make_button("复制", "ghost", lambda _=False, f=field: copy_with_toast(self, f.text()))
            row.addWidget(copy_button)
            holder = QWidget()
            holder.setLayout(row)
            self.output.addWidget(holder)
            self.rows.append(field)
        holder = QWidget()
        holder.setLayout(self.output)
        results.add(holder)

        self.message = QLabel("")
        self.message.setStyleSheet("color: %s;" % C.danger)
        results.add(self.message)
        results.add(muted("特殊符号里包含空格、引号和反斜杠，粘到不支持的地方可能被截断。"))

    @staticmethod
    def _mono():
        from app.widgets import mono_font
        return mono_font()

    def _toggle(self, value):
        for box in self.checks.values():
            box.setChecked(value)

    def _generate(self):
        self.message.setText("")
        selected = {key: box.isChecked() for key, box in self.checks.items()}
        selected["custom"] = self.custom_check.isChecked()
        try:
            charset = password.build_charset(selected, self.custom.text(), self.exclude.text())
            values = password.generate(charset, self.length.value())
        except Exception as exc:      # noqa: BLE001
            self.message.setText("生成失败：%s" % exc)
            return
        if not charset:
            self.message.setText("候选字符集是空的，请至少勾选一组字符")
        for field, value in zip(self.rows, values):
            field.setText(value)
