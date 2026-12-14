# -*- coding: utf-8 -*-
"""幻影坦克（背景色）页：两张图叠成一张带透明通道的 PNG，换背景色换一张脸。"""
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from app.core import imaging
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, ImagePreview, PathField, form_row, hint, make_button,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


def _section(text):
    label = QLabel(text)
    label.setObjectName("SectionLabel")
    return label


def _rgb_row(red, green, blue):
    row = QHBoxLayout()
    row.setSpacing(SPACE["sm"])
    spins = []
    for name, value in (("R", red), ("G", green), ("B", blue)):
        label = QLabel(name)
        label.setObjectName("SectionLabel")
        spin = QSpinBox()
        spin.setObjectName("CompactSpin")
        spin.setRange(0, 255)
        spin.setValue(value)
        spins.append(spin)
        row.addWidget(label)
        row.addWidget(spin)
    row.addStretch(1)
    holder = QWidget()
    holder.setLayout(row)
    return holder, spins


class TwoFacesPage(PageBase):
    def __init__(self):
        super().__init__(
            "幻影坦克（背景色）",
            "把表图与里图算成一张带透明通道的 PNG：在表图设定的背景色下看到表图，换成里图的背景色就看到里图。")
        self._outer = None
        self._inner = None
        self._result = None

        left = Card("① 表图片（在设定的背景色下显示）")
        right = Card("② 里图片（在设定的背景色下显示）")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.outer = PathField("表图片", file_filter=IMAGE_FILTER)
        left.add(self.outer)
        left.add(_section("表图片的显示背景色（R/G/B）"))
        self.outer_rgb_holder, self.outer_spins = _rgb_row(255, 255, 255)
        left.add(self.outer_rgb_holder)
        self.outer_preview = ImagePreview(180, "表图片预览")
        left.add(self.outer_preview)

        self.inner = PathField("里图片", file_filter=IMAGE_FILTER)
        right.add(self.inner)
        right.add(_section("里图片的显示背景色（R/G/B）"))
        self.inner_rgb_holder, self.inner_spins = _rgb_row(0, 0, 0)
        right.add(self.inner_rgb_holder)
        self.inner_preview = ImagePreview(180, "里图片预览")
        right.add(self.inner_preview)

        card = self.add_card("③ 生成幻影坦克")
        self.save_dir = QComboBox()
        self.save_dir.addItems(["表图片所在文件夹", "里图片所在文件夹"])
        card.add(form_row("结果保存到", self.save_dir))

        self.preview_row = QHBoxLayout()
        self.preview_row.setSpacing(SPACE["sm"])
        self.outer_look = ImagePreview(200, "放到表图背景色上")
        self.inner_look = ImagePreview(200, "放到里图背景色上")
        for caption, widget in (("在表图背景色下看到", self.outer_look),
                                ("在里图背景色下看到", self.inner_look)):
            column = QVBoxLayout()
            column.setSpacing(SPACE["xs"])
            column.addWidget(_section(caption))
            column.addWidget(widget)
            holder = QWidget()
            holder.setLayout(column)
            self.preview_row.addWidget(holder, 1)
        preview_holder = QWidget()
        preview_holder.setLayout(self.preview_row)
        card.add(preview_holder)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成预览", "primary", self._generate)
        actions.addWidget(self.generate_button)
        self.save_button = make_button("保存结果", "ghost", self._save)
        self.save_button.setEnabled(False)
        actions.addWidget(self.save_button)
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        holder = QWidget()
        holder.setLayout(actions)
        card.add(holder)

        self.message = QLabel("等待开始")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.message)
        card.add(hint("两张图的亮度越接近各自设定的背景色，透明通道越干净、切换效果越好。"
                      "结果固定存成 PNG：<表图名>_ego_show_on_rgb_R_G_B.png，"
                      "换背景色就能看到不同的一张。"))

        self.outer.edit.textChanged.connect(self._auto_load_outer)
        self.inner.edit.textChanged.connect(self._auto_load_inner)

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _auto_load_outer(self):
        path = self.outer.path()
        if path and Path(path).is_file():
            self._read_outer(path, report=False)

    def _auto_load_inner(self):
        path = self.inner.path()
        if path and Path(path).is_file():
            self._read_inner(path, report=False)

    def _read_outer(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("表图片载入失败：%s" % exc, C.danger)
            return
        self._outer = image
        self.outer_preview.set_array(image)
        if report:
            self._say("表图片已载入（%d×%d）" % (image.shape[1], image.shape[0]), C.success)

    def _read_inner(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("里图片载入失败：%s" % exc, C.danger)
            return
        self._inner = image
        self.inner_preview.set_array(image)
        if report:
            self._say("里图片已载入（%d×%d）" % (image.shape[1], image.shape[0]), C.success)

    def _set_busy(self, busy):
        self.generate_button.setEnabled(not busy)
        self.generate_button.setText("生成中…" if busy else "生成预览")
        self.save_button.setEnabled(not busy and self._result is not None)

    def _generate(self):
        if self._outer is None:
            self._say("请先选择表图片", C.danger)
            return
        if self._inner is None:
            self._say("请先选择里图片", C.danger)
            return
        outer_bg = tuple(spin.value() for spin in self.outer_spins)
        inner_bg = tuple(spin.value() for spin in self.inner_spins)
        self._set_busy(True)
        self._say("正在解透明通道方程并合成…")

        def work():
            return imaging.compose_two_faces(self._outer, self._inner, outer_bg, inner_bg)

        run_async(self, work, self._on_generated)

    def _on_generated(self, image, error):
        self._set_busy(False)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._result = image
        outer_bg = tuple(spin.value() for spin in self.outer_spins)
        inner_bg = tuple(spin.value() for spin in self.inner_spins)
        self.outer_look.set_array(imaging.render_on_background(image, outer_bg))
        self.inner_look.set_array(imaging.render_on_background(image, inner_bg))
        self.save_button.setEnabled(True)
        self._say("生成成功：%d×%d，表图背景 RGB%s，里图背景 RGB%s"
                  % (image.shape[1], image.shape[0], outer_bg, inner_bg), C.success)

    def _save(self):
        if self._result is None:
            self._say("请先生成预览", C.danger)
            return
        source = Path(self.outer.path())
        folder = source.parent
        if self.save_dir.currentIndex() == 1:
            folder = Path(self.inner.path()).parent
        inner_bg = tuple(spin.value() for spin in self.inner_spins)
        output = folder / ("%s_ego_show_on_rgb_%d_%d_%d.png"
                           % ((source.stem,) + inner_bg))
        try:
            imaging.write_image(output, self._result)
        except Exception as exc:        # noqa: BLE001 - 写盘失败统一提示
            self._say("保存失败：%s" % exc, C.danger)
            return
        self._say("已保存：%s" % output, C.success)

    def _reset(self):
        self.outer.set_path("")
        self.inner.set_path("")
        self._outer = None
        self._inner = None
        self._result = None
        self.outer_preview.clear_image()
        self.inner_preview.clear_image()
        self.outer_look.clear_image()
        self.inner_look.clear_image()
        for spin, value in zip(self.outer_spins, (255, 255, 255)):
            spin.setValue(value)
        for spin, value in zip(self.inner_spins, (0, 0, 0)):
            spin.setValue(value)
        self.save_button.setEnabled(False)
        self._say("等待开始")
