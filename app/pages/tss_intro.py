# -*- coding: utf-8 -*-
"""门限签名介绍页：直接显示 Tkinter 版 threshold_intro 里的 INTRO_TEXT，不复制文本。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from app.core import threshold as tss
from app.pages.base import PageBase
from app.widgets import hint


class TssIntroPage(PageBase):
    def __init__(self):
        super().__init__(
            "门限签名介绍",
            "t-of-n 门限签名的原理、四个页面的用法与注意事项；正文和 Tkinter 版共用同一份文本。")

        card = self.add_card()
        self.intro = QLabel(tss.intro_text())
        self.intro.setWordWrap(True)
        self.intro.setTextFormat(Qt.TextFormat.PlainText)
        self.intro.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.add(self.intro)

        card.add(hint("这份正文来自 system_resource/MyThresholdSignature.py 的 INTRO_TEXT，"
                      "两套界面改一处即可同时生效。"))
