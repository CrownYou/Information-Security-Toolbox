# -*- coding: utf-8 -*-
"""抗关键字审核工具 · 零宽字符与近形字页。

左边在词与词之间插入零宽度字符/窄宽空格，右边把汉字换成字形相近的字符；
两边都可以把结果还原。逻辑在 app/core/anticensor.py。
"""
import os

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QWidget,
)

from app.core import anticensor
from app.pages.base import PageBase
from app.pages.vertical_text import VerticalTextPage
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, form_row, hint, make_button, muted


class AntiCensorPage(PageBase):
    def __init__(self):
        super().__init__(
            "抗关键字审核 · 零宽字符与近形字",
            "左边把零宽度字符或窄宽空格插进词与词之间，右边把字换成字形相近的其它 Unicode 字符，"
            "降低查重和关键字匹配。两种结果都可以还原。")

        left = Card("操作特殊字符")
        right = Card("近形字替换")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.zero_length = QLabel("请输入需要插入/去除特殊字符的文字：（长度：0）")
        self.zero_length.setWordWrap(True)
        left.add(self.zero_length)
        self.zero_input = TextArea(130)
        left.add(self.zero_input)

        self.kind = QComboBox()
        self.kind.addItem("混合使用", "mix")
        self.kind.addItem("零宽度字符", "zero")
        self.kind.addItem("窄宽空格", "half")
        left.add(form_row("特殊字符种类", self.kind))

        rule = QHBoxLayout()
        rule.setSpacing(SPACE["sm"])
        rule.addWidget(QLabel("每隔"))
        self.interval = QSpinBox()
        self.interval.setRange(1, 100)
        self.interval.setValue(5)
        rule.addWidget(self.interval)
        rule.addWidget(QLabel("个词组插入"))
        self.count = QSpinBox()
        self.count.setRange(1, 100)
        self.count.setValue(1)
        rule.addWidget(self.count)
        rule.addWidget(QLabel("个特殊字符"))
        rule.addStretch(1)
        left.add(_holder(rule))

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.insert_button = make_button("插入特殊字符", "primary", self._insert)
        self.remove_button = make_button("去除特殊字符", "ghost", self._remove)
        actions.addWidget(self.insert_button)
        actions.addWidget(self.remove_button)
        actions.addWidget(make_button("重置", "ghost", self._reset_zero))
        actions.addWidget(make_button("复制结果", "ghost", self._copy_zero))
        actions.addStretch(1)
        left.add(_holder(actions))

        self.zero_result_label = QLabel("结果为：（长度：0）")
        left.add(self.zero_result_label)
        self.zero_result = TextArea(130, read_only=True)
        left.add(self.zero_result)
        self.zero_message = _message_label()
        left.add(self.zero_message)
        left.add(hint("插入规则只对“插入特殊字符”生效；去除时八种字符会全部删掉。"
                      "一次处理的文字不要过长，粘进 Word 可能变卡。"))

        self.near_length = QLabel("请输入需要替换近形字的文字：（长度：0）")
        self.near_length.setWordWrap(True)
        right.add(self.near_length)
        self.near_input = TextArea(130)
        right.add(self.near_input)

        self.similarity = QLineEdit("0.9")
        self.similarity.setPlaceholderText("0.9")
        right.add(form_row("相似性（越大越像）", self.similarity))

        self.ascii_mode = QComboBox()
        self.ascii_mode.addItem("跳过 ASCII 字符（推荐）", True)
        self.ascii_mode.addItem("也替换 ASCII 字符", False)
        right.add(form_row("ASCII 字符", self.ascii_mode))

        self.protect = QLineEdit(_default_protect())
        self.protect.setPlaceholderText("这些字不替换")
        self.protect.setCursorPosition(0)
        right.add(form_row("不替换的字", self.protect))

        near_actions = QHBoxLayout()
        near_actions.setSpacing(SPACE["sm"])
        near_actions.addWidget(make_button("近形字替换", "primary", self._replace_near))
        near_actions.addWidget(make_button("还原", "ghost", self._restore_near))
        near_actions.addWidget(make_button("重置", "ghost", self._reset_near))
        near_actions.addWidget(make_button("复制结果", "ghost", self._copy_near))
        near_actions.addStretch(1)
        right.add(_holder(near_actions))

        self.near_result_label = QLabel("结果为：（长度：0，替换了 0 处）")
        self.near_result_label.setWordWrap(True)
        right.add(self.near_result_label)
        self.near_result = TextArea(130, read_only=True)
        right.add(self.near_result)
        self.near_message = _message_label()
        right.add(self.near_message)
        right.add(hint("候选表来自原版 unvcode：按 Unicode NFKC 分组、按字形像素方差排序。"
                       "“不替换的字”默认读取 system_resource/dont_replace.txt。"
                       "插入特殊字符后会自动把结果送去做一次近形字替换（原版行为）。"))

        self.zero_input.textChanged.connect(self._update_zero_length)
        self.near_input.textChanged.connect(self._update_near_length)

    # ───────────── 状态提示 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _update_zero_length(self, *_):
        self.zero_length.setText("请输入需要插入/去除特殊字符的文字：（长度：%d）"
                                 % len(self.zero_input.toPlainText()))

    def _update_near_length(self, *_):
        self.near_length.setText("请输入需要替换近形字的文字：（长度：%d）"
                                 % len(self.near_input.toPlainText()))

    def _set_busy(self, busy):
        self.insert_button.setEnabled(not busy)
        self.remove_button.setEnabled(not busy)
        self.insert_button.setText("插入中…" if busy else "插入特殊字符")

    # ───────────── 特殊字符 ─────────────

    def _insert(self):
        self._say(self.zero_message, "")
        text = self.zero_input.toPlainText()
        if not text:
            self._say(self.zero_message, "请先输入需要插入特殊字符的文字", C.danger)
            return
        interval = self.interval.value()
        count = self.count.value()
        kind = self.kind.currentData()
        self._set_busy(True)
        self._say(self.zero_message, "正在按词组切分并插入特殊字符…")

        def work():
            return anticensor.insert_special(text, interval, count, kind)

        run_async(self, work, self._on_inserted)

    def _on_inserted(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.zero_message, "插入失败：%s" % error, C.danger)
            return
        self.zero_result.setPlainText(result)
        special = anticensor.count_special(result)
        self.zero_result_label.setText(
            "插入特殊字符后的结果为：（长度：%d，特殊字符 %d 个）" % (len(result), special))
        self._say(self.zero_message,
                  "已插入 %d 个特殊字符，并自动送去近形字替换。" % special, C.success)
        self.near_input.setPlainText(result)
        self._replace_near()

    def _remove(self):
        text = self.zero_input.toPlainText()
        special = anticensor.count_special(text)
        origin = anticensor.remove_special(text)
        self.zero_result.setPlainText(origin)
        self.zero_result_label.setText("去除特殊字符后的结果为：（长度：%d）" % len(origin))
        if special == 0:
            self._say(self.zero_message, "这段文字里没有零宽字符或窄宽空格。", C.warning)
        else:
            self._say(self.zero_message, "已去掉 %d 个特殊字符。" % special, C.success)

    def _copy_zero(self):
        text = self.zero_result.toPlainText()
        if not text:
            self._say(self.zero_message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.zero_result, text)
        self._say(self.zero_message, "结果已复制到剪贴板", C.success)

    def _reset_zero(self):
        self.zero_input.clear()
        self.zero_result.clear()
        self.zero_result_label.setText("结果为：（长度：0）")
        self._say(self.zero_message, "")

    # ───────────── 近形字 ─────────────

    def _replace_near(self):
        text = self.near_input.toPlainText()
        if not text:
            self._say(self.near_message, "请先输入需要替换近形字的文字", C.danger)
            return
        try:
            similarity = float(self.similarity.text().strip())
        except ValueError:
            self._say(self.near_message, "相似性应填 0 到 1 之间的小数，例如 0.9", C.danger)
            return
        try:
            result, replaced = anticensor.replace_near_form(
                text,
                similarity=similarity,
                skip_ascii=bool(self.ascii_mode.currentData()),
                protect=self.protect.text())
        except Exception as exc:          # noqa: BLE001
            self._say(self.near_message, "替换失败：%s" % exc, C.danger)
            return
        self.near_result.setPlainText(result)
        self.near_result_label.setText(
            "结果为：（长度：%d，替换了 %d 处）" % (len(result), replaced))
        if replaced:
            self._say(self.near_message, "已替换 %d 处，可以点“还原”换回原字。" % replaced,
                      C.success)
        else:
            self._say(self.near_message,
                      "没有替换任何字：可能是相似性要求太高，或这些字没有近形候选。",
                      C.warning)

    def _restore_near(self):
        text = self.near_result.toPlainText()
        if not text:
            self._say(self.near_message, "请先做一次近形字替换，再还原", C.danger)
            return
        restored = anticensor.restore_near_form(
            text, skip_ascii=bool(self.ascii_mode.currentData()))
        self.near_result.setPlainText(restored)
        self.near_result_label.setText("已还原：（长度：%d）" % len(restored))
        self._say(self.near_message, "已按候选表把近形字换回原字。", C.success)

    def _copy_near(self):
        text = self.near_result.toPlainText()
        if not text:
            self._say(self.near_message, "还没有结果可以复制", C.warning)
            return
        copy_with_toast(self.near_result, text)
        self._say(self.near_message, "结果已复制到剪贴板", C.success)

    def _reset_near(self):
        self.near_input.clear()
        self.near_result.clear()
        self.near_result_label.setText("结果为：（长度：0，替换了 0 处）")
        self._say(self.near_message, "")


def _default_protect():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(root, "system_resource", "dont_replace.txt")
    try:
        with open(path, encoding="utf-8") as stream:
            content = stream.read().strip()
        return content or anticensor.DEFAULT_PROTECT
    except (OSError, UnicodeDecodeError):
        return anticensor.DEFAULT_PROTECT


def _holder(layout):
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _message_label():
    label = QLabel("")
    label.setWordWrap(True)
    return label


__all__ = ("AntiCensorPage", "VerticalTextPage")
