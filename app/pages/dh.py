# -*- coding: utf-8 -*-
"""DH 密钥交换页：左栏扮演会话发起人，右栏扮演会话参与人，交换信息就是一段字典文本。"""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from app.core import dh
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, TextArea, copy_with_toast, hint, make_button, muted


def _labeled_row(title, widget, width=84):
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE["sm"])
    label = QLabel(title)
    label.setObjectName("SectionLabel")
    label.setFixedWidth(width)
    layout.addWidget(label)
    layout.addWidget(widget, 1)
    return holder


def _button_row(*buttons):
    layout = QHBoxLayout()
    layout.setSpacing(SPACE["sm"])
    for button in buttons:
        layout.addWidget(button)
    layout.addStretch(1)
    holder = QWidget()
    holder.setLayout(layout)
    return holder


class DhPage(PageBase):
    def __init__(self):
        super().__init__(
            "DH 密钥交换",
            "两栏各扮演一方：发起方生成参数和自己的公钥，参与方用同一组参数回一个公钥，"
            "双方各自算出同一把会话密钥。交换信息可以公开发给对面，不需要安全信道。")

        self._initiator = None
        self._participant = None
        self._peer_info = None

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        left = Card("① 会话发起人")
        right = Card("② 会话参与人")
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.add_layout(row)

        # ───────────── 发起方 ─────────────

        self.strength = QComboBox()
        self.strength.addItems(dh.STRENGTHS)
        self.strength.setCurrentText("中")
        left.add(_labeled_row("参数强度", self.strength))

        self.generate_button = make_button("生成临时密钥", "primary", self._generate)
        left.add(_button_row(self.generate_button,
                             make_button("重置", "ghost", self._reset_initiator)))

        left.add(muted("发出去的交换信息（复制给对方）"))
        self.own_info = TextArea(92, read_only=True)
        self.own_info.setPlaceholderText("生成后显示 {'p', 'g', 'y1'}")
        left.add(self.own_info)
        left.add(_button_row(make_button("复制交换信息", "ghost", self._copy_own_info)))

        left.add(muted("对方回复的信息（粘贴到这里）"))
        self.reply_input = TextArea(76)
        self.reply_input.setPlaceholderText("粘贴对方发回的 {'y2': ...}")
        left.add(self.reply_input)

        self.derive_button = make_button("生成会话密钥", "primary", self._derive_initiator)
        left.add(_button_row(self.derive_button))

        left.add(muted("本次会话的临时密钥（Base64）"))
        self.key_out = TextArea(62, read_only=True)
        left.add(self.key_out)
        left.add(_button_row(make_button("复制会话密钥", "ghost", self._copy_initiator_key)))

        self.status = QLabel("等待生成参数")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: %s;" % C.text_muted)
        left.add(self.status)
        left.add(hint("弱 / 中 / 强分别是 512 / 1024 / 1536 位的素数域。参数生成在后台线程，"
                      "强参数要几秒；交换信息里没有私钥，发出去是安全的。"))
        left.body.addStretch(1)

        # ───────────── 参与方 ─────────────

        right.add(muted("发起方发来的交换信息（粘贴到这里）"))
        self.peer_input = TextArea(92)
        self.peer_input.setPlaceholderText("粘贴发起方的 {'p', 'g', 'y1'}")
        right.add(self.peer_input)

        self.join_button = make_button("生成回复信息", "primary", self._join)
        right.add(_button_row(self.join_button,
                              make_button("重置", "ghost", self._reset_participant)))

        right.add(muted("回复给发起方的信息（复制给对方）"))
        self.reply_out = TextArea(62, read_only=True)
        right.add(self.reply_out)
        right.add(_button_row(make_button("复制回复信息", "ghost", self._copy_reply)))

        self.derive_peer_button = make_button("生成会话密钥", "primary", self._derive_participant)
        right.add(_button_row(self.derive_peer_button))

        right.add(muted("本次会话的临时密钥（Base64）"))
        self.peer_key_out = TextArea(62, read_only=True)
        right.add(self.peer_key_out)
        right.add(_button_row(make_button("复制会话密钥", "ghost", self._copy_participant_key)))

        self.peer_status = QLabel("等待发起方的交换信息")
        self.peer_status.setWordWrap(True)
        self.peer_status.setStyleSheet("color: %s;" % C.text_muted)
        right.add(self.peer_status)
        right.add(hint("参与方只能看到发起方给的 p、g、y1，自己生成 y2 后回复。"
                       "两边最终都用 HKDF-SHA256 派生 30 字节，会话密钥应当一字不差。"))
        right.body.addStretch(1)

    # ───────────── 交互 ─────────────

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _busy(self, busy):
        self.generate_button.setEnabled(not busy)
        self.generate_button.setText("生成参数中…" if busy else "生成临时密钥")

    def _generate(self):
        strength = self.strength.currentText()
        self._busy(True)
        self._say(self.status, "正在生成 %s 参数…" % strength)

        def work():
            return dh.generate_keypair(strength)

        run_async(self, work, self._generated)

    def _generated(self, keypair, error):
        self._busy(False)
        if error is not None:
            self._say(self.status, "生成失败：%s" % error, C.danger)
            return
        self._initiator = keypair
        self.own_info.setPlainText(dh.initiator_info(keypair))
        self._say(self.status,
                  "参数已生成。把交换信息发给对方，再把对方的回复粘贴到下面。", C.success)

    def _derive_initiator(self):
        if self._initiator is None:
            self._say(self.status, "请先生成临时密钥", C.warning)
            return
        try:
            peer_y = dh.parse_participant_info(self.reply_input.toPlainText())
            key = dh.derive_key(self._initiator, peer_y)
        except ValueError as exc:
            self._say(self.status, "生成失败：%s" % exc, C.danger)
            return
        self.key_out.setPlainText(key)
        self._say(self.status, "会话密钥已生成，对方按同样的步骤算出来应当完全相同。", C.success)

    def _reset_initiator(self):
        self._initiator = None
        self.own_info.clear()
        self.reply_input.clear()
        self.key_out.clear()
        self._say(self.status, "等待生成参数")

    def _join(self):
        try:
            info = dh.parse_initiator_info(self.peer_input.toPlainText())
            keypair = dh.join_keypair(info)
        except ValueError as exc:
            self._say(self.peer_status, "生成失败：%s" % exc, C.danger)
            return
        self._peer_info = info
        self._participant = keypair
        self.reply_out.setPlainText(dh.participant_info(keypair.y))
        self._say(self.peer_status, "回复信息已生成，复制给发起方。", C.success)

    def _derive_participant(self):
        if self._participant is None or self._peer_info is None:
            self._say(self.peer_status, "请先粘贴发起方信息并生成回复信息", C.warning)
            return
        try:
            key = dh.derive_key(self._participant, self._peer_info.y)
        except ValueError as exc:
            self._say(self.peer_status, "生成失败：%s" % exc, C.danger)
            return
        self.peer_key_out.setPlainText(key)
        self._say(self.peer_status, "会话密钥已生成，和发起方算出来的应当完全相同。", C.success)

    def _reset_participant(self):
        self._participant = None
        self._peer_info = None
        self.peer_input.clear()
        self.reply_out.clear()
        self.peer_key_out.clear()
        self._say(self.peer_status, "等待发起方的交换信息")

    def _copy_own_info(self):
        self._copy(self.own_info, self.status, "交换信息")

    def _copy_reply(self):
        self._copy(self.reply_out, self.peer_status, "回复信息")

    def _copy_initiator_key(self):
        self._copy(self.key_out, self.status, "会话密钥")

    def _copy_participant_key(self):
        self._copy(self.peer_key_out, self.peer_status, "会话密钥")

    def _copy(self, area, status_label, name):
        text = area.toPlainText().strip()
        if not text:
            self._say(status_label, "还没有可复制的%s" % name, C.warning)
            return
        copy_with_toast(area, text)
        self._say(status_label, "%s已复制到剪贴板" % name, C.success)
