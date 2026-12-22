# -*- coding: utf-8 -*-
"""帮助索引页：左侧主题列表，右侧只读正文，顶部搜索框过滤列表。

正文与常量全部来自 app.pages.help，本页只负责排版，不复制文本。
"""
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
    QSplitter, QVBoxLayout, QWidget,
)

from app.pages.base import PageBase
from app.pages.help import TOPICS
from app.theme import SPACE
from app.widgets import TextArea, hint

# 原 Tkinter 版「帮助」菜单的排列顺序：软件介绍、隐写术、工具箱、加密功能、哈希。
TOPIC_ORDER = (
    "intro",
    "video_logo", "nearest", "hide_zip", "zero_width", "qr_confuse",
    "invisible_qr", "two_faces", "brightness", "fourier",
    "hsv", "base64", "fancy", "anti", "vertical", "rs",
    "rsa", "sign", "ecc", "ecc_sign", "tss", "dh", "shamir", "aes", "lattice",
    "sudoku_zk", "ckks",
    "hash",
)

NO_MATCH = "没有匹配的主题。换个关键词，或者清空搜索框。"


@dataclass(frozen=True)
class HelpTopic:
    key: str
    title: str
    text: str


def topics():
    """按原版菜单顺序列出主题；TOPICS 里新增但没登记顺序的排在最后，不会漏。"""
    keys = [key for key in TOPIC_ORDER if key in TOPICS]
    keys.extend(key for key in TOPICS if key not in keys)
    return [HelpTopic(key, TOPICS[key][0], TOPICS[key][1]) for key in keys]


class HelpIndexPage(PageBase):
    def __init__(self, parent=None):
        entries = topics()
        super().__init__(
            "使用说明",
            "原版帮助菜单的 %d 个主题都在这页：左侧选主题，右侧读正文，顶部搜索框按主题名过滤。"
            % len(entries),
            parent)
        self.topics = entries
        self._items = []
        self._empty = False

        bar = QHBoxLayout()
        bar.setSpacing(SPACE["sm"])
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索主题名称…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        bar.addWidget(self.search, 1)
        self.count_label = hint("")
        bar.addWidget(self.count_label)

        self.topic_list = QListWidget()
        self.topic_list.setObjectName("HelpTopicList")
        self.topic_list.setMinimumWidth(200)
        self.topic_list.setMaximumWidth(300)
        for topic in self.topics:
            item = QListWidgetItem(topic.title)
            item.setToolTip(topic.title)
            self.topic_list.addItem(item)
            self._items.append(item)
        self.topic_list.currentRowChanged.connect(self._show_topic)

        self.text_view = TextArea(540, read_only=True, monospace=True)
        self.text_view.setMinimumHeight(0)          # TextArea 默认固定高度，这里改回可伸缩
        self.text_view.setMaximumHeight(16777215)
        self.text_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self.topic_list)
        split.addWidget(self.text_view)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([240, 780])

        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["sm"])
        layout.addLayout(bar)
        video_label = QLabel(
            '配套视频讲解（B 站）：<a href="https://www.bilibili.com/video/BV1UnCRzbEYg/">'
            '9 分钟看懂后量子密码的地基：格密码</a>')
        video_label.setOpenExternalLinks(True)
        video_label.setTextFormat(Qt.TextFormat.RichText)
        video_label.setObjectName("Muted")
        layout.addWidget(video_label)
        layout.addWidget(split, 1)

        self.add_widget(holder)
        self.body.setStretch(self.body.count() - 1, 0)      # 让索引区吃掉多余高度
        self.body.setStretch(self.body.indexOf(holder), 1)

        self._update_count()
        if self.topics:
            self.topic_list.setCurrentRow(0)

    def visible_topics(self):
        return [topic for topic, item in zip(self.topics, self._items) if not item.isHidden()]

    def _update_count(self):
        shown = len(self.visible_topics())
        total = len(self.topics)
        if shown == total:
            self.count_label.setText("%d 个主题" % total)
        else:
            self.count_label.setText("%d / %d 个主题" % (shown, total))

    def _apply_filter(self):
        keyword = self.search.text().strip().lower()
        for topic, item in zip(self.topics, self._items):
            item.setHidden(bool(keyword) and keyword not in topic.title.lower())
        self._update_count()

        visible = [row for row, item in enumerate(self._items) if not item.isHidden()]
        if not visible:
            self._empty = True
            self.text_view.setPlainText(NO_MATCH)
            return
        row = self.topic_list.currentRow()
        if row not in visible:
            row = visible[0]
            self.topic_list.setCurrentRow(row)
        if self._empty:
            self._empty = False
            self._show_topic(row)

    def _show_topic(self, row):
        if row < 0 or row >= len(self.topics):
            return
        self.text_view.setPlainText(self.topics[row].text)
        self.text_view.moveCursor(QTextCursor.MoveOperation.Start)
