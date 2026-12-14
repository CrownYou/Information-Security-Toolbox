# -*- coding: utf-8 -*-
"""哈希校验文字页。"""
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import hashing
from app.pages.base import PageBase
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, make_button, muted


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


class HashWordPage(PageBase):
    def __init__(self):
        super().__init__("哈希校验文字",
                         "10 种哈希算法，可切换 UTF-8 / GBK 编码。左边算摘要，右边对比两段摘要是否一致。")

        left = Card("哈希计算")
        right = Card("哈希校验")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        self.encoding = QComboBox()
        self.encoding.addItems(["utf-8", "gbk"])
        left.add(labeled_row("文字编码", self.encoding))

        self.algorithm = QComboBox()
        self.algorithm.addItems(hashing.ALGORITHMS)
        self.algorithm.setCurrentText("SHA-256")
        self.algorithm.currentTextChanged.connect(self._on_algorithm)
        left.add(labeled_row("哈希算法", self.algorithm))

        self.variant_holder = QWidget()
        variant_layout = QHBoxLayout(self.variant_holder)
        variant_layout.setContentsMargins(0, 0, 0, 0)
        variant_label = QLabel("结果格式")
        variant_label.setObjectName("SectionLabel")
        variant_label.setFixedWidth(72)
        variant_layout.addWidget(variant_label)
        self.variant = QComboBox()
        variant_layout.addWidget(self.variant, 1)
        left.add(self.variant_holder)
        self.variant_holder.setVisible(False)

        self.uppercase = QCheckBox("结果转为大写")
        self.uppercase.setChecked(True)
        left.add(self.uppercase)

        left.add(muted("要计算摘要的文字"))
        self.input = TextArea(140)
        left.add(self.input)

        buttons = QHBoxLayout()
        buttons.setSpacing(SPACE["sm"])
        buttons.addWidget(make_button("计算", "primary", self._compute))
        buttons.addWidget(make_button("重置", "ghost", self._reset))
        buttons.addWidget(make_button("复制结果", "ghost", self._copy))
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        left.add(holder)

        left.add(muted("结果"))
        self.result = TextArea(96, read_only=True)
        left.add(self.result)
        self.message = QLabel("")
        self.message.setStyleSheet("color: %s;" % C.danger)
        left.add(self.message)

        right.add(muted("哈希值 1"))
        self.check1 = TextArea(104)
        right.add(self.check1)
        right.add(muted("哈希值 2"))
        self.check2 = TextArea(104)
        right.add(self.check2)

        check_buttons = QHBoxLayout()
        check_buttons.setSpacing(SPACE["sm"])
        check_buttons.addWidget(make_button("比较", "primary", self._compare))
        check_buttons.addWidget(make_button("重置 1", "ghost", lambda: self.check1.clear()))
        check_buttons.addWidget(make_button("重置 2", "ghost", lambda: self.check2.clear()))
        check_buttons.addStretch(1)
        check_holder = QWidget()
        check_holder.setLayout(check_buttons)
        right.add(check_holder)

        self.compare_label = QLabel("等待比较")
        self.compare_label.setObjectName("Muted")
        right.add(self.compare_label)
        right.body.addStretch(1)

        self.input.textChanged.connect(self._compute)
        self.uppercase.toggled.connect(self._compute)
        self.encoding.currentTextChanged.connect(self._compute)
        self.check1.textChanged.connect(self._compare)
        self.check2.textChanged.connect(self._compare)

        self._on_algorithm("SHA-256")

    # ───────────── 交互 ─────────────

    def _on_algorithm(self, name):
        variants = hashing.variants_for(name)
        self.variant.clear()
        self.variant.addItems(variants)
        self.variant_holder.setVisible(bool(variants))
        self._compute()

    def _compute(self):
        self.message.setText("")
        text = self.input.toPlainText()
        try:
            data = hashing.encode_text(text, self.encoding.currentText())
        except UnicodeEncodeError as exc:
            self.result.setPlainText("")
            self.message.setText("这段文字包含 %s 无法表示的字符：%s"
                                 % (self.encoding.currentText(), exc))
            return
        except Exception as exc:      # noqa: BLE001
            self.result.setPlainText("")
            self.message.setText(str(exc))
            return
        try:
            value = hashing.format_digest(self.algorithm.currentText(), data,
                                          uppercase=self.uppercase.isChecked(),
                                          variant=self.variant.currentText() or None)
        except Exception as exc:      # noqa: BLE001
            self.result.setPlainText("")
            self.message.setText(str(exc))
            return
        self.result.setPlainText(value)

    def _reset(self):
        self.input.clear()
        self._compute()

    def _copy(self):
        copy_with_toast(self.result, self.result.toPlainText())

    def _compare(self):
        left = "".join(self.check1.toPlainText().upper().split())
        right = "".join(self.check2.toPlainText().upper().split())
        if not left and not right:
            self.compare_label.setText("等待比较")
            self.compare_label.setStyleSheet("color: %s;" % C.text_muted)
            return
        same = left == right
        self.compare_label.setText("一致" if same else "不一致")
        self.compare_label.setStyleSheet("color: %s; font-weight: 600;"
                                         % (C.success if same else C.danger))
