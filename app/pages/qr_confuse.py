# -*- coding: utf-8 -*-
"""二维码逆透视变换页：框选二维码，设定眼睛位置，生成只有特定角度能扫的图。"""
from pathlib import Path

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import imaging
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    ImagePreview, PickImageView, PathField, hint, make_button, slider_row,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class QrConfusePage(PageBase):
    def __init__(self):
        super().__init__(
            "二维码 · 逆透视变换",
            "把二维码做一次反向透视：正面看是一团畸变，站在设定好的观察点才扫得出来。")
        self._qr = None
        self._crop = None
        self._result = None

        select = self.add_card("① 载入二维码并框选本体")
        self.qr = PathField("二维码图片", file_filter=IMAGE_FILTER)
        select.add(self.qr)

        self.view = PickImageView(360)
        self.view.regionPicked.connect(self._on_region)
        self.view.pointPicked.connect(self._on_point)
        select.add(self.view)

        self.selection = QLabel("未框选，默认使用整张二维码图片")
        self.selection.setWordWrap(True)
        select.add(self.selection)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.load_button = make_button("载入图片", "primary", self._load)
        actions.addWidget(self.load_button)
        actions.addWidget(make_button("清除框选", "ghost", self._clear_region))
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        holder = QWidget()
        holder.setLayout(actions)
        select.add(holder)
        select.add(hint("在图片上拖出一个框，只对框里的二维码做变换；不框就用整张图。"
                        "框选坐标按缩放到 900 像素后的图片计算。"))

        tune = self.add_card("② 调节观察点并生成")
        self.height_row, self.height_slider = slider_row("眼睛高度（cm）", 10, 100, 35)
        tune.add(self.height_row)
        self.distance_row, self.distance_slider = slider_row("水平距离（cm）", 0, 100, 70)
        tune.add(self.distance_row)

        options = QHBoxLayout()
        options.setSpacing(SPACE["sm"])
        options.addWidget(self._label("眼睛在图片的"))
        self.location = QComboBox()
        self.location.addItems(["上方", "下方", "左侧", "右侧"])
        options.addWidget(self.location)
        options.addWidget(self._label("背景颜色"))
        self.background = QComboBox()
        self.background.addItems(["黑色", "白色"])
        options.addWidget(self.background)
        options.addStretch(1)
        options_holder = QWidget()
        options_holder.setLayout(options)
        tune.add(options_holder)

        self.preview = ImagePreview(300, "生成后在这里预览")
        tune.add(self.preview)

        self.true_width = QLabel("当前图像所属观察点的真实水平距离：—")
        self.true_height = QLabel("当前图像所属观察点的真实高度：—")
        self.angle = QLabel("当前图像所属观察点的倾斜角度：—")
        for label in (self.true_width, self.true_height, self.angle):
            tune.add(label)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成预览", "primary", self._generate)
        actions_row.addWidget(self.generate_button)
        self.save_button = make_button("保存结果", "ghost", self._save)
        self.save_button.setEnabled(False)
        actions_row.addWidget(self.save_button)
        actions_row.addWidget(make_button("重置", "ghost", self._reset))
        actions_row.addStretch(1)
        actions_holder = QWidget()
        actions_holder.setLayout(actions_row)
        tune.add(actions_holder)

        self.message = QLabel("等待开始")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: %s;" % C.text_muted)
        tune.add(self.message)
        tune.add(hint("保存文件名：<二维码名>_<方向>_angle_<角度>degree.<原后缀>，存在二维码图片所在文件夹。"
                      "jpg 有损，建议用 png 二维码。"))

        self.qr.edit.textChanged.connect(self._auto_load)

    @staticmethod
    def _label(text):
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _auto_load(self):
        path = self.qr.path()
        if path and Path(path).is_file():
            self._read(path, report=False)

    def _load(self):
        path = self.qr.path()
        if not path:
            self._say("请先选择二维码图片", C.danger)
            return
        self._read(path, report=True)

    def _read(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("载入失败：%s" % exc, C.danger)
            return
        self._qr = image
        self._crop = None
        self._result = None
        self.view.set_array(image)
        self.preview.clear_image()
        self.selection.setText("未框选，默认使用整张二维码图片（%d×%d）"
                               % (image.shape[1], image.shape[0]))
        if report:
            self._say("已载入；在图片上拖拽框选二维码本体，或直接生成", C.success)

    def _on_region(self, x, y, width, height):
        self._crop = (x, y, width, height)
        self.view.set_region(x, y, width, height)
        self.selection.setText("已框选：x=%d y=%d，宽 %d 高 %d" % (x, y, width, height))
        self._say("框选已记录，可以生成预览了")

    def _on_point(self, x, y, button):
        self._say("取点 (%d, %d)；要框选二维码本体请按住左键拖拽" % (x, y))

    def _clear_region(self):
        self._crop = None
        self.view.clear_marks()
        self.selection.setText("未框选，默认使用整张二维码图片")
        self._say("已清除框选")

    def _crop_image(self):
        if self._qr is None:
            raise ValueError("请先载入二维码图片")
        if self._crop is None:
            return self._qr
        x, y, width, height = self._crop
        part = self._qr[y:y + height, x:x + width]
        if part.size == 0:
            raise ValueError("框选区域是空的，请重新框选")
        return part.copy()

    def _set_busy(self, busy):
        self.load_button.setEnabled(not busy)
        self.generate_button.setEnabled(not busy)
        self.generate_button.setText("计算中…" if busy else "生成预览")
        self.save_button.setEnabled(not busy and self._result is not None)

    def _generate(self):
        try:
            part = self._crop_image()
        except ValueError as exc:
            self._say(str(exc), C.danger)
            return
        distance = self.distance_slider.value()
        height = self.height_slider.value()
        location = self.location.currentText()
        white = self.background.currentText() == "白色"
        self._set_busy(True)
        self._say("正在计算透视矩阵并重采样…")

        def work():
            return imaging.inverse_perspective(part, distance, height, location, white)

        run_async(self, work, self._on_generated)

    def _on_generated(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._result = result
        self.preview.set_array(result.image)
        self.save_button.setEnabled(True)
        self.true_width.setText("当前图像所属观察点的真实水平距离：%d cm" % result.true_width)
        self.true_height.setText("当前图像所属观察点的真实高度：%d cm" % result.true_height)
        self.angle.setText("当前图像所属观察点的倾斜角度：%d 度" % result.angle)
        self._say("生成成功：%d×%d，倾斜 %d 度"
                  % (result.image.shape[1], result.image.shape[0], result.angle), C.success)

    def _save(self):
        if self._result is None:
            self._say("请先生成预览", C.danger)
            return
        source = Path(self.qr.path())
        output = source.with_name("%s_%s_angle_%ddegree%s"
                                  % (source.stem, self._result.direction,
                                     self._result.angle, source.suffix))
        try:
            imaging.write_image(output, self._result.image)
        except Exception as exc:        # noqa: BLE001 - 写盘失败统一提示
            self._say("保存失败：%s" % exc, C.danger)
            return
        self._say("已保存：%s" % output, C.success)

    def _reset(self):
        self.qr.set_path("")
        self._qr = None
        self._crop = None
        self._result = None
        self.view.clear_image()
        self.preview.clear_image()
        self.selection.setText("未框选，默认使用整张二维码图片")
        self.true_width.setText("当前图像所属观察点的真实水平距离：—")
        self.true_height.setText("当前图像所属观察点的真实高度：—")
        self.angle.setText("当前图像所属观察点的倾斜角度：—")
        self.save_button.setEnabled(False)
        self._say("等待开始")
