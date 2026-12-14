# -*- coding: utf-8 -*-
"""总览页：快速入口、迁移进度与说明。"""
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.nav import iter_features
from app.pages.base import PageBase
from app.theme import SPACE
from app.widgets import make_button, muted


class HomePage(PageBase):
    def __init__(self, window):
        super().__init__("欢迎使用信安工具箱",
                         "左侧是两级导航：先选分类，再按分组找功能。顶部搜索框可以按名称或关键词过滤。所有计算都在本机完成，不产生网络请求。")
        self.window = window

        quick = self.add_card("快速开始")
        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        for key, label in (("hash_word", "哈希校验文字"), ("zero_width", "零宽度字符隐写")):
            feature = self._find(key)
            if feature is not None:
                button = make_button(label, "primary", lambda _=False, f=feature: window.open_feature(f))
                row.addWidget(button)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        quick.add(holder)

        progress = self.add_card("迁移进度")
        ready = [feature for feature in iter_features(window.catalog) if feature.ready]
        total = sum(1 for _ in iter_features(window.catalog))
        progress.add(QLabel("已迁移 %d / %d 个页面。" % (len(ready), total)))
        progress.add(muted("已可用的页面：" + "、".join(f.title for f in ready)))

        about = self.add_card("关于这次重构")
        about.add(muted(
            "这一版用 PySide6 重写了界面，算法与文件格式沿用原 Python 版，"
            "加解密结果仍可与原版互通。原 Tkinter 版完整保留在项目根目录，"
            "两份程序可以并存，各自的密钥与密文目录互不影响。"))
        about.add(muted(
            "没有迁移完成的页面会在导航里标注「待迁移」，点开会有说明。"
            "迁移顺序按使用频率排列，先做校验类与工具类，再做图像与视频。"))

    def _find(self, key):
        for feature in iter_features(self.window.catalog):
            if feature.key == key:
                return feature
        return None
