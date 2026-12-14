# -*- coding: utf-8 -*-
"""抗关键字审核工具 · 文字纵向排列页：打散关键词，也可以还原。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QWidget

from app.core import anticensor
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, form_row, hint, make_button, muted

_SEPARATOR_ITEMS = ("|（竖线）", "I（大写字母 i）", "空格", "无", "自定义…")
_SEPARATOR_VALUES = ("|", "I", " ", "", None)


class VerticalTextPage(PageBase):
    def __init__(self):
        super().__init__(
            "抗关键字审核 · 文字纵向排列",
            "把一句话拆成竖着的方块，关键词会被打散。排列和还原使用同一组参数，"
            "换行会先换成 4 个空格，所以还原时不会恢复成换行。")

        arrange_card = self.add_card("纵向排列")
        arrange_card.add(muted("需要变为纵向排列的文字"))
        self.input = TextArea(150)
        arrange_card.add(self.input)
        self.input_length = QLabel("原文字数：0")
        self.input_length.setObjectName("Muted")
        arrange_card.add(self.input_length)

        self.per_line = QSpinBox()
        self.per_line.setRange(1, 1000)
        self.per_line.setValue(20)
        arrange_card.add(form_row("每一行字数", self.per_line))

        self.direction = QComboBox()
        self.direction.addItems(("从左往右", "从右往左"))
        arrange_card.add(form_row("阅读方向", self.direction))

        self.separator = QComboBox()
        self.separator.addItems(_SEPARATOR_ITEMS)
        arrange_card.add(form_row("分隔符", self.separator))
        self.custom_separator = QLineEdit()
        self.custom_separator.setPlaceholderText("例如 · 或 ／")
        self.custom_row = form_row("自定义分隔符", self.custom_separator)
        arrange_card.add(self.custom_row)
        self.custom_row.setVisible(False)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("排列", "primary", self._arrange))
        actions.addWidget(make_button("重置", "ghost", self._reset_arrange))
        actions.addWidget(make_button("复制结果", "ghost", self._copy_output))
        actions.addStretch(1)
        arrange_card.add(_holder(actions))

        arrange_card.add(muted("纵向排列的结果"))
        self.output = TextArea(230, read_only=True)
        arrange_card.add(self.output)
        self.arrange_message = _message_label()
        arrange_card.add(self.arrange_message)
        arrange_card.add(hint("“从右往左”会把每一行反过来；英文、数字和空格后面会自动补一个空格对齐。"))

        restore_card = self.add_card("还原纵向排列")
        restore_card.add(muted("把纵向排列的结果粘贴到这里"))
        self.restore_input = TextArea(150)
        restore_card.add(self.restore_input)
        self.restore_length_label = QLabel("待还原文字的行数：0")
        self.restore_length_label.setObjectName("Muted")
        restore_card.add(self.restore_length_label)
        use_row = QHBoxLayout()
        use_row.setSpacing(SPACE["sm"])
        use_row.addWidget(make_button("取用上面的结果", "ghost", self._use_output))
        use_row.addWidget(make_button("清空", "ghost", self._reset_restore))
        use_row.addStretch(1)
        restore_card.add(_holder(use_row))

        self.restore_per_line = QSpinBox()
        self.restore_per_line.setRange(1, 1000)
        self.restore_per_line.setValue(20)
        restore_card.add(form_row("每一行字数", self.restore_per_line))

        self.restore_direction = QComboBox()
        self.restore_direction.addItems(("从左往右", "从右往左"))
        restore_card.add(form_row("阅读方向", self.restore_direction))

        self.restore_separator = QComboBox()
        self.restore_separator.addItems(_SEPARATOR_ITEMS)
        self.restore_separator.setCurrentIndex(0)
        restore_card.add(form_row("分隔符", self.restore_separator))
        self.restore_custom_separator = QLineEdit()
        self.restore_custom_separator.setPlaceholderText("例如 · 或 ／")
        self.restore_custom_row = form_row("自定义分隔符", self.restore_custom_separator)
        restore_card.add(self.restore_custom_row)
        self.restore_custom_row.setVisible(False)

        self.original_length = QSpinBox()
        self.original_length.setRange(0, 10000000)
        self.original_length.setValue(0)
        self.original_length.setSpecialValueText("自动去掉补位空格")
        restore_card.add(form_row("原文字数", self.original_length))

        restore_actions = QHBoxLayout()
        restore_actions.setSpacing(SPACE["sm"])
        restore_actions.addWidget(make_button("还原", "primary", self._restore))
        restore_actions.addWidget(make_button("复制结果", "ghost", self._copy_restored))
        restore_actions.addStretch(1)
        restore_card.add(_holder(restore_actions))

        restore_card.add(muted("还原后的文字"))
        self.restored = TextArea(150, read_only=True)
        restore_card.add(self.restored)
        self.restore_message = _message_label()
        restore_card.add(self.restore_message)
        restore_card.add(hint("“空格”和“无”作分隔符时无法可靠还原，请换 | 或 I 等可见符号。"))

        self.input.textChanged.connect(self._update_lengths)
        self.restore_input.textChanged.connect(self._update_lengths)
        self.separator.currentIndexChanged.connect(self._sync_custom)
        self.restore_separator.currentIndexChanged.connect(self._sync_custom)
        self._last_options = None

    # ───────────── 状态 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _update_lengths(self, *_):
        self.input_length.setText("原文字数：%d" % len(self.input.toPlainText()))
        lines = len(self.restore_input.toPlainText().split("\n")) if self.restore_input.toPlainText() else 0
        self.restore_length_label.setText("待还原文字的行数：%d" % lines)

    def _sync_custom(self, *_):
        self.custom_row.setVisible(self.separator.currentIndex() == 4)
        self.restore_custom_row.setVisible(self.restore_separator.currentIndex() == 4)

    def _separator(self, combo, custom):
        value = _SEPARATOR_VALUES[combo.currentIndex()]
        return custom.text() if value is None else value

    def _set_separator(self, combo, custom, value):
        if value in _SEPARATOR_VALUES[:4]:
            combo.setCurrentIndex(_SEPARATOR_VALUES.index(value))
        else:
            combo.setCurrentIndex(4)
            custom.setText(value)

    def _arrange(self):
        text = self.input.toPlainText()
        if not text:
            self._say(self.arrange_message, "请先输入需要纵向排列的文字", C.danger)
            return
        per_line = self.per_line.value()
        right_to_left = self.direction.currentIndex() == 1
        separator = self._separator(self.separator, self.custom_separator)
        try:
            result = anticensor.arrange_vertical(text, per_line, right_to_left, separator)
        except Exception as exc:          # noqa: BLE001
            self._say(self.arrange_message, "排列失败：%s" % exc, C.danger)
            return
        self.output.setPlainText(result)
        normalized = text.rstrip("\n").replace("\n", "    ")
        self._last_options = (per_line, right_to_left, separator, len(normalized))
        self._say(self.arrange_message,
                  "排列完成：原文 %d 字，输出 %d 行。"
                  % (len(text), result.count("\n") + 1 if result else 0), C.success)

    def _use_output(self):
        if not self.output.toPlainText():
            self._say(self.restore_message, "上面还没有排列结果", C.danger)
            return
        self.restore_input.setPlainText(self.output.toPlainText())
        if self._last_options:
            per_line, right_to_left, separator, length = self._last_options
            self.restore_per_line.setValue(per_line)
            self.restore_direction.setCurrentIndex(1 if right_to_left else 0)
            self._set_separator(self.restore_separator, self.restore_custom_separator, separator)
            self.original_length.setValue(length)
        self._say(self.restore_message, "已取用上面的结果和排列参数。")

    def _restore(self):
        text = self.restore_input.toPlainText()
        if not text:
            self._say(self.restore_message, "请先输入需要还原的纵向文字", C.danger)
            return
        per_line = self.restore_per_line.value()
        right_to_left = self.restore_direction.currentIndex() == 1
        separator = self._separator(self.restore_separator, self.restore_custom_separator)
        length = self.original_length.value() or None
        try:
            result = anticensor.restore_vertical(
                text, per_line, right_to_left, separator, length)
        except Exception as exc:          # noqa: BLE001
            self._say(self.restore_message, "还原失败：%s" % exc, C.danger)
            return
        self.restored.setPlainText(result)
        self._say(self.restore_message, "还原完成：%d 字。" % len(result), C.success)

    def _copy_output(self):
        text = self.output.toPlainText()
        if not text:
            self._say(self.arrange_message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.output, text)
        self._say(self.arrange_message, "结果已复制到剪贴板", C.success)

    def _copy_restored(self):
        text = self.restored.toPlainText()
        if not text:
            self._say(self.restore_message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.restored, text)
        self._say(self.restore_message, "结果已复制到剪贴板", C.success)

    def _reset_arrange(self):
        self.input.clear()
        self.output.clear()
        self._say(self.arrange_message, "")

    def _reset_restore(self):
        self.restore_input.clear()
        self.restored.clear()
        self._say(self.restore_message, "")


def _holder(layout):
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _message_label():
    label = QLabel("")
    label.setWordWrap(True)
    return label
