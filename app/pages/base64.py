# -*- coding: utf-8 -*-
"""Base64 转码页。"""
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.core import encoding
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, make_button, muted


class Base64Page(PageBase):
    def __init__(self):
        super().__init__("Base64 转码",
                         "支持 UTF-8、GBK 和字节码三种编码方式，可以转成 emoji 表情再发出去。")

        options = self.add_card("编码选项")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        self.text_encoding = QComboBox()
        self.text_encoding.addItems(["utf-8", "gbk", "字节码"])
        row.addWidget(self._labeled("明文编码", self.text_encoding))
        self.emoji = QCheckBox("使用 emoji 表示 base64")
        row.addWidget(self.emoji)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        options.add(holder)

        pane_row = QHBoxLayout()
        pane_row.setSpacing(SPACE["md"])

        left = Card("左侧文本")
        self.left_text = TextArea(240)
        left.add(self.left_text)
        left_actions = QHBoxLayout()
        left_actions.setSpacing(SPACE["sm"])
        left_actions.addWidget(make_button("清空", "ghost", self.left_text.clear))
        left_actions.addWidget(make_button("复制", "ghost",
                                           lambda: copy_with_toast(self, self.left_text.toPlainText())))
        left_actions.addStretch(1)
        left_holder = QWidget()
        left_holder.setLayout(left_actions)
        left.add(left_holder)

        middle = QWidget()
        middle.setFixedWidth(150)
        column = QVBoxLayout(middle)
        column.setContentsMargins(0, 60, 0, 0)
        column.setSpacing(10)
        column.addWidget(make_button("base64 编码 →", "primary", self._left_to_right_encode))
        column.addWidget(make_button("← base64 编码", "secondary", self._right_to_left_encode))
        column.addSpacing(10)
        column.addWidget(make_button("base64 解码 →", "primary", self._left_to_right_decode))
        column.addWidget(make_button("← base64 解码", "secondary", self._right_to_left_decode))
        column.addStretch(1)

        right = Card("右侧文本")
        self.right_text = TextArea(240)
        right.add(self.right_text)
        right_actions = QHBoxLayout()
        right_actions.setSpacing(SPACE["sm"])
        right_actions.addWidget(make_button("清空", "ghost", self.right_text.clear))
        right_actions.addWidget(make_button("复制", "ghost",
                                            lambda: copy_with_toast(self, self.right_text.toPlainText())))
        right_actions.addStretch(1)
        right_holder = QWidget()
        right_holder.setLayout(right_actions)
        right.add(right_holder)

        pane_row.addWidget(left, 1)
        pane_row.addWidget(middle, 0)
        pane_row.addWidget(right, 1)
        self.add_layout(pane_row)

        self.message = QLabel("")
        self.message.setStyleSheet("color: %s;" % C.danger)
        self.add_widget(self.message)
        self.add_widget(muted("emoji 编码后的内容建议用邮件或 txt 文档传输，"
                              "聊天软件可能把表情替换掉，接收方就解不出来了。"))

    @staticmethod
    def _labeled(label_text, widget):
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["sm"])
        label = QLabel(label_text)
        label.setObjectName("SectionLabel")
        layout.addWidget(label)
        layout.addWidget(widget)
        return holder

    def _options(self):
        return self.text_encoding.currentText(), self.emoji.isChecked()

    def _run(self, source, target, encode):
        self.message.setText("")
        text = source.toPlainText().rstrip("\n")
        encoding_name, emoji = self._options()
        try:
            if encode:
                value = encoding.encode(text, encoding_name, emoji)
            else:
                value = encoding.decode(text, encoding_name, emoji)
        except Exception as exc:      # noqa: BLE001
            self.message.setText("转换失败：%s" % exc)
            return
        target.setPlainText(value)

    def _left_to_right_encode(self):
        self._run(self.left_text, self.right_text, True)

    def _right_to_left_encode(self):
        self._run(self.right_text, self.left_text, True)

    def _left_to_right_decode(self):
        self._run(self.left_text, self.right_text, False)

    def _right_to_left_decode(self):
        self._run(self.right_text, self.left_text, False)
