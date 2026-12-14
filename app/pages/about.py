# -*- coding: utf-8 -*-
"""关于页与设置页：版本信息、迁移进度、运行环境、路径与登录密码。"""
import hashlib
import importlib
import os
import platform

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QWidget,
)

from app import __version__, login, preferences
from app.core import video
from app.nav import build_catalog, iter_features
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import confirm, copy_with_toast, hint, make_button, muted

PROJECT = login.project_dir()
RESOURCES = login.resource_dir()


def open_path(path):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def _module_version(module_name, attribute="__version__"):
    """返回 (版本文字, 是否可用)；导入失败只当作没装，不抛出。"""
    try:
        module = importlib.import_module(module_name)
    except Exception:                   # noqa: BLE001 - 缺依赖不该让页面打不开
        return "未安装", False
    value = getattr(module, attribute, "")
    return (str(value) if value else "已安装"), True


def _multimedia_text():
    try:
        importlib.import_module("PySide6.QtMultimedia")
    except Exception:                   # noqa: BLE001
        return "未安装（视频页用静态帧预览）", False
    return "可用（QMediaPlayer 播放）", True


def environment_rows():
    """运行环境清单：(名称, 版本或状态, 是否可用)。关于页和设置页共用。"""
    numpy_text, numpy_ok = _module_version("numpy")
    opencv_text, opencv_ok = _module_version("cv2")
    ffmpeg = video.ffmpeg_path()
    multimedia_text, multimedia_ok = _multimedia_text()
    return (
        ("Python", platform.python_version(), True),
        ("PySide6 / Qt", "%s / %s" % (pyside_version, qVersion()), True),
        ("NumPy", numpy_text, numpy_ok),
        ("OpenCV", opencv_text, opencv_ok),
        ("ffmpeg", (os.path.basename(ffmpeg) if ffmpeg else "未找到（pip install imageio-ffmpeg）"),
         bool(ffmpeg)),
        ("QtMultimedia", multimedia_text, multimedia_ok),
    )


def catalog_progress():
    catalog = build_catalog()
    features = list(iter_features(catalog))
    total = len(features)
    ready = sum(1 for feature in features if feature.ready)
    return ready, total, catalog


class AboutPage(PageBase):
    def __init__(self):
        super().__init__("关于本软件", "信安工具箱 · PySide6 重构版。界面重写，算法与文件格式沿用原版。")
        self._build_software_card()
        self._build_progress_card()
        self._build_environment_card()
        self._build_thanks_card()

    def _build_software_card(self):
        card = self.add_card("软件信息")
        card.add(QLabel("版本：%s（PySide6 重构版）" % __version__))
        card.add(muted("界面：PySide6 %s / Qt %s，运行在 Python %s"
                       % (pyside_version, qVersion(), platform.python_version())))
        card.add(muted("加密与隐写算法沿用原 Python 版，密文、密钥、份额文件与原版互通。"))
        card.add(muted("程序完全离线运行，不依赖任何在线服务。"))

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("打开程序目录", "secondary", lambda: open_path(PROJECT)))
        actions.addWidget(make_button("打开资源目录", "secondary", lambda: open_path(RESOURCES)))
        actions.addWidget(make_button("复制版本信息", "ghost", self._copy_info))
        actions.addStretch(1)
        self.copy_note = QLabel("")
        self.copy_note.setObjectName("Faint")
        actions.addWidget(self.copy_note)
        holder = QWidget()
        holder.setLayout(actions)
        card.add(holder)

    def _build_progress_card(self):
        ready, total, catalog = catalog_progress()
        card = self.add_card("迁移进度")
        self.progress_label = QLabel("已迁移 %d / %d 个页面（%d%%）"
                                     % (ready, total, round(ready * 100.0 / total) if total else 0))
        card.add(self.progress_label)
        lines = []
        for category in catalog:
            pages = sum(len(group.features) for group in category.groups)
            done = sum(1 for group in category.groups
                       for feature in group.features if feature.ready)
            lines.append("%s %d/%d（%d 组）"
                         % (category.title, done, pages, len(category.groups)))
        card.add(muted("　".join(lines)))
        card.add(hint("进度直接从 app/nav.py 的导航目录统计，分类下再分组的页面同样按功能累加；"
                      "接上新页面的 factory 后这里会自动更新。"))

    def _build_environment_card(self):
        card = self.add_card("运行环境")
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACE["md"])
        grid.setVerticalSpacing(6)
        for row, (name, value, ok) in enumerate(environment_rows()):
            label = QLabel(name)
            label.setObjectName("SectionLabel")
            grid.addWidget(label, row, 0)
            text = QLabel(value)
            text.setWordWrap(True)
            text.setStyleSheet("color: %s;" % (C.success if ok else C.warning))
            grid.addWidget(text, row, 1)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        card.add(holder)
        card.add(hint("视频功能需要 OpenCV（逐帧读写）和 ffmpeg（合并原音轨）。"
                      "QtMultimedia 只在装了 PySide6-Addons 时可用，没有它视频页会改用静态帧预览。"))

    def _build_thanks_card(self):
        card = self.add_card("作者与致谢")
        card.add(QLabel("原作者：顾浪屿（CrownYou）"))
        card.add(muted("赞助：Promelan"))
        card.add(muted("开源地址：github.com/CrownYou/Information-Security-Toolbox"))
        card.add(muted("界面重构：本次 PySide6 迁移；算法与常量保持与原版一致，方便两边互相读取。"))

    def _copy_info(self):
        ready, total, _catalog = catalog_progress()
        text = ("信安工具箱 %s（PySide6 重构版）\nPython %s\nPySide6 %s / Qt %s\n已迁移 %d/%d 个页面"
                % (__version__, platform.python_version(), pyside_version, qVersion(), ready, total))
        copy_with_toast(self, text)
        self.copy_note.setText("已复制")


class SettingsPage(PageBase):
    def __init__(self):
        super().__init__("设置", "登录密码、文件位置和运行环境。界面缩放跟随系统 DPI，不需要手动调。")
        self._build_security_card()
        self._build_paths_card()
        self._build_environment_card()
        self._build_display_card()

    # ───────────── 登录与安全 ─────────────

    def _build_security_card(self):
        card = self.add_card("登录与安全")
        self.password_state = QLabel("")
        self.password_state.setWordWrap(True)
        card.add(self.password_state)
        card.add(muted("登录密码把「密码 + 固定盐」的 SHA-256 摘要保存在 %s，与原版共用同一个文件。"
                       "忘记密码没有后门：删除这个文件会恢复为空密码。" % login.stored_hash_path()))

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        self.current = QLineEdit()
        self.current.setEchoMode(QLineEdit.EchoMode.Password)
        self.current.setPlaceholderText("当前密码，初始为空")
        self.new = QLineEdit()
        self.new.setEchoMode(QLineEdit.EchoMode.Password)
        self.new.setPlaceholderText("新密码，留空表示清除")
        self.confirm = QLineEdit()
        self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm.setPlaceholderText("再输入一次新密码")
        for caption, widget in (("当前密码", self.current), ("新密码", self.new), ("确认新密码", self.confirm)):
            label = QLabel(caption)
            label.setObjectName("SectionLabel")
            row.addWidget(label)
            row.addWidget(widget, 1)
        card.add(_holder(row))

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("保存密码", "primary", self._save_password))
        actions.addStretch(1)
        self.password_message = QLabel("")
        self.password_message.setWordWrap(True)
        actions.addWidget(self.password_message, 2)
        card.add(_holder(actions))
        self._refresh_password_state()

    def _refresh_password_state(self):
        stored = login.read_stored_hash()
        empty = hashlib.sha256(("" + login.SALT).encode("utf-8")).digest()
        if not stored:
            text, color = "找不到密码文件 %s，登录会被拒绝" % login.stored_hash_path(), C.danger
        elif stored == empty:
            text, color = "当前是空密码（初始状态），直接点「登录」即可", C.warning
        else:
            text, color = "已经设置登录密码", C.success
        self.password_state.setText(text)
        self.password_state.setStyleSheet("color: %s;" % color)

    def _save_password(self):
        stored = login.read_stored_hash()
        if not stored:
            self._say_password("找不到密码文件，无法保存", C.danger)
            return
        current = hashlib.sha256((self.current.text() + login.SALT).encode("utf-8")).digest()
        if current != stored:
            self._say_password("当前密码不对", C.danger)
            return
        if self.new.text() != self.confirm.text():
            self._say_password("两次输入的新密码不一致", C.danger)
            return
        if self.new.text() and len(self.new.text()) < 4:
            self._say_password("新密码至少 4 位；留空表示清除密码", C.danger)
            return
        if not self.new.text() and not confirm(self, "清除登录密码", "确定要把登录密码清空吗？"):
            return
        digest = hashlib.sha256((self.new.text() + login.SALT).encode("utf-8")).digest()
        try:
            with open(login.stored_hash_path(), "wb") as stream:
                stream.write(digest)
        except OSError as exc:
            self._say_password("保存失败：%s" % exc, C.danger)
            return
        self.current.clear()
        self.new.clear()
        self.confirm.clear()
        self._refresh_password_state()
        self._say_password("密码已更新", C.success)

    def _say_password(self, text, color=None):
        self.password_message.setText(text)
        self.password_message.setStyleSheet("color: %s;" % (color or C.text_muted))

    # ───────────── 文件位置 ─────────────

    def _build_paths_card(self):
        card = self.add_card("文件位置")
        for caption, path in (("程序目录", PROJECT), ("资源目录", RESOURCES)):
            label = QLabel("%s：%s" % (caption, path))
            label.setWordWrap(True)
            label.setObjectName("Muted")
            card.add(label)
        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("打开程序目录", "secondary", lambda: open_path(PROJECT)))
        actions.addWidget(make_button("打开资源目录", "secondary", lambda: open_path(RESOURCES)))
        actions.addStretch(1)
        card.add(_holder(actions))

    # ───────────── 运行环境 ─────────────

    def _build_environment_card(self):
        card = self.add_card("运行环境与视频支持")
        self.env_holder = QWidget()
        self.env_grid = QGridLayout(self.env_holder)
        self.env_grid.setContentsMargins(0, 0, 0, 0)
        self.env_grid.setHorizontalSpacing(SPACE["md"])
        self.env_grid.setVerticalSpacing(6)
        card.add(self.env_holder)
        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("重新检测", "ghost", self._refresh_environment))
        actions.addStretch(1)
        card.add(_holder(actions))
        card.add(hint("写入视频需要 OpenCV 和 ffmpeg；只有 OpenCV 也能读视频，但没有 ffmpeg 时无法把原音轨搬过来。"))
        self._refresh_environment()

    def _refresh_environment(self):
        while self.env_grid.count():
            item = self.env_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for row, (name, value, ok) in enumerate(environment_rows()):
            label = QLabel(name)
            label.setObjectName("SectionLabel")
            self.env_grid.addWidget(label, row, 0)
            text = QLabel(value)
            text.setWordWrap(True)
            text.setStyleSheet("color: %s;" % (C.success if ok else C.warning))
            self.env_grid.addWidget(text, row, 1)
        self.env_grid.setColumnStretch(1, 1)

    # ───────────── 界面 ─────────────

    def _build_display_card(self):
        card = self.add_card("界面与显示")
        self.always_on_top = QCheckBox("窗口置顶")
        self.always_on_top.setChecked(preferences.always_on_top())
        self.always_on_top.toggled.connect(self._toggle_always_on_top)
        card.add(self.always_on_top)
        card.add(muted("勾选后主窗口会保持在其他窗口上面；状态保存在 QSettings 里，"
                       "下次启动会自动恢复。"))
        card.add(muted("Qt 会跟随 Windows 的缩放比例（125%、150% 等），不需要像原版那样手动填缩放倍数。"))
        card.add(muted("字体与配色统一从 app/theme.py 和 app/styles.py 读取，改一处即可整体换肤。"))
        card.add(muted("页面左侧的搜索框按标题、说明和关键词过滤；右侧状态栏显示当前功能与迁移进度。"))

    def _main_window(self):
        window = self.window()
        if window is not None and window.__class__.__name__ == "MainWindow":
            return window
        candidates = [widget for widget in QApplication.topLevelWidgets()
                      if widget.__class__.__name__ == "MainWindow"]
        for candidate in candidates:
            if candidate.isVisible():
                return candidate
        return candidates[0] if candidates else None

    def _toggle_always_on_top(self, checked):
        preferences.set_always_on_top(checked)
        window = self._main_window()
        if window is None:
            return
        window.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        window.show()


def _holder(layout):
    widget = QWidget()
    widget.setLayout(layout)
    return widget
