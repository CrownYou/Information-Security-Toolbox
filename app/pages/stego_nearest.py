# -*- coding: utf-8 -*-
"""最近邻插值图像隐写页：小图藏进大图的像素格子里，按尺寸密码缩回去就能看到。"""
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QWidget

from app.core import stego
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, ImagePreview, PathField, copy_with_toast, hint, make_button

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"


class StegoNearestPage(PageBase):
    def __init__(self):
        super().__init__(
            "最近邻插值图像隐写",
            "把小图逐像素塞进大图的格子中心，肉眼看到的是大图；按尺寸密码把大图缩小，小图就显现出来。")

        left = Card("① 隐藏一张图")
        right = Card("② 提取隐藏图")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.secret = PathField("要隐藏的图片（小图）", file_filter=IMAGE_FILTER)
        self.carrier = PathField("载体图片（大图）", file_filter=IMAGE_FILTER)
        left.add(self.secret)
        left.add(self.carrier)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(SPACE["sm"])
        self.secret_preview = ImagePreview(150, "小图预览")
        self.carrier_preview = ImagePreview(150, "载体 / 结果预览")
        preview_row.addWidget(self.secret_preview, 1)
        preview_row.addWidget(self.carrier_preview, 1)
        preview_holder = QWidget()
        preview_holder.setLayout(preview_row)
        left.add(preview_holder)

        self.auto = QCheckBox("自动微调载体尺寸（推荐）")
        self.auto.setChecked(True)
        left.add(self.auto)

        password_row = QHBoxLayout()
        password_row.setSpacing(SPACE["sm"])
        password_label = QLabel("恢复密码")
        password_label.setObjectName("SectionLabel")
        password_row.addWidget(password_label)
        self.password = QLineEdit()
        self.password.setReadOnly(True)
        self.password.setPlaceholderText("隐藏成功后显示 宽*高")
        password_row.addWidget(self.password, 1)
        self.copy_button = make_button("复制", "ghost", self._copy_password)
        password_row.addWidget(self.copy_button)
        password_holder = QWidget()
        password_holder.setLayout(password_row)
        left.add(password_holder)

        hide_actions = QHBoxLayout()
        hide_actions.setSpacing(SPACE["sm"])
        self.hide_button = make_button("隐藏", "primary", self._hide)
        hide_actions.addWidget(self.hide_button)
        hide_actions.addWidget(make_button("重置", "ghost", self._reset_hide))
        hide_actions.addStretch(1)
        hide_holder = QWidget()
        hide_holder.setLayout(hide_actions)
        left.add(hide_holder)

        self.hide_message = QLabel("等待开始")
        self.hide_message.setWordWrap(True)
        self.hide_message.setStyleSheet("color: %s;" % C.text_muted)
        left.add(self.hide_message)
        left.add(hint("自动微调会把载体调整到小图的整数倍（至少 3 倍），减少缩回时的失真。"
                      "输出格式沿用载体后缀，jpg 有损，建议用 png。"))
        left.body.addStretch(1)

        self.hidden = PathField("带隐藏图的载体图", file_filter=IMAGE_FILTER)
        right.add(self.hidden)

        password_input_row = QHBoxLayout()
        password_input_row.setSpacing(SPACE["sm"])
        input_label = QLabel("恢复密码")
        input_label.setObjectName("SectionLabel")
        password_input_row.addWidget(input_label)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("宽*高，例如 80*60")
        password_input_row.addWidget(self.password_input, 1)
        input_holder = QWidget()
        input_holder.setLayout(password_input_row)
        right.add(input_holder)

        self.reveal_preview = ImagePreview(210, "提取结果预览")
        right.add(self.reveal_preview)

        read_actions = QHBoxLayout()
        read_actions.setSpacing(SPACE["sm"])
        self.extract_button = make_button("提取", "primary", self._extract)
        read_actions.addWidget(self.extract_button)
        read_actions.addWidget(make_button("重置", "ghost", self._reset_extract))
        read_actions.addStretch(1)
        read_holder = QWidget()
        read_holder.setLayout(read_actions)
        right.add(read_holder)

        self.extract_message = QLabel("等待开始")
        self.extract_message.setWordWrap(True)
        self.extract_message.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.extract_message)
        right.add(hint("密码就是隐藏成功后显示的「宽*高」。提取会把载体按这个尺寸线性缩小。"))
        right.body.addStretch(1)

        self.secret.edit.textChanged.connect(self._show_secret)
        self.carrier.edit.textChanged.connect(self._show_carrier)
        self.hidden.edit.textChanged.connect(self._check_hidden)

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _show_secret(self):
        path = self.secret.path()
        if path and Path(path).is_file():
            self.secret_preview.set_image(path)
        else:
            self.secret_preview.clear_image()

    def _show_carrier(self):
        path = self.carrier.path()
        if path and Path(path).is_file():
            self.carrier_preview.set_image(path)
        else:
            self.carrier_preview.clear_image()

    def _check_hidden(self):
        path = self.hidden.path()
        if path and Path(path).is_file():
            self._say(self.extract_message, "已选择：%s" % Path(path).name)
        else:
            self._say(self.extract_message, "等待开始")

    def _set_busy(self, busy, active=None):
        self.hide_button.setEnabled(not busy)
        self.extract_button.setEnabled(not busy)
        self.hide_button.setText("隐藏中…" if busy and active == "hide" else "隐藏")
        self.extract_button.setText("提取中…" if busy and active == "extract" else "提取")

    def _hide(self):
        secret = self.secret.path()
        carrier = self.carrier.path()
        if not secret:
            self._say(self.hide_message, "请先选择要隐藏的小图", C.danger)
            return
        if not carrier:
            self._say(self.hide_message, "请先选择载体大图", C.danger)
            return
        auto = self.auto.isChecked()
        self._set_busy(True, "hide")
        self._say(self.hide_message, "正在逐像素写入…")

        def work():
            return stego.embed_nearest(secret, carrier, auto_resize=auto)

        run_async(self, work, self._on_hidden)

    def _on_hidden(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.hide_message, "隐藏失败：%s" % error, C.danger)
            return
        password = stego.nearest_password(*result.secret_size)
        self.password.setText(password)
        self.carrier_preview.set_image(result.output)
        self._say(self.hide_message,
                  "隐藏成功：%s；恢复密码 %s" % (result.output.name, password), C.success)

    def _extract(self):
        image = self.hidden.path()
        if not image:
            self._say(self.extract_message, "请先选择带隐藏图的载体图", C.danger)
            return
        try:
            width, height = stego.parse_nearest_password(self.password_input.text())
        except ValueError as exc:
            self._say(self.extract_message, "提取失败：%s" % exc, C.danger)
            return
        self._set_busy(True, "extract")
        self._say(self.extract_message, "正在按 %d*%d 缩小…" % (width, height))

        def work():
            return stego.extract_nearest(image, width, height)

        run_async(self, work, self._on_extracted)

    def _on_extracted(self, output, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.extract_message, "提取失败：%s" % error, C.danger)
            return
        self.reveal_preview.set_image(output)
        self._say(self.extract_message, "提取成功：%s" % output.name, C.success)

    def _copy_password(self):
        copy_with_toast(self.password, self.password.text())

    def _reset_hide(self):
        self.secret.set_path("")
        self.carrier.set_path("")
        self.password.clear()
        self.secret_preview.clear_image()
        self.carrier_preview.clear_image()
        self._say(self.hide_message, "等待开始")

    def _reset_extract(self):
        self.hidden.set_path("")
        self.password_input.clear()
        self.reveal_preview.clear_image()
        self._say(self.extract_message, "等待开始")
