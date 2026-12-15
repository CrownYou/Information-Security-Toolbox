# -*- coding: utf-8 -*-
"""图片隐藏 zip 压缩包页：把 zip 接在图片后面，也可以再原样提取回来。"""
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from app.core import stego
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, ImagePreview, PathField, hint, make_button

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;所有文件 (*.*)"
ZIP_FILTER = "ZIP 压缩包 (*.zip);;所有文件 (*.*)"


def _size_text(value):
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return ("%d %s" % (size, unit)) if unit == "B" else ("%.1f %s" % (size, unit))
        size /= 1024.0


class StegoZipPage(PageBase):
    def __init__(self):
        super().__init__(
            "图片隐藏 zip 压缩包",
            "把 zip 的字节原样接在图片后面。文件仍然能当图片打开，改后缀或直接解压就能拿到压缩包。")

        hide_card = Card("① 把 zip 藏进图片")
        self.image = PathField("载体图片", file_filter=IMAGE_FILTER)
        self.zip = PathField("要隐藏的 zip 压缩包", file_filter=ZIP_FILTER)
        self.out_dir = PathField("输出目录（留空保存到图片所在文件夹）", folder=True)
        hide_card.add(self.image)
        hide_card.add(self.zip)
        hide_card.add(self.out_dir)

        self.preview = ImagePreview(210)
        hide_card.add(self.preview)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.hide_button = make_button("隐藏 zip", "primary", self._hide)
        actions.addWidget(self.hide_button)
        actions.addWidget(make_button("重置", "ghost", self._reset_hide))
        actions.addStretch(1)
        holder = QWidget()
        holder.setLayout(actions)
        hide_card.add(holder)

        self.hide_message = QLabel("等待开始")
        self.hide_message.setWordWrap(True)
        self.hide_message.setStyleSheet("color: %s;" % C.text_muted)
        hide_card.add(self.hide_message)
        hide_card.add(hint("输出文件名：<原图名>_WithSecret.<原后缀>。图片和压缩包越大，写入越慢。"))

        read_card = Card("② 从图片里提取 zip")
        self.hidden = PathField("带隐藏 zip 的图片", file_filter=IMAGE_FILTER)
        self.extract_dir = PathField("输出目录（留空保存到图片所在文件夹）", folder=True)
        read_card.add(self.hidden)
        read_card.add(self.extract_dir)

        read_actions = QHBoxLayout()
        read_actions.setSpacing(SPACE["sm"])
        self.extract_button = make_button("提取 zip", "primary", self._extract)
        read_actions.addWidget(self.extract_button)
        read_actions.addWidget(make_button("重置", "ghost", self._reset_extract))
        read_actions.addStretch(1)
        read_holder = QWidget()
        read_holder.setLayout(read_actions)
        read_card.add(read_holder)

        self.extract_message = QLabel("等待开始")
        self.extract_message.setWordWrap(True)
        self.extract_message.setStyleSheet("color: %s;" % C.text_muted)
        read_card.add(self.extract_message)
        read_card.add(hint("提取按 zip 的中央目录偏移反推起点，得到的是原始压缩包字节。"))
        hide_card.body.addStretch(1)
        read_card.body.addStretch(1)
        self.add_columns(hide_card, read_card)

        self.image.edit.textChanged.connect(self._show_source)
        self.hidden.edit.textChanged.connect(self._check_hidden)

    def _show_source(self):
        path = self.image.path()
        if path and Path(path).is_file():
            self.preview.set_image(path)
        else:
            self.preview.clear_image()

    def _check_hidden(self):
        path = self.hidden.path()
        if path and Path(path).is_file():
            self._say(self.extract_message, "已选择：%s" % Path(path).name)
        else:
            self._say(self.extract_message, "等待开始")

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _set_busy(self, busy, active=None):
        self.hide_button.setEnabled(not busy)
        self.extract_button.setEnabled(not busy)
        self.hide_button.setText("写入中…" if busy and active == "hide" else "隐藏 zip")
        self.extract_button.setText("提取中…" if busy and active == "extract" else "提取 zip")

    def _hide(self):
        image = self.image.path()
        archive = self.zip.path()
        if not image:
            self._say(self.hide_message, "请先选择载体图片", C.danger)
            return
        if not archive:
            self._say(self.hide_message, "请先选择要隐藏的 zip 压缩包", C.danger)
            return
        out_dir = self.out_dir.path()
        self._set_busy(True, "hide")
        self._say(self.hide_message, "正在把压缩包接到图片后面…")

        def work():
            return stego.hide_zip(image, archive, out_dir or None)

        run_async(self, work, self._on_hidden)

    def _on_hidden(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.hide_message, "隐藏失败：%s" % error, C.danger)
            return
        self.preview.set_image(result.output)
        self._say(self.hide_message,
                  "隐藏成功：%s（图片 %s + 压缩包 %s）"
                  % (result.output.name, _size_text(result.image_bytes),
                     _size_text(result.zip_bytes)), C.success)

    def _extract(self):
        image = self.hidden.path()
        if not image:
            self._say(self.extract_message, "请先选择带隐藏 zip 的图片", C.danger)
            return
        out_dir = self.extract_dir.path()
        self._set_busy(True, "extract")
        self._say(self.extract_message, "正在定位并切出压缩包…")

        def work():
            output = None
            if out_dir:
                output = Path(out_dir) / ("%s_extracted.zip" % Path(image).stem)
            return stego.extract_zip(image, output)

        run_async(self, work, self._on_extracted)

    def _on_extracted(self, output, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.extract_message, "提取失败：%s" % error, C.danger)
            return
        self._say(self.extract_message,
                  "已提取：%s（%s）" % (output, _size_text(output.stat().st_size)), C.success)

    def _reset_hide(self):
        self.image.set_path("")
        self.zip.set_path("")
        self.out_dir.set_path("")
        self.preview.clear_image()
        self._say(self.hide_message, "等待开始")

    def _reset_extract(self):
        self.hidden.set_path("")
        self.extract_dir.set_path("")
        self._say(self.extract_message, "等待开始")
