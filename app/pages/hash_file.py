# -*- coding: utf-8 -*-
"""哈希校验文件页。"""
import os

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import hashing
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, PathField, TextArea, make_button, muted


def labeled_row(label_text, widget):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(label_text)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(72)
    layout.addWidget(label)
    layout.addWidget(widget, 1)
    return holder


class HashFilePage(PageBase):
    def __init__(self):
        super().__init__("哈希校验文件",
                         "分块读取，几 GB 的文件也不会占满内存。选两个文件可以对比摘要。")

        card = self.add_card("文件摘要")
        self.algorithm = QComboBox()
        self.algorithm.addItems(hashing.ALGORITHMS)
        self.algorithm.setCurrentText("SHA-256")
        self.algorithm.currentTextChanged.connect(self._on_algorithm)
        card.add(labeled_row("哈希算法", self.algorithm))

        self.variant_holder = QWidget()
        variant_layout = QHBoxLayout(self.variant_holder)
        variant_layout.setContentsMargins(0, 0, 0, 0)
        variant_label = QLabel("结果格式")
        variant_label.setObjectName("SectionLabel")
        variant_label.setFixedWidth(72)
        variant_layout.addWidget(variant_label)
        self.variant = QComboBox()
        variant_layout.addWidget(self.variant, 1)
        card.add(self.variant_holder)
        self.variant_holder.setVisible(False)

        self.uppercase = QCheckBox("结果转为大写")
        self.uppercase.setChecked(True)
        card.add(self.uppercase)

        self.file1 = PathField("文件 1")
        card.add(self.file1)
        self.result1 = TextArea(64, read_only=True)
        card.add(self.result1)

        self.file2 = PathField("文件 2（可选）")
        card.add(self.file2)
        self.result2 = TextArea(64, read_only=True)
        card.add(self.result2)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        actions.addWidget(make_button("计算", "primary", self._compute))
        actions.addWidget(make_button("清空", "ghost", self._clear))
        actions.addStretch(1)
        holder = QWidget()
        holder.setLayout(actions)
        card.add(holder)

        self.compare_label = QLabel("等待计算")
        self.compare_label.setObjectName("Muted")
        card.add(muted("把两个文件的摘要放在一起对比，可以直接看出是否一致。"))
        card.add(self.compare_label)

        self._on_algorithm("SHA-256")

    def _on_algorithm(self, name):
        variants = hashing.variants_for(name)
        self.variant.clear()
        self.variant.addItems(variants)
        self.variant_holder.setVisible(bool(variants))

    def _compute_one(self, field, result_box):
        path = field.path()
        if not path:
            result_box.setPlainText("")
            return None
        if not os.path.isfile(path):
            result_box.setPlainText("路径错误：找不到这个文件")
            return None
        try:
            value = hashing.format_file_digest(
                path, self.algorithm.currentText(), self.uppercase.isChecked(),
                self.variant.currentText() or None)
        except Exception as exc:      # noqa: BLE001
            result_box.setPlainText("计算失败：%s" % exc)
            return None
        result_box.setPlainText(value)
        return value

    def _compute(self):
        first = self._compute_one(self.file1, self.result1)
        second = self._compute_one(self.file2, self.result2)
        if first and second:
            same = "".join(first.split()).upper() == "".join(second.split()).upper()
            self.compare_label.setText("一致" if same else "不一致")
            self.compare_label.setStyleSheet("color: %s; font-weight: 600;"
                                             % (C.success if same else C.danger))
        else:
            self.compare_label.setText("等待计算")
            self.compare_label.setStyleSheet("color: %s;" % C.text_muted)

    def _clear(self):
        self.file1.set_path("")
        self.file2.set_path("")
        self.result1.clear()
        self.result2.clear()
        self.compare_label.setText("等待计算")
        self.compare_label.setStyleSheet("color: %s;" % C.text_muted)
