# -*- coding: utf-8 -*-
"""页面基类：标题栏 + 可滚动的内容列（卡片靠上、最大宽度居中）。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from app.theme import SPACE
from app.widgets import Card


class PageBase(QWidget):
    def __init__(self, title, subtitle="", parent=None):
        super().__init__(parent)
        self.setObjectName("PageBody")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["md"])
        header_layout.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("H1")
        header_layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("Subtitle")
            subtitle_label.setWordWrap(True)
            header_layout.addWidget(subtitle_label)
        root.addWidget(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(0)

        self.column = QWidget()
        self.column.setMaximumWidth(1060)
        self.body = QVBoxLayout(self.column)
        self.body.setContentsMargins(SPACE["xl"], 0, SPACE["xl"], SPACE["xl"])
        self.body.setSpacing(SPACE["md"])

        holder_layout.addStretch(1)
        holder_layout.addWidget(self.column, 100)
        holder_layout.addStretch(1)
        self.scroll.setWidget(holder)
        root.addWidget(self.scroll, 1)

        self.body.addStretch(1)

    def add_card(self, title=None):
        card = Card(title)
        self.body.insertWidget(self.body.count() - 1, card)
        return card

    def add_layout(self, layout):
        """把一行/一列布局插到卡片列表末尾。"""
        widget = QWidget()
        widget.setLayout(layout)
        self.body.insertWidget(self.body.count() - 1, widget)
        return widget

    def add_row(self, *widgets, stretch=True):
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        for widget in widgets:
            row.addWidget(widget, 1 if stretch else 0)
        return self.add_layout(row)

    def add_columns(self, *widgets):
        """等宽并排的若干栏，窄窗口下允许内容自行收缩。"""
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        for widget in widgets:
            widget.setMinimumWidth(0)
            row.addWidget(widget, 1)
        return self.add_layout(row)

    def add_widget(self, widget):
        self.body.insertWidget(self.body.count() - 1, widget)
        return widget
