# -*- coding: utf-8 -*-
"""还没迁移到 PySide6 的页面占位。"""
from PySide6.QtWidgets import QLabel

from app.pages.base import PageBase
from app.widgets import muted


class ComingSoonPage(PageBase):
    def __init__(self, feature):
        super().__init__(feature.title, feature.hint or "")
        card = self.add_card("这一页还在迁移中")
        card.add(muted(
            "这一功能目前只能在原 Tkinter 版里使用。迁移计划是先做校验类与工具类页面，"
            "再做图像与视频相关的页面，因为后者需要把 OpenCV 的显示窗口换成 Qt 的控件。"))
        card.add(QLabel("原来的入口：菜单「%s」" % self._menu_path(feature)))

    @staticmethod
    def _menu_path(feature):
        return feature.title
