# -*- coding: utf-8 -*-
"""零宽度字符隐写页。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import zero_width
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, make_button, muted


class ZeroWidthPage(PageBase):
    def __init__(self):
        super().__init__("零宽度字符隐写术",
                         "把信息编成零宽字符插进一段正常文字里，肉眼看不出来。左边生成，右边解析。")

        left = Card("① 隐写")
        right = Card("② 解析")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.mode = QComboBox()
        self.mode.addItems(["隐写", "保护"])
        left.add(self._labeled_row("模式", self.mode))
        self.mode_help = muted(
            "隐写：把隐藏文字编成零宽字符，整串插在正文第一个字后面，一眼看不出；"
            "复制粘贴时容易整段带走。\n"
            "保护：按词把正文切成若干组，零宽字符插在每组的接缝处，分散在全文里；"
            "被整体清除开头字符时更难一次性删干净，适合正文较长、担心被简单过滤的场景。")
        left.add(self.mode_help)

        left.add(muted("显示的文字（别人看到的正文）"))
        self.visible = TextArea(100)
        left.add(self.visible)

        left.add(muted("隐藏的文字（要藏起来的信息）"))
        self.hidden = TextArea(100)
        left.add(self.hidden)

        buttons = QHBoxLayout()
        buttons.setSpacing(SPACE["sm"])
        buttons.addWidget(make_button("生成", "primary", self._encode))
        buttons.addWidget(make_button("复制结果", "ghost", self._copy))
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        left.add(holder)

        self.encoded = TextArea(120, read_only=True)
        left.add(self.encoded)
        self.encode_message = QLabel("")
        self.encode_message.setStyleSheet("color: %s;" % C.danger)
        left.add(self.encode_message)

        right.add(muted("把带零宽字符的文字粘贴到这里"))
        self.carrier = TextArea(160)
        right.add(self.carrier)

        check_buttons = QHBoxLayout()
        check_buttons.setSpacing(SPACE["sm"])
        check_buttons.addWidget(make_button("解析", "primary", self._decode))
        check_buttons.addWidget(make_button("重置", "ghost", self._reset))
        check_buttons.addWidget(make_button("复制结果", "ghost", self._copy_decoded))
        check_buttons.addStretch(1)
        check_holder = QWidget()
        check_holder.setLayout(check_buttons)
        right.add(check_holder)

        right.add(muted("解析结果"))
        self.decoded = TextArea(120, read_only=True)
        right.add(self.decoded)
        right.body.addStretch(1)

    @staticmethod
    def _labeled_row(label_text, widget):
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["sm"])
        label = QLabel(label_text)
        label.setObjectName("SectionLabel")
        label.setFixedWidth(52)
        layout.addWidget(label)
        layout.addWidget(widget, 1)
        return holder

    def _encode(self):
        self.encode_message.setText("")
        try:
            if self.mode.currentText() == "保护":
                value = zero_width.encode_protect(self.visible.toPlainText(), self.hidden.toPlainText())
            else:
                value = zero_width.encode(self.visible.toPlainText(), self.hidden.toPlainText())
        except Exception as exc:      # noqa: BLE001
            self.encoded.setPlainText("")
            self.encode_message.setText("生成失败：%s" % exc)
            return
        self.encoded.setPlainText(value)

    def _decode(self):
        try:
            value = zero_width.decode(self.carrier.toPlainText())
        except Exception as exc:      # noqa: BLE001
            self.decoded.setPlainText("解析失败：%s" % exc)
            return
        self.decoded.setPlainText(value)

    def _reset(self):
        self.carrier.clear()
        self.decoded.clear()

    def _copy(self):
        copy_with_toast(self.encoded, self.encoded.toPlainText())

    def _copy_decoded(self):
        copy_with_toast(self.decoded, self.decoded.toPlainText())
