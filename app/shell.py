# -*- coding: utf-8 -*-
"""主窗口与侧边导航。"""
from dataclasses import dataclass, field

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QStatusBar, QVBoxLayout, QWidget,
)

from app.icon import app_icon
from app.nav import build_catalog, iter_features
from app.pages.about import AboutPage
from app.pages.coming_soon import ComingSoonPage
from app.pages.home import HomePage
from app.preferences import always_on_top
from app.theme import C, SPACE
from app.widgets import badge, make_button


@dataclass
class _CategoryRow:
    """侧边栏里一个可折叠分类：标题行、子项容器和分组记录。"""

    category: object
    block: QWidget
    toggle: QPushButton
    arrow: QLabel
    children: QWidget
    groups: list = field(default_factory=list)   # (group, caption_label, [(feature, button)])


class Sidebar(QWidget):
    feature_selected = Signal(object)
    settings_requested = Signal()
    about_requested = Signal()

    def __init__(self, catalog, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(258)
        self._catalog = catalog
        self._buttons = []          # (feature, button)
        self._rows = []             # _CategoryRow
        self._collapsed = set()     # 被用户收起的分类标题

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_brand())
        root.addWidget(self._build_search())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.nav_layout = QVBoxLayout(holder)
        self.nav_layout.setContentsMargins(10, 4, 10, 10)
        self.nav_layout.setSpacing(2)
        self.nav_layout.addStretch(1)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)

        root.addWidget(self._build_footer())
        self._build_nav()

    # ───────────── 构造 ─────────────

    def _build_brand(self):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(10)

        logo = QLabel("信")
        logo.setFixedSize(36, 36)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 %s, stop:1 #7C3AED);"
            "color: white; border-radius: 10px; font-size: 15pt; font-weight: 600;" % C.accent)
        layout.addWidget(logo)

        text = QVBoxLayout()
        text.setSpacing(0)
        name = QLabel("信安工具箱")
        name.setStyleSheet("font-size: 12pt; font-weight: 600;")
        tag = QLabel("本地加密 · 隐写 · 哈希")
        tag.setObjectName("Faint")
        text.addWidget(name)
        text.addWidget(tag)
        layout.addLayout(text, 1)
        return widget

    def _build_search(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 4, 16, 10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索功能…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._on_search())
        layout.addWidget(self.search)
        return widget

    def _build_footer(self):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(12, 6, 12, 12)
        layout.setSpacing(6)
        settings = make_button("设置", "ghost", self.settings_requested.emit)
        about = make_button("关于", "ghost", self.about_requested.emit)
        layout.addWidget(settings)
        layout.addWidget(about)
        layout.addStretch(1)
        return widget

    def _build_nav(self):
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        for category in self._catalog:
            block = QWidget()
            block_layout = QVBoxLayout(block)
            block_layout.setContentsMargins(0, 0, 0, 4)
            block_layout.setSpacing(1)

            header = QWidget()
            header_layout = QHBoxLayout(header)
            header_layout.setContentsMargins(4, 2, 4, 2)
            header_layout.setSpacing(8)
            header_layout.addWidget(badge(category.badge, category.color, 22))

            toggle = QPushButton(category.title)
            toggle.setObjectName("NavGroup")
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setFlat(True)
            header_layout.addWidget(toggle, 1)

            arrow = QLabel("▾")
            arrow.setObjectName("Faint")
            header_layout.addWidget(arrow)
            block_layout.addWidget(header)

            children = QWidget()
            children_layout = QVBoxLayout(children)
            children_layout.setContentsMargins(6, 0, 0, 0)
            children_layout.setSpacing(1)
            groups = []
            for group in category.groups:
                caption = QLabel(group.title)
                caption.setObjectName("NavGroupTitle")
                children_layout.addWidget(caption)
                items = []
                for feature in group.features:
                    button = QPushButton(feature.title)
                    button.setObjectName("NavItem")
                    button.setCheckable(True)
                    button.setCursor(Qt.CursorShape.PointingHandCursor)
                    button.setToolTip(feature.hint or feature.title)
                    if not feature.ready:
                        button.setToolTip("这一页还没迁移到 PySide6")
                    button.clicked.connect(
                        lambda _=False, f=feature: self.feature_selected.emit(f))
                    self._group.addButton(button)
                    children_layout.addWidget(button)
                    self._buttons.append((feature, button))
                    items.append((feature, button))
                groups.append((group, caption, items))
            block_layout.addWidget(children)

            row = _CategoryRow(category, block, toggle, arrow, children, groups)
            toggle.clicked.connect(lambda _=False, r=row: self._toggle(r))
            self._rows.append(row)
            self.nav_layout.insertWidget(self.nav_layout.count() - 1, block)

    # ───────────── 搜索与选中 ─────────────

    def _on_search(self):
        if self.search.text().strip():
            self._collapsed.clear()     # 搜索永远重新展开命中项
        self._apply_filter()

    def _toggle(self, row):
        title = row.category.title
        if title in self._collapsed:
            self._collapsed.discard(title)
        else:
            self._collapsed.add(title)
        self._apply_filter()

    def _apply_filter(self):
        keyword = self.search.text().strip().lower()
        for row in self._rows:
            any_hit = False
            for _group, caption, items in row.groups:
                group_hit = False
                for feature, button in items:
                    hit = self._matches(feature, keyword)
                    button.setVisible(hit)
                    group_hit = group_hit or hit
                caption.setVisible(group_hit)
                any_hit = any_hit or group_hit

            expanded = row.category.title not in self._collapsed
            row.block.setVisible(any_hit or not keyword)
            row.children.setVisible(expanded)
            row.arrow.setText("▾" if expanded else "▸")

    @staticmethod
    def _matches(feature, keyword):
        if not keyword:
            return True
        text = ("%s %s %s" % (feature.title, feature.hint, feature.keywords)).lower()
        return keyword in text

    def _button_of(self, feature):
        for item, button in self._buttons:
            if item is feature:
                return button
        return None

    def select(self, feature):
        button = self._button_of(feature)
        if button is not None:
            button.setChecked(True)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("信安工具箱")
        self.setWindowIcon(app_icon())
        self.resize(1220, 800)
        self.setMinimumSize(980, 640)
        if always_on_top():
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        self.catalog = build_catalog()
        self.sidebar = Sidebar(self.catalog)

        self.content = QWidget()
        self.content.setObjectName("ContentRoot")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(self.content, 1)
        self.setCentralWidget(central)

        status = QStatusBar()
        self.status_label = QLabel("就绪")
        self.count_label = QLabel()
        status.addWidget(self.status_label, 1)
        status.addPermanentWidget(self.count_label)
        self.setStatusBar(status)

        self.sidebar.feature_selected.connect(self.open_feature)
        self.sidebar.settings_requested.connect(self.open_settings)
        self.sidebar.about_requested.connect(self.open_about)

        features = list(iter_features(self.catalog))
        total = len(features)
        ready = sum(1 for feature in features if feature.ready)
        self.count_label.setText("已迁移 %d / %d 个页面" % (ready, total))

        self._page = None
        self.open_home()

    def open_feature(self, feature):
        self.sidebar.select(feature)
        if feature.ready:
            try:
                page = feature.factory()
            except Exception as exc:      # noqa: BLE001
                from app.widgets import show_error
                show_error(self, "无法打开该功能", exc)
                return
        else:
            page = ComingSoonPage(feature)
        self._show(page)
        self.status_label.setText(feature.title)

    def open_home(self):
        self._show(HomePage(self))
        self.status_label.setText("就绪")

    def open_settings(self):
        from app.pages.about import SettingsPage
        self._show(SettingsPage())
        self.status_label.setText("设置")

    def open_about(self):
        self._show(AboutPage())
        self.status_label.setText("关于")

    def _show(self, page):
        if self._page is not None:
            self.content_layout.removeWidget(self._page)
            self._page.hide()
            self._page.setParent(None)
            self._page.deleteLater()
        self._page = page
        self.content_layout.addWidget(page)
