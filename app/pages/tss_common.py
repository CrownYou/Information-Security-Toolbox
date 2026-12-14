# -*- coding: utf-8 -*-
"""门限签名三个功能页共用的份额栏：会话缓存、导入 .tshare、状态与组公钥。

原 Tkinter 版的 _build_share_panel 加 _session_text / _use_session_shares /
_import_shares 就是这一块，抽出来避免三页各写一遍。
"""
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QWidget

from app.core import threshold as tss
from app.theme import C, SPACE
from app.widgets import Card, make_button, muted

SHARE_FILTER = "门限份额文件 (*.tshare);;JSON 文件 (*.json);;所有文件 (*.*)"


class SharePanel(Card):
    """显示本次会话的密钥对，并管理一组已导入的份额。"""

    def __init__(self, on_change=None, parent=None):
        super().__init__("可用份额（本次会话 / 导入的份额文件）", parent)
        self.shares = {}
        self._on_change = on_change

        self.session_label = muted(tss.session_summary())
        self.add(self.session_label)

        row = QHBoxLayout()
        row.setSpacing(SPACE["sm"])
        row.addWidget(make_button("使用刚生成的份额", "ghost", self.use_session))
        row.addWidget(make_button("导入份额文件", "ghost", self.import_files))
        self.clear_button = make_button("清除当前份额", "ghost", self.clear)
        row.addWidget(self.clear_button)
        self.status = QLabel("尚未导入份额")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        holder = QWidget()
        holder.setLayout(row)
        self.add(holder)

        text, ready = self.summary()
        self._say(text, C.success if ready else C.warning)

    # ───────────── 交互 ─────────────

    def use_session(self):
        """把「创建密钥对」页刚生成、还在内存里的整组份额取过来。"""
        group = tss.session_group()
        if not group:
            self._say("本次会话还没有生成密钥对，请先到「创建密钥对」页生成，或导入份额文件",
                      C.warning)
            return
        self.shares = {share["index"]: share for share in group["shares"]}
        self.refresh()

    def clear(self):
        """清掉本页导入或取用的份额，会话里刚生成的密钥组保持不动。"""
        self.shares = {}
        self.refresh()

    def import_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择份额文件（可多选）", "", SHARE_FILTER)
        if not paths:
            return
        try:
            self.shares = tss.merge_shares(self.shares, tss.load_shares(paths))
        except Exception as exc:      # noqa: BLE001 - 份额来自外部文件，错误直接给用户看
            self._say("导入失败：%s" % exc, C.danger)
            return
        self.refresh()

    # ───────────── 状态 ─────────────

    def refresh(self):
        self.session_label.setText(tss.session_summary())
        text, ready = self.summary()
        self._say(text, C.success if ready else C.warning)
        if self._on_change is not None:
            self._on_change()

    def _say(self, text, color):
        self.status.setText(text)
        self.status.setStyleSheet("color: %s;" % color)

    def summary(self):
        """返回（状态文字, 是否已凑够 t 个份额）。"""
        if not self.shares:
            return "尚未导入份额", False
        indexes = sorted(self.shares)
        need = self.shares[indexes[0]]["t"]
        text = "已导入 %d 个：%s" % (len(indexes), "、".join(str(index) for index in indexes))
        if len(indexes) < need:
            return text + "，还差 %d 个（需要 %d 个）" % (need - len(indexes), need), False
        return text + "（需要 %d 个，已满足）" % need, True

    # ───────────── 给页面取用 ─────────────

    def public_key(self):
        """组公钥优先取已导入份额的，其次取本次会话生成的。"""
        if self.shares:
            return self.shares[min(self.shares)]["group_public_key"]
        group = tss.session_group()
        return group["group_public_key"] if group else ""

    def selected_shares(self):
        return [self.shares[index] for index in sorted(self.shares)]

    def shortage(self):
        """份额不够时返回中文原因，够用时返回 None。"""
        if not self.shares:
            return "请先导入份额文件，或使用上方「使用刚生成的份额」"
        indexes = sorted(self.shares)
        need = self.shares[indexes[0]]["t"]
        if len(indexes) < need:
            return "至少需要 %d 个份额，当前只有 %d 个，还差 %d 个" % (
                need, len(indexes), need - len(indexes))
        return None
