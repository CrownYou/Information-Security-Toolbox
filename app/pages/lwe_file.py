# -*- coding: utf-8 -*-
"""LWE 文件（夹）加解密页：LWE-KEM 封装 32 字节会话密钥，再按 8 MiB 分块做 AES-256-GCM。"""
import os
import time
from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QWidget,
)

from app.core import lattice
from app.pages.aes_file import TargetPicker, labeled_row, page_qss
from app.pages.base import PageBase
from app.pages.decrypt_actions import DecryptActions
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, PathField, TextArea, hint, make_button

PUBLIC_FILTER = "LWE 公钥 (*.lwepub);;旧格式 (*.lwekey);;所有文件 (*.*)"
SECRET_FILTER = "LWE 私钥 (*.lwepk);;所有文件 (*.*)"
ENCRYPTED_EXT = ".lwefile"
ENCRYPTED_FOLDER = "LWE_Encrypted"
DECRYPTED_FOLDER = "LWE_Decrypted"


@dataclass(frozen=True)
class FileOutcome:
    ok: bool
    name: str
    output: str = ""
    detail: str = ""


def human_size(size):
    size = float(size)
    if size < 1024:
        return "%d B" % int(size)
    if size < 1024 * 1024:
        return "%.1f KiB" % (size / 1024.0)
    if size < 1024 * 1024 * 1024:
        return "%.1f MiB" % (size / (1024.0 * 1024.0))
    return "%.2f GiB" % (size / (1024.0 * 1024.0 * 1024.0))


def encrypted_name(name):
    return name if name.endswith(ENCRYPTED_EXT) else name + ENCRYPTED_EXT


def decrypted_name(name):
    """payload.bin.lwefile → payload_LWE_Decrypted.bin，避免覆盖同目录的原文件。"""
    stem = name[:-len(ENCRYPTED_EXT)] if name.endswith(ENCRYPTED_EXT) else name
    base, extension = os.path.splitext(stem)
    if not base:
        base, extension = stem, ""
    return base + "_LWE_Decrypted" + extension


def chunk_count(size):
    if size <= 0:
        return 0
    return (int(size) + lattice.CHUNK_SIZE - 1) // lattice.CHUNK_SIZE


def first_layer(folder):
    """文件夹第一层的文件，按名字排序，不递归。"""
    with os.scandir(folder) as entries:
        return sorted((entry.path for entry in entries if entry.is_file()),
                      key=os.path.basename)


def encrypt_target(params, public, target, folder, delete_origin=False, on_file=None,
                   size_choice=lattice.FULL_FILE, custom_units=None, zebra=None):
    """加密单个文件或文件夹第一层，返回 (每个文件的结果, 输出目录)。"""
    if not isinstance(params, lattice.LweParams):
        raise TypeError("params 必须是 LweParams")
    if folder:
        if not os.path.isdir(target):
            raise ValueError("文件夹不存在：%s" % target)
        files = [path for path in first_layer(target) if not path.endswith(ENCRYPTED_EXT)]
        if not files:
            raise ValueError("文件夹里没有可加密的文件（.lwefile 不会被再次加密）")
        out_dir = os.path.join(target, ENCRYPTED_FOLDER)
    else:
        if not os.path.isfile(target):
            raise ValueError("文件不存在：%s" % target)
        if target.endswith(ENCRYPTED_EXT):
            raise ValueError("这个文件已经是 .lwefile，请直接选原文件")
        files = [target]
        out_dir = os.path.dirname(os.path.abspath(target))
    os.makedirs(out_dir, exist_ok=True)

    outcomes = []
    for index, path in enumerate(files):
        if on_file is not None:
            on_file(index, len(files), os.path.basename(path))
        out_path = os.path.join(out_dir, encrypted_name(os.path.basename(path)))
        try:
            result = lattice.kem_encrypt_file(
                params, public, path, out_path, size_choice=size_choice,
                custom_units=custom_units, zebra=zebra)
            detail = "%s → %s，%d 块" % (human_size(result["bytes"]),
                                         human_size(os.path.getsize(out_path)),
                                         result["chunks"])
            if delete_origin:
                try:
                    os.remove(path)
                except OSError as exc:
                    detail += "；删除原文件失败：%s" % exc
        except (OSError, ValueError) as exc:
            outcomes.append(FileOutcome(False, os.path.basename(path), "", str(exc)))
            continue
        outcomes.append(FileOutcome(True, os.path.basename(path), out_path, detail))
    return outcomes, out_dir


def decrypt_target(secret, target, folder, delete_cipher=False, on_file=None):
    """解密单个 .lwefile 或文件夹第一层，返回 (每个文件的结果, 输出目录)。"""
    if folder:
        if not os.path.isdir(target):
            raise ValueError("文件夹不存在：%s" % target)
        files = [path for path in first_layer(target) if path.endswith(ENCRYPTED_EXT)]
        if not files:
            raise ValueError("文件夹里没有 .lwefile 文件")
        out_dir = os.path.join(target, DECRYPTED_FOLDER)
    else:
        if not os.path.isfile(target):
            raise ValueError("文件不存在：%s" % target)
        files = [target]
        out_dir = os.path.dirname(os.path.abspath(target))
    os.makedirs(out_dir, exist_ok=True)

    outcomes = []
    for index, path in enumerate(files):
        if on_file is not None:
            on_file(index, len(files), os.path.basename(path))
        out_path = os.path.join(out_dir, decrypted_name(os.path.basename(path)))
        try:
            written = lattice.kem_decrypt_file(secret, path, out_path)
            detail = "%s → %s，%d 块" % (human_size(os.path.getsize(path)),
                                         human_size(written), chunk_count(written))
            if delete_cipher:
                try:
                    os.remove(path)
                except OSError as exc:
                    detail += "；删除密文失败：%s" % exc
        except (OSError, ValueError) as exc:
            outcomes.append(FileOutcome(False, os.path.basename(path), "", str(exc)))
            continue
        outcomes.append(FileOutcome(True, os.path.basename(path), out_path, detail))
    return outcomes, out_dir


class LweFilePage(PageBase):
    encrypt_progress = Signal(int, int, str)   # 已完成个数、总数、当前文件名
    decrypt_progress = Signal(int, int, str)

    def __init__(self):
        super().__init__(
            "LWE 文件（夹）加解密",
            "每次加密都用 LWE-KEM 封装一个新的 32 字节会话密钥，再用 AES-256-GCM 按 8 MiB "
            "分块加密；密文头部记录 n、m、q、sigma，解密时按头部参数还原，不从密钥文件猜。")
        self.setStyleSheet(page_qss())

        self.params = None
        self.public = None
        self.secret = None
        self._busy = False
        self._public_dirty = False
        self._secret_dirty = False
        self._decrypt_folder = False

        self.key_card = self.add_card("密钥")
        key_card = self.key_card

        pub_row = QHBoxLayout()
        pub_row.setSpacing(SPACE["sm"])
        self.generate_button = make_button("临时生成密钥对", "primary", self._temp_keypair)
        pub_row.addWidget(self.generate_button)
        pub_row.addStretch(1)
        pub_holder = QWidget()
        pub_holder.setLayout(pub_row)
        key_card.add(pub_holder)

        self.key_status = self._message_label("尚未载入密钥")
        key_card.add(self.key_status)
        key_card.add(hint("公钥 (A, b) 存 .lwepub，用于加密，放在左边加密卡顶部；"
                          "私钥 s 存 .lwepk，用于解密，放在右边解密卡顶部。"
                          "两个文件分开保存，公钥可以发给别人，私钥不要发。临时生成的密钥对不会落盘；"
                          "要长期使用请先在「创建 LWE 密钥」页分别保存两个文件。"
                          "公钥、私钥路径变化或口令变化时会自动载入，点「加密」「解密」时若还没载入"
                          "也会先自动载入，失败原因显示在这张卡片和对应操作的状态里。"))

        self.encrypt_card = Card("加密文件（夹）")
        encrypt_card = self.encrypt_card
        self.pub_field = PathField("公钥文件（.lwepub）", file_filter=PUBLIC_FILTER)
        self.pub_field.set_path(lattice.default_public_path())
        encrypt_card.add(self.pub_field)

        self.enc_target = TargetPicker("待加密")
        encrypt_card.add(self.enc_target)

        self.size_choice = QComboBox()
        self.size_choice.addItems(lattice.FILE_SIZE_CHOICES)
        encrypt_card.add(labeled_row("加密大小", self.size_choice))
        encrypt_card.add(hint("1 单位 = 16 字节。只加密开头时，剩下的内容以明文写在密文后面，"
                              "解密时自动还原。"))

        self.custom_units = QLineEdit("1")
        self.custom_units.setPlaceholderText("单位数")
        self.custom_row = labeled_row("自定义单位数", self.custom_units)
        encrypt_card.add(self.custom_row)

        self.zebra_holder = self._build_zebra()
        encrypt_card.add(self.zebra_holder)

        self.delete_origin = QCheckBox("加密完成后删除原文件")
        encrypt_card.add(self.delete_origin)

        encrypt_row = QHBoxLayout()
        encrypt_row.setSpacing(SPACE["sm"])
        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        encrypt_row.addWidget(self.encrypt_button)
        encrypt_row.addWidget(make_button("重置", "ghost", self._clear_encrypt))
        encrypt_row.addStretch(1)
        encrypt_holder = QWidget()
        encrypt_holder.setLayout(encrypt_row)
        encrypt_card.add(encrypt_holder)

        self.enc_bar = QProgressBar()
        self.enc_bar.setVisible(False)
        encrypt_card.add(self.enc_bar)
        self.enc_status = self._message_label("等待开始")
        encrypt_card.add(self.enc_status)
        encrypt_card.add(hint("单个文件输出到同目录的 <原名>.lwefile；文件夹只取第一层，"
                              "输出到该文件夹下新建的 LWE_Encrypted 里，子文件夹不递归。"))

        self.decrypt_card = Card("解密文件（夹）")
        decrypt_card = self.decrypt_card
        self.sec_field = PathField("私钥文件（.lwepk）", file_filter=SECRET_FILTER)
        self.sec_field.set_path(lattice.default_secret_path())
        decrypt_card.add(self.sec_field)
        self.sec_password = QLineEdit()
        self.sec_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.sec_password.setPlaceholderText("私钥带口令时填写")
        decrypt_card.add(labeled_row("私钥口令", self.sec_password))

        self.dec_target = TargetPicker("待解密")
        decrypt_card.add(self.dec_target)
        self.delete_cipher = QCheckBox("解密完成后删除密文文件")
        decrypt_card.add(self.delete_cipher)

        decrypt_row = QHBoxLayout()
        decrypt_row.setSpacing(SPACE["sm"])
        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        decrypt_row.addWidget(self.decrypt_button)
        decrypt_row.addWidget(make_button("重置", "ghost", self._clear_decrypt))
        decrypt_row.addStretch(1)
        decrypt_holder = QWidget()
        decrypt_holder.setLayout(decrypt_row)
        decrypt_card.add(decrypt_holder)

        self.dec_bar = QProgressBar()
        self.dec_bar.setVisible(False)
        decrypt_card.add(self.dec_bar)
        self.dec_status = self._message_label("等待开始")
        decrypt_card.add(self.dec_status)

        self.decrypt_actions = DecryptActions(
            say=lambda text, color=None: self._say(self.dec_status, text, color),
            write_log=self._write_log)
        self.open_button = self.decrypt_actions.open_button
        self.burn_button = self.decrypt_actions.burn_button
        decrypt_card.add(self.decrypt_actions)
        decrypt_card.add(hint("单个 .lwefile 还原到同目录的 <原名>_LWE_Decrypted.<后缀>，不会盖掉原文件；"
                              "文件夹只取第一层的 .lwefile，输出到 LWE_Decrypted 里。私钥不匹配或"
                              "文件被改动时 AES-GCM 会报错，不会输出半份明文。"
                              "「阅后即焚」只删除刚解密出来的明文，密文文件会保留。"))

        encrypt_card.body.addStretch(1)
        decrypt_card.body.addStretch(1)
        self.add_columns(encrypt_card, decrypt_card)

        log_card = self.add_card("结果日志")
        self.log = TextArea(150, read_only=True)
        log_card.add(self.log)
        log_row = QHBoxLayout()
        log_row.addWidget(make_button("清空日志", "ghost", self.log.clear))
        log_row.addStretch(1)
        log_holder = QWidget()
        log_holder.setLayout(log_row)
        log_card.add(log_holder)
        log_card.add(hint("密文文件头依次是：magic「LWEF1」、4 字节头部长度、UTF-8 JSON"
                          "（方案、版本、n/m/q/sigma、分块大小、原始字节数、nonce）、"
                          "KEM 密文、若干分块（长度 + 密文 + 16 字节 tag）。完整文件用 version 1，"
                          "部分加密和斑马线用 version 2，头部另有加密范围 segments、单位数和斑马线参数。"))

        self.pub_field.edit.textChanged.connect(self._public_path_changed)
        self.sec_field.edit.textChanged.connect(self._secret_path_changed)
        self.sec_password.textChanged.connect(self._secret_password_changed)
        self.size_choice.currentTextChanged.connect(self._sync_size)
        self.zebra_unit.currentIndexChanged.connect(self._sync_zebra_unit)
        self.encrypt_progress.connect(self._on_encrypt_progress)
        self.decrypt_progress.connect(self._on_decrypt_progress)
        self._sync_size()
        self._sync_zebra_unit()

    def _message_label(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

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
        grid.addWidget(self._grid_label("× %d 字节" % lattice.ZEBRA_UNIT_BYTES), 2, 2)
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

    def _sync_size(self, *_):
        choice = self.size_choice.currentText()
        self.custom_row.setVisible(choice == lattice.CUSTOM_UNITS)
        self.zebra_holder.setVisible(choice == lattice.ZEBRA)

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
        return lattice.ZebraParams(begin, width, number, end)

    def _write_log(self, text):
        self.log.appendPlainText(text)

    def _apply_public(self, params, keys, source):
        self.params = params
        self.public = keys
        self.secret = None
        shape = "旧格式 .lwekey，已剔除 s" if keys.get("legacy") else "新格式 .lwepub，不含 s"
        self._say(self.key_status,
                  "当前公钥：%s（%s；%s）。加密用 A、b，解密还要单独载入私钥。"
                  % (params.summary(), source, shape), C.success)

    def _apply_secret(self, params, keys, source):
        self.params = params
        self.secret = keys["s"]
        self._say(self.key_status,
                  "当前私钥：%s（%s）。s 只用于解密，加密用公钥。"
                  % (params.summary(), source), C.success)

    def _apply_keypair(self, params, keys, source):
        self.params = params
        self.public = keys
        self.secret = keys["s"]
        self._say(self.key_status,
                  "当前密钥：%s（%s）。加密用 A、b，解密用 s。"
                  % (params.summary(), source), C.success)

    def _set_busy(self, busy, action=None):
        self._busy = busy
        for button in (self.generate_button, self.encrypt_button, self.decrypt_button):
            button.setEnabled(not busy)
        if not busy:
            self.encrypt_button.setText("加密")
            self.decrypt_button.setText("解密")
        elif action in ("加密", "解密"):
            target = self.encrypt_button if action == "加密" else self.decrypt_button
            target.setText(action + "中…")

    def _public_path_changed(self, *_):
        if not self.pub_field.path():
            self._public_dirty = False
            return
        self._public_dirty = True
        self._load_public()

    def _secret_path_changed(self, *_):
        if not self.sec_field.path():
            self._secret_dirty = False
            return
        self._secret_dirty = True
        self._load_secret()

    def _secret_password_changed(self, *_):
        if not self.sec_field.path():
            return
        self._secret_dirty = True
        self._load_secret()

    def _load_public(self):
        path = self.pub_field.path()
        error = ""
        if not path:
            error = "请先填写公钥文件（.lwepub）的位置"
        elif path.lower().endswith(lattice.SECRET_EXT):
            error = "加密只需要公钥：这是私钥文件（.lwepk），请选择 .lwepub"
        else:
            try:
                params, keys = lattice.load_public(path)
            except (OSError, ValueError) as exc:
                error = "载入失败：%s" % exc
        if error:
            self.public = None
            self._say(self.key_status, error, C.danger)
            return False
        self._apply_public(params, keys, "来自 " + path)
        self._public_dirty = False
        if keys.get("legacy"):
            self._say(self.key_status,
                      "已载入旧格式 .lwekey，私钥 s 已丢弃，只保留 A、b；"
                      "这是旧格式，建议重新导出为 .lwepub。", C.warning)
        return True

    def _load_secret(self):
        path = self.sec_field.path()
        error = ""
        if not path:
            error = "请先填写私钥文件（.lwepk）的位置"
        elif path.lower().endswith(lattice.PUBLIC_EXT):
            error = "解密需要私钥：这是公钥文件（.lwepub），请选择 .lwepk"
        else:
            try:
                params, keys = lattice.load_secret(path, password=self.sec_password.text())
            except (OSError, ValueError) as exc:
                error = "载入失败：%s" % exc
        if error:
            self.secret = None
            self._say(self.key_status, error, C.danger)
            return False
        self._apply_secret(params, keys, "来自 " + path)
        self._secret_dirty = False
        return True

    def _temp_keypair(self):
        if self._busy:
            return
        self._set_busy(True)
        self._say(self.key_status, "正在临时生成密钥对…")

        def work():
            params = lattice.LweParams(lattice.DEFAULT_N, lattice.DEFAULT_M,
                                       lattice.DEFAULT_Q, lattice.DEFAULT_SIGMA)
            started = time.perf_counter()
            keys = lattice.keygen(params)
            return params, keys, (time.perf_counter() - started) * 1000.0

        run_async(self, work, self._temp_generated)

    def _temp_generated(self, result, error):
        self._set_busy(False)
        if error is not None:
            self._say(self.key_status, "生成失败：%s" % error, C.danger)
            return
        params, keys, elapsed = result
        self._apply_keypair(params, keys, "临时生成，未落盘")
        self._say(self.key_status,
                  "临时密钥对已就绪：%s；生成耗时 %.1f ms。"
                  % (params.summary(), elapsed), C.success)

    def _encrypt(self):
        if self._busy:
            return
        if (self._public_dirty or self.public is None) and self.pub_field.path():
            if not self._load_public():
                self._say(self.enc_status, self.key_status.text(), C.danger)
                return
        if self.params is None or self.public is None:
            if self.secret is not None:
                self._say(self.enc_status,
                          "加密只需要公钥：当前只载入了私钥，请载入 .lwepub，"
                          "或点「临时生成密钥对」", C.danger)
            else:
                self._say(self.enc_status,
                          "请先载入公钥（.lwepub），或点「临时生成密钥对」", C.danger)
            return
        target = self.enc_target.path()
        if not target:
            self._say(self.enc_status, "请先选择要加密的文件或文件夹", C.danger)
            return
        try:
            size_choice = self.size_choice.currentText()
            custom = None
            if size_choice == lattice.CUSTOM_UNITS:
                text = self.custom_units.text().strip()
                if not text.isdigit() or int(text) < 1:
                    raise ValueError("自定义单位数应为正整数")
                custom = int(text)
            zebra = self._zebra_params() if size_choice == lattice.ZEBRA else None
        except ValueError as exc:
            self._say(self.enc_status, "加密失败：%s" % exc, C.danger)
            return
        params, public = self.params, self.public
        folder = self.enc_target.is_folder()
        delete_origin = self.delete_origin.isChecked()
        self._set_busy(True, "加密")
        self.enc_bar.setVisible(True)
        self.enc_bar.setRange(0, 0)
        self._say(self.enc_status, "正在加密…")

        def work():
            return encrypt_target(
                params, public, target, folder, delete_origin=delete_origin,
                size_choice=size_choice, custom_units=custom, zebra=zebra,
                on_file=lambda done, total, name: self.encrypt_progress.emit(done, total, name))

        run_async(self, work, self._on_encrypted)

    def _decrypt(self):
        if self._busy:
            return
        if (self._secret_dirty or self.secret is None) and self.sec_field.path():
            if not self._load_secret():
                self._say(self.dec_status, self.key_status.text(), C.danger)
                return
        if self.secret is None:
            if self.public is not None:
                self._say(self.dec_status,
                          "解密只需要私钥：当前只载入了公钥，请载入 .lwepk", C.danger)
            else:
                self._say(self.dec_status,
                          "请先载入私钥（.lwepk），或点「临时生成密钥对」", C.danger)
            return
        target = self.dec_target.path()
        if not target:
            self._say(self.dec_status, "请先选择要解密的文件或文件夹", C.danger)
            return
        secret = self.secret
        folder = self.dec_target.is_folder()
        delete_cipher = self.delete_cipher.isChecked()
        self._decrypt_folder = folder
        self.decrypt_actions.clear()
        self._set_busy(True, "解密")
        self.dec_bar.setVisible(True)
        self.dec_bar.setRange(0, 0)
        self._say(self.dec_status, "正在解密…")

        def work():
            return decrypt_target(
                secret, target, folder, delete_cipher=delete_cipher,
                on_file=lambda done, total, name: self.decrypt_progress.emit(done, total, name))

        run_async(self, work, self._on_decrypted)

    def _show_progress(self, bar, status, done, total, name, action):
        if total <= 1:
            bar.setRange(0, 0)          # 单文件没有可量化的进度，用忙碌条
        else:
            bar.setRange(0, total)
            bar.setValue(done)
        self._say(status, "正在%s %d/%d：%s" % (action, done + 1, total, name))

    def _on_encrypt_progress(self, done, total, name):
        self._show_progress(self.enc_bar, self.enc_status, done, total, name, "加密")

    def _on_decrypt_progress(self, done, total, name):
        self._show_progress(self.dec_bar, self.dec_status, done, total, name, "解密")

    def _format(self, outcome, action):
        if not outcome.ok:
            return "[%s失败] %s：%s" % (action, outcome.name, outcome.detail)
        return "[%s成功] %s → %s（%s）" % (action, outcome.name,
                                          outcome.output, outcome.detail)

    def _finish(self, result, error, bar, status, action):
        self._set_busy(False)
        bar.setVisible(False)
        bar.setRange(0, 0)
        if error is not None:
            self._say(status, "%s失败：%s" % (action, error), C.danger)
            self._write_log("%s中断：%s" % (action, error))
            return
        outcomes, out_dir = result
        failed = [item for item in outcomes if not item.ok]
        for outcome in outcomes:
            self._write_log(self._format(outcome, action))
        self._write_log("输出目录：%s" % out_dir)
        message = "%s完成：%d 个成功，%d 个失败。" % (
            action, len(outcomes) - len(failed), len(failed))
        self._say(status, message, C.warning if failed else C.success)
        if action == "解密":
            self._set_decrypt_result(outcomes, out_dir)

    def _set_decrypt_result(self, outcomes, out_dir):
        files = [item.output for item in outcomes if item.ok]
        if not files:
            self.decrypt_actions.clear()
            return
        mode = "folder" if self._decrypt_folder else "file"
        path = out_dir if self._decrypt_folder else files[0]
        self.decrypt_actions.set_result(mode, path, files)

    def _open_result(self):
        self.decrypt_actions.open_result()

    def _burn(self):
        self.decrypt_actions.burn()

    def _on_encrypted(self, result, error):
        self._finish(result, error, self.enc_bar, self.enc_status, "加密")

    def _on_decrypted(self, result, error):
        self._finish(result, error, self.dec_bar, self.dec_status, "解密")

    def _clear_encrypt(self):
        self.enc_target.clear()
        self.enc_bar.setVisible(False)
        self._say(self.enc_status, "等待开始")

    def _clear_decrypt(self):
        self.dec_target.clear()
        self.dec_bar.setVisible(False)
        self.decrypt_actions.clear()
        self._say(self.dec_status, "等待开始")
