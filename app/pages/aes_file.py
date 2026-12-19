# -*- coding: utf-8 -*-
"""AES 文件（夹）加解密页：选项与文件流程对齐原版 aes_file。"""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QRadioButton, QVBoxLayout, QWidget,
)

from app.core import aes
from app.pages.aes_common import KeySource
from app.pages.base import PageBase
from app.pages.decrypt_actions import DecryptActions
from app.tasks import run_async
from app.theme import C, R, SPACE
from app.widgets import Card, PathField, TextArea, hint, make_button


def page_qss():
    """全局 QSS 已覆盖单选、复选，这里只补这一组页面要用的进度条。"""
    return """
QProgressBar {
    background: %(muted)s;
    border: 1px solid %(border)s;
    border-radius: %(radius)dpx;
    text-align: center;
    color: %(text_muted)s;
    max-height: 16px;
}
QProgressBar::chunk {
    background: %(accent)s;
    border-radius: %(radius)dpx;
}
""" % {
        "accent": C.accent,
        "muted": C.surface_muted,
        "border": C.border,
        "text_muted": C.text_muted,
        "radius": R["control"],
    }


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


class TargetPicker(QWidget):
    """文件、文件夹二选一；文件夹复用 folder=True 的 PathField。"""

    def __init__(self, caption, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["xs"])

        choose = QHBoxLayout()
        choose.setSpacing(SPACE["md"])
        self.file_radio = QRadioButton("单个文件")
        self.folder_radio = QRadioButton("整个文件夹（只处理第一层）")
        self.file_radio.setChecked(True)
        choose.addWidget(self.file_radio)
        choose.addWidget(self.folder_radio)
        choose.addStretch(1)
        layout.addLayout(choose)

        self.file_field = PathField(caption + "：选择一个文件")
        self.folder_field = PathField(caption + "：选择一个文件夹", folder=True)
        layout.addWidget(self.file_field)
        layout.addWidget(self.folder_field)
        self.folder_field.setVisible(False)

        self.file_radio.toggled.connect(self._sync)

    def _sync(self, *_):
        folder = self.is_folder()
        self.folder_field.setVisible(folder)
        self.file_field.setVisible(not folder)

    def is_folder(self):
        return self.folder_radio.isChecked()

    def path(self):
        field = self.folder_field if self.is_folder() else self.file_field
        return field.path()

    def clear(self):
        self.file_field.set_path("")
        self.folder_field.set_path("")


class AesFilePage(PageBase):
    encrypt_progress = Signal(int, int, str)   # 已完成个数、总数、当前文件名
    decrypt_progress = Signal(int, int, str)

    def __init__(self):
        super().__init__(
            "AES 文件（夹）加解密",
            "同一把密钥（.aes 文件或手动输入）加解密文件；可以整份加密，也可以只加密开头一段或按斑马线间隔加密，解密时自动识别。")
        self.setStyleSheet(page_qss())
        self._decrypt_folder = False

        params = self.add_card("密钥与参数")
        self.keys = KeySource()
        params.add(self.keys)

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(SPACE["md"])
        self.mode = QComboBox()
        self.mode.addItems(aes.MODES)
        self.padding = QComboBox()
        self.padding.addItems(aes.PADDINGS)
        row_layout.addWidget(labeled_row("模式", self.mode), 1)
        row_layout.addWidget(labeled_row("填充方式", self.padding), 1)
        params.add(row)

        self.iv = QLineEdit()
        params.add(labeled_row("偏移量", self.iv))
        params.add(hint("ECB 不需要偏移量；CBC 两边必须填同一段偏移量文字，留空用原版的 "
                        "MD5(\"default\")。密钥文件里的字节直接当密钥，长度必须是 16 或 32 字节；"
                        "手动密钥可填 64 位十六进制、Base64，或 16 / 32 字节文本。"))

        encrypt_card = Card("加密文件（夹）")
        self.enc_target = TargetPicker("待加密")
        encrypt_card.add(self.enc_target)

        self.size_choice = QComboBox()
        self.size_choice.addItems(aes.FILE_SIZE_CHOICES)
        encrypt_card.add(labeled_row("加密大小", self.size_choice))
        encrypt_card.add(hint("1 单位 = 16 字节。只加密开头时，剩下的内容以明文写在密文后面，解密时自动还原。"))

        self.custom_units = QLineEdit("1")
        self.custom_units.setPlaceholderText("单位数")
        self.custom_row = labeled_row("自定义单位数", self.custom_units)
        encrypt_card.add(self.custom_row)

        self.zebra_holder = self._build_zebra()
        encrypt_card.add(self.zebra_holder)

        self.delete_origin = QCheckBox("加密完成后删除原文件")
        encrypt_card.add(self.delete_origin)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        actions.addWidget(self.encrypt_button)
        actions.addWidget(make_button("重置", "ghost", self._clear_encrypt))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        encrypt_card.add(action_holder)

        self.enc_bar = QProgressBar()
        self.enc_bar.setVisible(False)
        encrypt_card.add(self.enc_bar)
        self.enc_status = self._message_label()
        encrypt_card.add(self.enc_status)
        encrypt_card.add(hint("输出位置：单个文件存到同目录的 <原名>_AES_Encrypted.<后缀>；文件夹只取第一层文件，"
                              "存到该文件夹下新建的 AES_Encrypted 里，子文件夹不会递归处理。"))

        decrypt_card = Card("解密文件（夹）")
        self.dec_target = TargetPicker("待解密")
        decrypt_card.add(self.dec_target)
        self.delete_cipher = QCheckBox("解密完成后删除密文文件")
        decrypt_card.add(self.delete_cipher)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        actions.addWidget(self.decrypt_button)
        actions.addWidget(make_button("重置", "ghost", self._clear_decrypt))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        decrypt_card.add(action_holder)

        self.dec_bar = QProgressBar()
        self.dec_bar.setVisible(False)
        decrypt_card.add(self.dec_bar)
        self.dec_status = self._message_label()
        decrypt_card.add(self.dec_status)

        self.decrypt_actions = DecryptActions(
            say=lambda text, color=None: self._say(self.dec_status, text, color),
            write_log=self._write_log)
        self.open_button = self.decrypt_actions.open_button
        self.burn_button = self.decrypt_actions.burn_button
        decrypt_card.add(self.decrypt_actions)
        decrypt_card.add(hint("输出位置：单个文件存到同目录的 <原名>_AES_Decrypted.<后缀>；文件夹只取第一层文件，"
                              "存到该文件夹下新建的 AES_Decrypted 里。「阅后即焚」只删除刚解密出来的明文，"
                              "密文文件会保留。"))
        encrypt_card.body.addStretch(1)
        decrypt_card.body.addStretch(1)
        self.add_columns(encrypt_card, decrypt_card)

        log_card = self.add_card("结果日志")
        self.log = TextArea(150, read_only=True)
        log_card.add(self.log)
        log_actions = QHBoxLayout()
        log_actions.addWidget(make_button("清空日志", "ghost", self.log.clear))
        log_actions.addStretch(1)
        log_holder = QWidget()
        log_holder.setLayout(log_actions)
        log_card.add(log_holder)

        self.encrypt_progress.connect(self._on_encrypt_progress)
        self.decrypt_progress.connect(self._on_decrypt_progress)
        self.mode.currentTextChanged.connect(self._sync_mode)
        self.size_choice.currentTextChanged.connect(self._sync_size)
        self.zebra_unit.currentIndexChanged.connect(self._sync_zebra_unit)
        self._sync_mode()
        self._sync_size()
        self._sync_zebra_unit()

    # ───────────── 界面状态 ─────────────

    def _message_label(self):
        label = QLabel("等待开始")
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _build_zebra(self):
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(SPACE["sm"])
        grid.setVerticalSpacing(SPACE["sm"])

        self.zebra_unit = QComboBox()
        self.zebra_unit.addItems(("百分比", "绝对值（KB）"))
        self.zebra_begin = QLineEdit("0")
        self.zebra_begin_unit = QLabel("%")
        self.zebra_end = QLineEdit("100")
        self.zebra_end_unit = QLabel("%")
        self.zebra_width = QLineEdit("1")
        self.zebra_width.setPlaceholderText("至少 1")
        self.zebra_number = QLineEdit("3")
        self.zebra_number.setPlaceholderText("至少 1")

        grid.addWidget(self._grid_label("位置显示方式"), 0, 0)
        grid.addWidget(self.zebra_unit, 0, 1, 1, 2)
        grid.addWidget(self._grid_label("第一根黑线起始"), 1, 0)
        grid.addWidget(self.zebra_begin, 1, 1)
        grid.addWidget(self.zebra_begin_unit, 1, 2)
        grid.addWidget(self._grid_label("黑线宽度"), 2, 0)
        grid.addWidget(self.zebra_width, 2, 1)
        grid.addWidget(self._grid_label("× 112 字节"), 2, 2)
        grid.addWidget(self._grid_label("黑线根数"), 3, 0)
        grid.addWidget(self.zebra_number, 3, 1)
        grid.addWidget(self._grid_label("根"), 3, 2)
        grid.addWidget(self._grid_label("最后一根黑线末尾"), 4, 0)
        grid.addWidget(self.zebra_end, 4, 1)
        grid.addWidget(self.zebra_end_unit, 4, 2)
        grid.addWidget(hint("位置可填百分比（0%~100%）或 KB，KB 可以填负数表示从末尾倒数。"),
                       5, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        return holder

    def _grid_label(self, text):
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

    def _sync_mode(self, *_):
        ecb = self.mode.currentText() == "ECB"
        self.iv.setEnabled(not ecb)
        self.iv.setPlaceholderText("ECB 模式不需要偏移量" if ecb
                                   else "留空则用原版的 MD5(\"default\")")

    def _sync_size(self, *_):
        choice = self.size_choice.currentText()
        self.custom_row.setVisible(choice == aes.CUSTOM_UNITS)
        self.zebra_holder.setVisible(choice == aes.ZEBRA)

    def _sync_zebra_unit(self, *_):
        percent = self.zebra_unit.currentIndex() == 0
        unit = "%" if percent else "KB"
        self.zebra_begin_unit.setText(unit)
        self.zebra_end_unit.setText(unit)
        if percent:
            self.zebra_begin.setPlaceholderText("0")
            self.zebra_end.setPlaceholderText("100")
            if not self.zebra_begin.text().strip():
                self.zebra_begin.setText("0")
            if not self.zebra_end.text().strip():
                self.zebra_end.setText("100")
        else:
            self.zebra_begin.setPlaceholderText("如 0、512、-10")
            self.zebra_end.setPlaceholderText("如 512、-10")
            self.zebra_begin.clear()
            self.zebra_end.clear()

    def _set_busy(self, busy, action=None):
        for button in (self.encrypt_button, self.decrypt_button):
            button.setEnabled(not busy)
        if busy:
            target = self.encrypt_button if action == "加密" else self.decrypt_button
            target.setText(action + "中…")
        else:
            self.encrypt_button.setText("加密")
            self.decrypt_button.setText("解密")

    def _show_progress(self, bar, status, done, total, name, action):
        if total <= 1:
            bar.setRange(0, 0)          # 单文件没有可量化的进度，用忙碌条
        else:
            bar.setRange(0, total)
            bar.setValue(done)
        if name:
            self._say(status, "正在%s %d/%d：%s" % (action, done + 1, total, name))
        else:
            self._say(status, "正在%s…" % action)

    def _write_log(self, text):
        self.log.appendPlainText(text)

    # ───────────── 参数与密钥 ─────────────

    def _key(self):
        return self.keys.key()

    def _params(self):
        return (self.mode.currentText(), self.iv.text(), self.padding.currentText())

    def _zebra_params(self):
        begin = self.zebra_begin.text().strip()
        end = self.zebra_end.text().strip()
        if not begin or not end:
            raise ValueError("请填写斑马线的起始位置和末尾位置")
        if self.zebra_unit.currentIndex() == 0:
            begin = begin.rstrip("%").strip() + "%"
            end = end.rstrip("%").strip() + "%"
        try:
            width = int(self.zebra_width.text().strip())
            number = int(self.zebra_number.text().strip())
        except ValueError as exc:
            raise ValueError("黑线宽度和根数应为正整数") from exc
        if width < 1 or number < 1:
            raise ValueError("黑线宽度和根数至少为 1")
        return aes.ZebraParams(begin, width, number, end)

    def _encrypt(self):
        try:
            key = self._key()
            target = self.enc_target.path()
            if not target:
                raise ValueError("请先选择要加密的文件或文件夹")
            size_choice = self.size_choice.currentText()
            custom = None
            if size_choice == aes.CUSTOM_UNITS:
                text = self.custom_units.text().strip()
                if not text.isdigit() or int(text) < 1:
                    raise ValueError("自定义单位数应为正整数")
                custom = int(text)
            zebra = self._zebra_params() if size_choice == aes.ZEBRA else None
            mode, iv_text, padding = self._params()
            folder = self.enc_target.is_folder()
            delete_origin = self.delete_origin.isChecked()
        except ValueError as exc:
            self._say(self.enc_status, "加密失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "加密")
        self.enc_bar.setVisible(True)
        self.enc_bar.setRange(0, 0)
        self._say(self.enc_status, "正在加密…")

        def work():
            return aes.encrypt_target(
                target, key, mode, iv_text, padding,
                size_choice=size_choice, custom_units=custom, zebra=zebra,
                folder=folder, delete_origin=delete_origin,
                on_file=lambda done, total, name: self.encrypt_progress.emit(done, total, name))

        run_async(self, work, self._on_encrypted)

    def _decrypt(self):
        try:
            key = self._key()
            target = self.dec_target.path()
            if not target:
                raise ValueError("请先选择要解密的文件或文件夹")
            mode, iv_text, padding = self._params()
            folder = self.dec_target.is_folder()
            delete_cipher = self.delete_cipher.isChecked()
        except ValueError as exc:
            self._say(self.dec_status, "解密失败：%s" % exc, C.danger)
            return

        self._decrypt_folder = folder
        self.decrypt_actions.clear()
        self._set_busy(True, "解密")
        self.dec_bar.setVisible(True)
        self.dec_bar.setRange(0, 0)
        self._say(self.dec_status, "正在解密…")

        def work():
            return aes.decrypt_target(
                target, key, mode, iv_text, padding,
                folder=folder, delete_origin=delete_cipher,
                on_file=lambda done, total, name: self.decrypt_progress.emit(done, total, name))

        run_async(self, work, self._on_decrypted)

    # ───────────── 回调 ─────────────

    def _on_encrypt_progress(self, done, total, name):
        self._show_progress(self.enc_bar, self.enc_status, done, total, name, "加密")

    def _on_decrypt_progress(self, done, total, name):
        self._show_progress(self.dec_bar, self.dec_status, done, total, name, "解密")

    def _format(self, result, action):
        if not result.ok:
            return "[%s失败] %s：%s" % (action, result.name, result.detail)
        line = "[%s成功] %s → %s" % (action, result.name, result.output)
        if result.detail:
            line += "（%s）" % result.detail
        return line

    def _finish(self, report, error, bar, status, action):
        self._set_busy(False)
        bar.setVisible(False)
        if error is not None:
            self._say(status, "%s失败：%s" % (action, error), C.danger)
            self._write_log("%s中断：%s" % (action, error))
            return
        failed = [item for item in report.results if not item.ok]
        for item in report.results:
            self._write_log(self._format(item, action))
        self._write_log("输出目录：%s" % report.out_dir)
        message = "%s完成：%d 个成功，%d 个失败。" % (
            action, len(report.results) - len(failed), len(failed))
        self._say(status, message, C.warning if failed else C.success)
        if action == "解密":
            self._set_decrypt_result(report)

    def _set_decrypt_result(self, report):
        files = [item.output for item in report.results if item.ok]
        if not files:
            self.decrypt_actions.clear()
            return
        mode = "folder" if self._decrypt_folder else "file"
        path = report.out_dir if self._decrypt_folder else files[0]
        self.decrypt_actions.set_result(mode, path, files)

    def _open_result(self):
        self.decrypt_actions.open_result()

    def _burn(self):
        self.decrypt_actions.burn()

    def _on_encrypted(self, report, error):
        self._finish(report, error, self.enc_bar, self.enc_status, "加密")

    def _on_decrypted(self, report, error):
        self._finish(report, error, self.dec_bar, self.dec_status, "解密")

    # ───────────── 重置 ─────────────

    def _clear_encrypt(self):
        self.enc_target.clear()
        self.enc_bar.setVisible(False)
        self._say(self.enc_status, "等待开始")

    def _clear_decrypt(self):
        self.dec_target.clear()
        self.dec_bar.setVisible(False)
        self.decrypt_actions.clear()
        self._say(self.dec_status, "等待开始")
