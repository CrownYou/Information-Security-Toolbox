# -*- coding: utf-8 -*-
"""二维码藏进载体图页：按最小对比度把二维码融进背景，人眼几乎看不出。"""
from pathlib import Path

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import imaging
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    Card, ImagePreview, PickImageView, PathField, form_row, hint, make_button, slider_row,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class QrHidePage(PageBase):
    def __init__(self):
        super().__init__(
            "二维码 · 藏进载体图",
            "按最小对比度把二维码融进载体图：远看是背景图，凑近或截图放大才能扫出来。")
        self._qr = None
        self._carrier = None
        self._center = None
        self._result = None

        left = Card("① 选择二维码与载体")
        right = Card("② 参数与结果")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.qr = PathField("二维码图片", file_filter=IMAGE_FILTER)
        left.add(self.qr)
        self.qr_preview = ImagePreview(130, "二维码预览")
        left.add(self.qr_preview)

        self.carrier = PathField("载体图片", file_filter=IMAGE_FILTER)
        left.add(self.carrier)
        self.view = PickImageView(280, "载入载体后，在图上单击设置二维码中心")
        self.view.pointPicked.connect(self._on_point)
        left.add(self.view)
        self.center_label = QLabel("二维码中心点：载入载体后默认放在图片中心")
        self.center_label.setWordWrap(True)
        left.add(self.center_label)

        left_actions = QHBoxLayout()
        left_actions.setSpacing(SPACE["sm"])
        left_actions.addWidget(make_button("重置", "ghost", self._reset))
        left_actions.addStretch(1)
        left_holder = QWidget()
        left_holder.setLayout(left_actions)
        left.add(left_holder)

        self.scale_row, self.scale_slider = slider_row("二维码缩放程度", 5, 300, 50, suffix="%")
        right.add(self.scale_row)

        self.contrast_row, self.contrast_slider = slider_row("最小对比度", 0, 100, 5, suffix="%")
        right.add(self.contrast_row)

        self.save_dir = QComboBox()
        self.save_dir.addItems(["载体图片所在文件夹", "二维码图片所在文件夹"])
        right.add(form_row("结果保存到", self.save_dir))

        self.preview = ImagePreview(250, "生成后在这里预览")
        right.add(self.preview)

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
        right.add(holder)

        self.message = QLabel("等待开始")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.message)
        right.add(hint("对比度越大二维码越清楚、越容易被看出来，默认 5%。"
                       "保存为 PNG：<载体名>_with_hidden_qr.png；jpg 会破坏刚加进去的细节。"))
        right.body.addStretch(1)

        self.qr.edit.textChanged.connect(self._auto_load_qr)
        self.carrier.edit.textChanged.connect(self._auto_load_carrier)

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _auto_load_qr(self):
        path = self.qr.path()
        if path and Path(path).is_file():
            self._read_qr(path, report=False)

    def _auto_load_carrier(self):
        path = self.carrier.path()
        if path and Path(path).is_file():
            self._read_carrier(path, report=False)

    def _read_qr(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("二维码载入失败：%s" % exc, C.danger)
            return
        self._qr = image
        self.qr_preview.set_array(image)
        if report:
            self._say("二维码已载入（%d×%d）" % (image.shape[1], image.shape[0]), C.success)

    def _read_carrier(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("载体图载入失败：%s" % exc, C.danger)
            return
        self._carrier = image
        self._center = (image.shape[1] // 2, image.shape[0] // 2)
        self.view.set_array(image)
        self.view.set_point(*self._center)
        self._show_center()
        if report:
            self._say("载体图已载入（%d×%d），单击图片可以重新设置二维码中心"
                      % (image.shape[1], image.shape[0]), C.success)

    def _on_point(self, x, y, button):
        if self._carrier is None:
            return
        self._center = (x, y)
        self.view.set_point(x, y)
        self._show_center()

    def _show_center(self):
        if self._carrier is None or self._center is None:
            self.center_label.setText("二维码中心点：载入载体后默认放在图片中心")
            return
        self.center_label.setText("二维码中心点：(%d, %d)，载体 %d×%d"
                                  % (self._center[0], self._center[1],
                                     self._carrier.shape[1], self._carrier.shape[0]))

    def _set_busy(self, busy):
        self.generate_button.setEnabled(not busy)
        self.generate_button.setText("生成中…" if busy else "生成预览")
        self.save_button.setEnabled(not busy and self._result is not None)

    def _generate(self):
        if self._qr is None:
            self._say("请先选择二维码图片", C.danger)
            return
        if self._carrier is None:
            self._say("请先选择载体图片", C.danger)
            return
        center_x, center_y = self._center or (self._carrier.shape[1] // 2,
                                              self._carrier.shape[0] // 2)
        scale = self.scale_slider.value() / 100.0
        contrast = self.contrast_slider.value() / 100.0
        self._set_busy(True)
        self._say("正在按对比度合并二维码与载体…")

        def work():
            return imaging.compose_hidden_qr(self._qr, self._carrier,
                                             center_x, center_y, scale, contrast)

        run_async(self, work, self._on_generated)

    def _on_generated(self, image, error):
        self._set_busy(False)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._result = image
        self.preview.set_array(image)
        self.save_button.setEnabled(True)
        self._say("生成成功：%d×%d，最小对比度 %d%%"
                  % (image.shape[1], image.shape[0], self.contrast_slider.value()), C.success)

    def _save(self):
        if self._result is None:
            self._say("请先生成预览", C.danger)
            return
        source = Path(self.carrier.path())
        if self.save_dir.currentIndex() == 1:
            folder = Path(self.qr.path()).parent
        else:
            folder = source.parent
        output = folder / ("%s_with_hidden_qr.png" % source.stem)
        try:
            imaging.write_image(output, self._result)
        except Exception as exc:        # noqa: BLE001 - 写盘失败统一提示
            self._say("保存失败：%s" % exc, C.danger)
            return
        self._say("已保存：%s" % output, C.success)

    def _reset(self):
        self.qr.set_path("")
        self.carrier.set_path("")
        self._qr = None
        self._carrier = None
        self._center = None
        self._result = None
        self.qr_preview.clear_image()
        self.view.clear_image()
        self.preview.clear_image()
        self.center_label.setText("二维码中心点：载入载体后默认放在图片中心")
        self.save_button.setEnabled(False)
        self._say("等待开始")
