# -*- coding: utf-8 -*-
"""二维码透明通道隐藏页：用 alpha 通道把二维码藏进载体，指定背景下几乎看不见。"""
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QSpinBox, QWidget,
)

from app.core import imaging
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import (
    ImagePreview, PickImageView, PathField, form_row, hint, make_button, slider_row,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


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


class QrInvisiblePage(PageBase):
    def __init__(self):
        super().__init__(
            "二维码 · 透明通道隐藏",
            "用 PNG 的 alpha 通道把二维码藏进载体：在指定背景下几乎看不见，换成能显出它的背景就能扫。")
        self._qr = None
        self._crop = None
        self._carrier = None
        self._center = None
        self._result = None

        qr_card = self.add_card("① 载入二维码并框选本体")
        self.qr = PathField("二维码图片", file_filter=IMAGE_FILTER)
        qr_card.add(self.qr)
        self.qr_view = PickImageView(300)
        self.qr_view.regionPicked.connect(self._on_region)
        self.qr_view.pointPicked.connect(self._on_qr_point)
        qr_card.add(self.qr_view)
        self.selection = QLabel("未框选，默认使用整张二维码图片")
        self.selection.setWordWrap(True)
        qr_card.add(self.selection)

        qr_actions = QHBoxLayout()
        qr_actions.setSpacing(SPACE["sm"])
        qr_actions.addWidget(make_button("载入二维码", "primary", self._load_qr))
        qr_actions.addWidget(make_button("清除框选", "ghost", self._clear_region))
        qr_actions.addStretch(1)
        qr_holder = QWidget()
        qr_holder.setLayout(qr_actions)
        qr_card.add(qr_holder)

        carrier_card = self.add_card("② 载入载体并设置二维码中心")
        self.carrier = PathField("载体图片（PNG 才能保住透明通道）", file_filter=IMAGE_FILTER)
        carrier_card.add(self.carrier)
        self.carrier_view = PickImageView(300, "载入载体后，在图上单击设置二维码中心")
        self.carrier_view.pointPicked.connect(self._on_carrier_point)
        carrier_card.add(self.carrier_view)
        self.center_label = QLabel("二维码中心点：载入载体后默认放在图片中心")
        self.center_label.setWordWrap(True)
        carrier_card.add(self.center_label)

        options_card = self.add_card("③ 透明通道参数与结果")
        self.scale_row, self.scale_slider = slider_row("二维码缩放程度", 5, 300, 50, suffix="%")
        options_card.add(self.scale_row)

        background_row = QHBoxLayout()
        background_row.setSpacing(SPACE["sm"])
        background_label = QLabel("在何种背景下能正确隐藏")
        background_label.setObjectName("SectionLabel")
        self.background = QComboBox()
        self.background.addItems(["白色", "黑色", "其他"])
        background_row.addWidget(background_label)
        background_row.addWidget(self.background)
        background_row.addStretch(1)
        background_holder = QWidget()
        background_holder.setLayout(background_row)
        options_card.add(background_holder)

        self.rgb_holder, self.rgb_spins = _rgb_row(255, 255, 255)
        options_card.add(self.rgb_holder)

        self.transparency_row, self.transparency_slider = slider_row(
            "二维码透明度", 40, 60, 60, suffix="%")
        options_card.add(self.transparency_row)

        self.save_dir = QComboBox()
        self.save_dir.addItems(["载体图片所在文件夹", "二维码图片所在文件夹"])
        options_card.add(form_row("结果保存到", self.save_dir))

        self.preview = ImagePreview(250, "生成后在这里预览")
        options_card.add(self.preview)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.generate_button = make_button("生成预览", "primary", self._generate)
        actions.addWidget(self.generate_button)
        self.save_button = make_button("保存结果", "ghost", self._save)
        self.save_button.setEnabled(False)
        actions.addWidget(self.save_button)
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        actions_holder = QWidget()
        actions_holder.setLayout(actions)
        options_card.add(actions_holder)

        self.message = QLabel("等待开始")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: %s;" % C.text_muted)
        options_card.add(self.message)
        options_card.add(hint("透明度越高越不明显，但越难扫描；白色背景默认 60%、黑色 40%、其他 50%。"
                              "结果固定存成 PNG：<载体名>_invisible_qr_on_<背景>_background.png。"))

        self.qr.edit.textChanged.connect(self._auto_load_qr)
        self.carrier.edit.textChanged.connect(self._auto_load_carrier)
        self.background.currentTextChanged.connect(self._on_background_changed)
        self._on_background_changed(self.background.currentText())

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _on_background_changed(self, text):
        if text == "白色":
            self.transparency_slider.setValue(60)
        elif text == "黑色":
            self.transparency_slider.setValue(40)
        else:
            self.transparency_slider.setValue(50)
        for spin in self.rgb_spins:
            spin.setEnabled(text == "其他")

    def _auto_load_qr(self):
        path = self.qr.path()
        if path and Path(path).is_file():
            self._read_qr(path, report=False)

    def _auto_load_carrier(self):
        path = self.carrier.path()
        if path and Path(path).is_file():
            self._read_carrier(path, report=False)

    def _load_qr(self):
        path = self.qr.path()
        if not path:
            self._say("请先选择二维码图片", C.danger)
            return
        self._read_qr(path, report=True)

    def _read_qr(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("二维码载入失败：%s" % exc, C.danger)
            return
        self._qr = image
        self._crop = None
        self.qr_view.set_array(image)
        self.selection.setText("未框选，默认使用整张二维码图片（%d×%d）"
                               % (image.shape[1], image.shape[0]))
        if report:
            self._say("二维码已载入；拖拽框选二维码本体，或用整张图", C.success)

    def _read_carrier(self, path, report=True):
        try:
            image = imaging.resize_pic(imaging.read_image(path, keep_alpha=True))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("载体图载入失败：%s" % exc, C.danger)
            return
        self._carrier = image
        self._center = (image.shape[1] // 2, image.shape[0] // 2)
        self.carrier_view.set_array(image)
        self.carrier_view.set_point(*self._center)
        self._show_center()
        if report:
            self._say("载体图已载入（%d×%d）" % (image.shape[1], image.shape[0]), C.success)

    def _on_region(self, x, y, width, height):
        self._crop = (x, y, width, height)
        self.qr_view.set_region(x, y, width, height)
        self.selection.setText("已框选：x=%d y=%d，宽 %d 高 %d" % (x, y, width, height))
        self._say("框选已记录，可以生成预览了")

    def _on_qr_point(self, x, y, button):
        self._say("取点 (%d, %d)；要框选二维码本体请按住左键拖拽" % (x, y))

    def _on_carrier_point(self, x, y, button):
        if self._carrier is None:
            return
        self._center = (x, y)
        self.carrier_view.set_point(x, y)
        self._show_center()

    def _show_center(self):
        if self._carrier is None or self._center is None:
            self.center_label.setText("二维码中心点：载入载体后默认放在图片中心")
            return
        self.center_label.setText("二维码中心点：(%d, %d)，载体 %d×%d"
                                  % (self._center[0], self._center[1],
                                     self._carrier.shape[1], self._carrier.shape[0]))

    def _clear_region(self):
        self._crop = None
        self.qr_view.clear_marks()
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
        self.generate_button.setEnabled(not busy)
        self.generate_button.setText("生成中…" if busy else "生成预览")
        self.save_button.setEnabled(not busy and self._result is not None)

    def _generate(self):
        try:
            part = self._crop_image()
        except ValueError as exc:
            self._say(str(exc), C.danger)
            return
        if self._carrier is None:
            self._say("请先选择载体图片", C.danger)
            return
        center_x, center_y = self._center or (self._carrier.shape[1] // 2,
                                              self._carrier.shape[0] // 2)
        rgb = tuple(spin.value() for spin in self.rgb_spins)
        background = self.background.currentText()
        scale = self.scale_slider.value() / 100.0
        transparency = self.transparency_slider.value()
        self._set_busy(True)
        self._say("正在计算透明通道并合成…")

        def work():
            return imaging.compose_invisible_qr(part, self._carrier, center_x, center_y,
                                                scale, background, rgb, transparency)

        run_async(self, work, self._on_generated)

    def _on_generated(self, image, error):
        self._set_busy(False)
        if error is not None:
            self._say("生成失败：%s" % error, C.danger)
            return
        self._result = image
        self.preview.set_array(image)
        self.save_button.setEnabled(True)
        self._say("生成成功：%d×%d，%s背景，透明度 %d%%"
                  % (image.shape[1], image.shape[0], self.background.currentText(),
                     self.transparency_slider.value()), C.success)

    def _save(self):
        if self._result is None:
            self._say("请先生成预览", C.danger)
            return
        source = Path(self.carrier.path())
        folder = Path(self.qr.path()).parent if self.save_dir.currentIndex() == 1 else source.parent
        background = self.background.currentText()
        if background == "白色":
            token = "white"
        elif background == "黑色":
            token = "black"
        else:
            token = "rgb_%d_%d_%d" % tuple(spin.value() for spin in self.rgb_spins)
        output = folder / ("%s_invisible_qr_on_%s_background.png" % (source.stem, token))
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
        self._crop = None
        self._carrier = None
        self._center = None
        self._result = None
        self.qr_view.clear_image()
        self.carrier_view.clear_image()
        self.preview.clear_image()
        self.selection.setText("未框选，默认使用整张二维码图片")
        self.center_label.setText("二维码中心点：载入载体后默认放在图片中心")
        self.save_button.setEnabled(False)
        self._say("等待开始")
