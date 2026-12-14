# -*- coding: utf-8 -*-
"""RS 纠错 · 文件页：按 64 字节分块加纠错码，或从文件末尾取纠错码还原。"""
import os

from PySide6.QtWidgets import QHBoxLayout, QLabel, QSpinBox, QWidget

from app.core import reedsolomon
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, PathField, form_row, hint, make_button, muted


class RsFilePage(PageBase):
    def __init__(self):
        super().__init__(
            "RS 纠错 · 文件",
            "给文件每 64 字节加一块纠错码，校验码统一放在文件末尾。"
            "文件坏掉几个字节也能还原，没有损坏时仍然可以直接打开。")

        add_card = Card("添加 RS 纠错码")
        repair_card = Card("纠正错误并去除 RS 纠错码")
        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        row.addWidget(add_card, 1)
        row.addWidget(repair_card, 1)
        self.add_layout(row)

        self.source = PathField("待加纠错码的文件")
        add_card.add(self.source)

        self.percent = QSpinBox()
        self.percent.setRange(0, 100)
        self.percent.setValue(10)
        self.percent.setSuffix(" %")
        add_card.add(form_row("纠错比例", self.percent))

        self.parity_label = QLabel("")
        self.parity_label.setWordWrap(True)
        self.parity_label.setObjectName("Muted")
        add_card.add(self.parity_label)

        add_actions = QHBoxLayout()
        add_actions.setSpacing(SPACE["sm"])
        self.add_button = make_button("添加纠错码", "primary", self._add)
        add_actions.addWidget(self.add_button)
        add_actions.addWidget(make_button("重置", "ghost", self._reset_add))
        add_actions.addStretch(1)
        add_card.add(_holder(add_actions))

        self.add_message = _message_label("等待开始")
        add_card.add(self.add_message)
        add_card.add(hint("输出文件名：<原名>_rs_<块数>x<每块字节数>.<后缀>。"
                          "例如 sample_rs_5x12.bin 表示 5 个数据块、每块 12 字节纠错码。"))

        self.damaged = PathField("待纠错的文件")
        repair_card.add(self.damaged)

        length_row = QHBoxLayout()
        length_row.setSpacing(SPACE["sm"])
        self.blocks = QSpinBox()
        self.blocks.setRange(1, 100000000)
        self.blocks.setValue(1)
        self.blocks.setPrefix("")
        self.nsym = QSpinBox()
        self.nsym.setRange(1, reedsolomon.FILE_MAX_PARITY)
        self.nsym.setValue(1)
        length_row.addWidget(self.blocks)
        label = QLabel("×")
        length_row.addWidget(label)
        length_row.addWidget(self.nsym)
        length_row.addStretch(1)
        repair_card.add(form_row("纠错码长度", _holder(length_row)))
        repair_card.add(hint("按文件名里的 a x b 自动填写；也可以手动改。每块最多 %d 字节校验码。"
                             % reedsolomon.FILE_MAX_PARITY))

        repair_actions = QHBoxLayout()
        repair_actions.setSpacing(SPACE["sm"])
        self.repair_button = make_button("纠错并还原", "primary", self._repair)
        repair_actions.addWidget(self.repair_button)
        repair_actions.addWidget(make_button("重置", "ghost", self._reset_repair))
        repair_actions.addStretch(1)
        repair_card.add(_holder(repair_actions))

        self.repair_message = _message_label("等待开始")
        repair_card.add(self.repair_message)
        repair_card.add(hint("输出文件名：<原名>_repaired.<后缀>。原文件不会被截断或改写；"
                             "坏得太多的块会原样输出，并在结果里标出来。"))

        self.percent.valueChanged.connect(self._update_parity)
        self.damaged.edit.textChanged.connect(self._read_length_from_name)
        self._update_parity()

    # ───────────── 状态提示 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _update_parity(self, *_):
        nsym = reedsolomon.length_for_file(self.percent.value())
        if nsym is None or nsym <= 0:
            self._say(self.parity_label, "按当前比例算不出有效的纠错码长度，请调大比例", C.warning)
        elif nsym > reedsolomon.FILE_MAX_PARITY:
            self._say(self.parity_label,
                      "纠错码太长：每块最多 %d 字节，请降低比例" % reedsolomon.FILE_MAX_PARITY,
                      C.danger)
        else:
            self._say(self.parity_label, "每 64 字节数据加 %d 字节纠错码" % nsym)

    def _read_length_from_name(self, *_):
        parsed = reedsolomon.parse_code_length(self.damaged.path())
        if parsed:
            self.blocks.setValue(parsed[0])
            self.nsym.setValue(parsed[1])

    def _set_busy(self, busy, active=None):
        self.add_button.setEnabled(not busy)
        self.repair_button.setEnabled(not busy)
        self.add_button.setText("添加中…" if busy and active == "add" else "添加纠错码")
        self.repair_button.setText("纠错中…" if busy and active == "repair" else "纠错并还原")

    def _check_source(self, field, message, action):
        path = field.path()
        if not path:
            self._say(message, "请先选择%s" % action, C.danger)
            return None
        if not os.path.isfile(path):
            self._say(message, "文件不存在：%s" % path, C.danger)
            return None
        return path

    # ───────────── 加纠错码 ─────────────

    def _add(self):
        self._say(self.add_message, "")
        path = self._check_source(self.source, self.add_message, "要加纠错码的文件")
        if not path:
            return
        percent = self.percent.value()
        self._set_busy(True, "add")
        self._say(self.add_message, "正在分块计算纠错码…")

        def work():
            return reedsolomon.add_file_parity(path, percent=percent)

        run_async(self, work, self._on_added)

    def _on_added(self, report, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.add_message, "添加失败：%s" % error, C.danger)
            return
        self._say(
            self.add_message,
            "添加成功：%d 块 × %d 字节纠错码，输出 %s"
            % (report.blocks, report.nsym, report.output), C.success)

    def _reset_add(self):
        self.source.set_path("")
        self._say(self.add_message, "等待开始")

    # ───────────── 纠错 ─────────────

    def _repair(self):
        self._say(self.repair_message, "")
        path = self._check_source(self.damaged, self.repair_message, "待纠错的文件")
        if not path:
            return
        blocks = self.blocks.value()
        nsym = self.nsym.value()
        self._set_busy(True, "repair")
        self._say(self.repair_message, "正在从文件末尾取纠错码并逐块还原…")

        def work():
            return reedsolomon.repair_file(path, blocks=blocks, nsym=nsym)

        run_async(self, work, self._on_repaired)

    def _on_repaired(self, report, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.repair_message, "纠错失败：%s" % error, C.danger)
            return
        if report.ok:
            self._say(self.repair_message,
                      "纠错完成：%d 块全部通过校验，输出 %s" % (report.blocks, report.output),
                      C.success)
        else:
            self._say(self.repair_message,
                      "已尽最大努力纠错：%d 块里还有 %d 块无法纠正，这些块原样输出。输出 %s"
                      % (report.blocks, report.failed, report.output), C.warning)

    def _reset_repair(self):
        self.damaged.set_path("")
        self._say(self.repair_message, "等待开始")


def _holder(layout):
    holder = QWidget()
    holder.setLayout(layout)
    return holder


def _message_label(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: %s;" % C.text_muted)
    return label
