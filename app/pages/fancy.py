# -*- coding: utf-8 -*-
"""英文花式字体转换页。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import fancy
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, make_button, muted


class FancyPage(PageBase):
    def __init__(self):
        super().__init__("英文花式字体转换器",
                         "把英文字母转成粗体、花体、哥特体等 Unicode 艺术字，可以直接粘到社交软件里。")

        card = self.add_card("转换")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        label = QLabel("目标字体")
        label.setObjectName("SectionLabel")
        row.addWidget(label)
        self.style = QComboBox()
        for key, name in fancy.LABELS.items():
            self.style.addItem(name, key)
        row.addWidget(self.style, 1)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        card.add(holder)

        card.add(muted("原始文字（只转换英文字母与数字，中文和其他符号保持原样）"))
        self.source = TextArea(120)
        card.add(self.source)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("转换", "primary", self._convert))
        actions.addWidget(make_button("清空", "ghost", self._clear))
        actions.addWidget(make_button("复制结果", "ghost",
                                      lambda: copy_with_toast(self, self.result.toPlainText())))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        card.add(action_holder)

        card.add(muted("转换结果"))
        self.result = TextArea(120)
        card.add(self.result)

        self.message = QLabel("")
        self.message.setStyleSheet("color: %s;" % C.danger)
        card.add(self.message)

        self.source.textChanged.connect(self._convert)

    def _convert(self):
        self.message.setText("")
        try:
            self.result.setPlainText(fancy.convert(self.source.toPlainText(), self.style.currentData()))
        except Exception as exc:      # noqa: BLE001
            self.result.setPlainText("")
            self.message.setText("转换失败：%s" % exc)

    def _clear(self):
        self.source.clear()
        self.result.clear()
