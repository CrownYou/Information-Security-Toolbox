# -*- coding: utf-8 -*-
"""光棱坦克（亮度）页：两张图按奇偶行列交错，调整亮度、曝光度切换显示。"""
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QRadioButton, QWidget,
)

from app.core import imaging
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, ImagePreview, PathField, form_row, hint, make_button

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class BrightnessPage(PageBase):
    def __init__(self):
        super().__init__(
            "光棱坦克（亮度）",
            "把两张图按奇偶行列交错合并：正常亮度看到表图，调高或调低亮度、曝光度后里图浮出来。")
        self._outer = None
        self._inner = None
        self._result = None

        left = Card("① 表图片（正常亮度下显示）")
        right = Card("② 里图片（调整亮度后显示）")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.outer = PathField("表图片", file_filter=IMAGE_FILTER)
        left.add(self.outer)
        self.outer_preview = ImagePreview(180, "表图片预览")
        left.add(self.outer_preview)

        self.inner = PathField("里图片", file_filter=IMAGE_FILTER)
        right.add(self.inner)
        self.inner_preview = ImagePreview(180, "里图片预览")
        right.add(self.inner_preview)

        card = self.add_card("③ 调整方式与结果")
        mode_row = QHBoxLayout()
        mode_row.setSpacing(SPACE["sm"])
        mode_label = QLabel("如何调整亮度、曝光度才能显示里图片")
        mode_label.setObjectName("SectionLabel")
        mode_row.addWidget(mode_label)
        self.improve_radio = QRadioButton("提高亮度、曝光度（效果更好）")
        self.improve_radio.setChecked(True)
        self.reduce_radio = QRadioButton("降低亮度、曝光度")
        mode_row.addWidget(self.improve_radio)
        mode_row.addWidget(self.reduce_radio)
        mode_row.addStretch(1)
        mode_holder = QWidget()
        mode_holder.setLayout(mode_row)
        card.add(mode_holder)

        strength_row = QHBoxLayout()
        strength_row.setSpacing(SPACE["sm"])
        strength_label = QLabel("隐藏效果")
        strength_label.setObjectName("SectionLabel")
        strength_row.addWidget(strength_label)
        self.strength_radios = []
        for name, checked in (("强", True), ("中", False), ("弱", False)):
            radio = QRadioButton(name)
            radio.setChecked(checked)
            self.strength_radios.append((name, radio))
            strength_row.addWidget(radio)
        strength_row.addStretch(1)
        strength_holder = QWidget()
        strength_holder.setLayout(strength_row)
        card.add(strength_holder)
        card.add(hint("隐藏效果强会降低解读效果：条纹更明显，但里图也更清楚。"))

        self.save_dir = QComboBox()
        self.save_dir.addItems(["表图片所在文件夹", "里图片所在文件夹"])
        card.add(form_row("结果保存到", self.save_dir))

        self.preview = ImagePreview(260, "结果预览")
        card.add(self.preview)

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
        card.add(hint("输出是最原始尺寸的 PNG：<表图名>_ego_show_on_improved_brightness.png"
                      " 或 ..._reduced_brightness.png。横向条纹是正常现象，缩小看图时最明显。"))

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
            image = imaging.read_image(path)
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
            image = imaging.read_image(path)
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("里图片载入失败：%s" % exc, C.danger)
            return
        self._inner = image
        self.inner_preview.set_array(image)
        if report:
            self._say("里图片已载入（%d×%d）" % (image.shape[1], image.shape[0]), C.success)

    def _mode(self):
        return "improve" if self.improve_radio.isChecked() else "reduce"

    def _strength(self):
        for name, radio in self.strength_radios:
            if radio.isChecked():
                return name
        return "强"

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
        mode = self._mode()
        strength = self._strength()
        self._set_busy(True)
        self._say("正在按奇偶行列合并两张图…")

        def work():
            return imaging.compose_brightness(self._outer, self._inner, mode, strength)

        run_async(self, work, self._on_generated)

    def _on_generated(self, image, error):
        self._set_busy(False)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._result = image
        self.preview.set_array(image)
        self.save_button.setEnabled(True)
        self._say("生成成功：%d×%d，隐藏效果%s"
                  % (image.shape[1], image.shape[0], self._strength()), C.success)

    def _save(self):
        if self._result is None:
            self._say("请先生成预览", C.danger)
            return
        source = Path(self.outer.path())
        folder = source.parent
        if self.save_dir.currentIndex() == 1:
            folder = Path(self.inner.path()).parent
        output = folder / ("%s_ego_show_on_%sd_brightness.png" % (source.stem, self._mode()))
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
        self.preview.clear_image()
        self.improve_radio.setChecked(True)
        for name, radio in self.strength_radios:
            radio.setChecked(name == "强")
        self.save_button.setEnabled(False)
        self._say("等待开始")
