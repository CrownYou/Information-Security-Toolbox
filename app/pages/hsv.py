# -*- coding: utf-8 -*-
"""像素 HSV 取值页：左键采集、右键排除，实时给出 HSV 范围与是否重合。"""
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from app.core import imaging
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import (
    PickImageView, PathField, copy_with_toast, hint, make_button,
)

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class HsvPage(PageBase):
    def __init__(self):
        super().__init__(
            "像素 HSV 取值",
            "在图片上左键点击采集、右键点击排除，记录 OpenCV 8 位 HSV 的范围（H、S、V 都是 0~255）。")
        self._image = None
        self._collected = imaging.HsvRange()
        self._discarded = imaging.HsvRange()

        card = self.add_card("① 载入图片并取色")
        self.image = PathField("图片", file_filter=IMAGE_FILTER)
        card.add(self.image)

        self.view = PickImageView(400)
        self.view.pointPicked.connect(self._on_point)
        card.add(self.view)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.load_button = make_button("载入图片", "primary", self._load)
        actions.addWidget(self.load_button)
        actions.addWidget(make_button("清空标记", "ghost", self._clear_marks))
        actions.addWidget(make_button("重置", "ghost", self._reset))
        actions.addStretch(1)
        holder = QWidget()
        holder.setLayout(actions)
        card.add(holder)

        self.message = QLabel("等待载入图片")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: %s;" % C.text_muted)
        card.add(self.message)
        card.add(hint("图片只在最长边超过 900 像素时缩小，小图保持原样，取到的 HSV 和坐标就是原图上的。"
                      "十字线是最近一次采样点，只认单击。"))

        record = self.add_card("② 取色记录")
        self.current = QLabel("当前像素点：—")
        self.collected_label = QLabel("采集到的像素点的 HSV 范围：—")
        self.discarded_label = QLabel("排除掉的像素点的 HSV 范围：—")
        self.relation_label = QLabel("采集与排除的区间是否重合：—")
        for label in (self.current, self.collected_label, self.discarded_label, self.relation_label):
            label.setWordWrap(True)
            record.add(label)

        record_actions = QHBoxLayout()
        record_actions.setSpacing(SPACE["sm"])
        record_actions.addWidget(make_button("清空当前记录", "ghost", self._clear_ranges))
        record_actions.addWidget(make_button("复制采集的区间", "ghost", self._copy_range))
        record_actions.addStretch(1)
        record_holder = QWidget()
        record_holder.setLayout(record_actions)
        record.add(record_holder)
        record.add(hint("范围格式是 H,S,V~H,S,V，可以直接粘到「视频 Logo 振动法」的 HSV 阈值里。"))

        self.image.edit.textChanged.connect(self._auto_load)

    def _say(self, text, color=None):
        self.message.setText(text)
        self.message.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _auto_load(self):
        path = self.image.path()
        if path and Path(path).is_file():
            self._read(path, report=False)

    def _load(self):
        path = self.image.path()
        if not path:
            self._say("请先选择图片", C.danger)
            return
        self._read(path, report=True)

    def _read(self, path, report=True):
        try:
            image = imaging.fit_picture(imaging.read_image(path))
        except Exception as exc:        # noqa: BLE001 - 读图失败统一提示
            if report:
                self._say("载入失败：%s" % exc, C.danger)
            return
        self._image = image
        self.view.set_array(image)
        self._clear_ranges()
        if report:
            self._say("已载入 %s（%d×%d）：左键采集、右键排除"
                      % (Path(path).name, image.shape[1], image.shape[0]), C.success)

    def _on_point(self, x, y, button):
        if self._image is None:
            self._say("请先载入图片", C.danger)
            return
        try:
            h, s, v = imaging.sample_hsv(self._image, x, y)
        except ValueError as exc:
            self._say(str(exc), C.danger)
            return
        self.current.setText("当前像素点 (%d, %d)：H=%d  S=%d  V=%d" % (x, y, h, s, v))
        (self._collected if button == "left" else self._discarded).add(h, s, v)
        self._refresh()

    def _refresh(self):
        self.collected_label.setText(
            "采集到的像素点的 HSV 范围：%s" % (self._collected.text() or "—"))
        self.discarded_label.setText(
            "排除掉的像素点的 HSV 范围：%s" % (self._discarded.text() or "—"))
        self.relation_label.setText(
            "采集与排除的区间是否重合：%s"
            % (imaging.hsv_relation_text(self._collected, self._discarded) or "—"))

    def _clear_ranges(self):
        self._collected.clear()
        self._discarded.clear()
        self.current.setText("当前像素点：—")
        self._refresh()

    def _clear_marks(self):
        self.view.clear_marks()
        self._say("已清空标记，记录仍然保留", C.text_muted)

    def _copy_range(self):
        text = self._collected.text()
        if not text:
            self._say("还没有采集到像素点", C.danger)
            return
        copy_with_toast(self, text)
        self._say("采集的区间已复制：%s" % text, C.success)

    def _reset(self):
        self.image.set_path("")
        self._image = None
        self.view.clear_image()
        self._clear_ranges()
        self._say("等待载入图片")
