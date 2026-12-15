# -*- coding: utf-8 -*-
"""LWE 文件（夹）加解密页：LWE-KEM 封装 32 字节会话密钥，再按 8 MiB 分块做 AES-256-GCM。"""
import os
import time
from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QWidget,
)

from app.core import lattice
from app.pages.aes_file import TargetPicker, labeled_row, page_qss
from app.pages.base import PageBase
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import PathField, TextArea, hint, make_button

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


def encrypt_target(params, public, target, folder, delete_origin=False, on_file=None):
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
            result = lattice.kem_encrypt_file(params, public, path, out_path)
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

        key_card = self.add_card("① 密钥")
        self.pub_field = PathField("公钥文件（.lwepub）", file_filter=PUBLIC_FILTER)
        self.pub_field.set_path(lattice.default_public_path())
        key_card.add(self.pub_field)

        pub_row = QHBoxLayout()
        pub_row.setSpacing(SPACE["sm"])
        self.load_public_button = make_button("载入公钥", "ghost", self._load_public)
        self.generate_button = make_button("临时生成密钥对", "primary", self._temp_keypair)
        pub_row.addWidget(self.load_public_button)
        pub_row.addWidget(self.generate_button)
        pub_row.addStretch(1)
        pub_holder = QWidget()
        pub_holder.setLayout(pub_row)
        key_card.add(pub_holder)

        self.sec_field = PathField("私钥文件（.lwepk）", file_filter=SECRET_FILTER)
        self.sec_field.set_path(lattice.default_secret_path())
        key_card.add(self.sec_field)
        self.sec_password = QLineEdit()
        self.sec_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.sec_password.setPlaceholderText("私钥带口令时填写")
        key_card.add(labeled_row("私钥口令", self.sec_password))

        sec_row = QHBoxLayout()
        sec_row.setSpacing(SPACE["sm"])
        self.load_secret_button = make_button("载入私钥", "ghost", self._load_secret)
        sec_row.addWidget(self.load_secret_button)
        sec_row.addStretch(1)
        sec_holder = QWidget()
        sec_holder.setLayout(sec_row)
        key_card.add(sec_holder)

        self.key_status = self._message_label("尚未载入密钥")
        key_card.add(self.key_status)
        key_card.add(hint("公钥 (A, b) 存 .lwepub，用于加密；私钥 s 存 .lwepk，用于解密。"
                          "两个文件分开保存，公钥可以发给别人，私钥不要发。临时生成的密钥对不会落盘；"
                          "要长期使用请先在「创建 LWE 密钥」页分别保存两个文件。"))

        encrypt_card = self.add_card("② 加密文件（夹）")
        self.enc_target = TargetPicker("待加密")
        encrypt_card.add(self.enc_target)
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

        decrypt_card = self.add_card("③ 解密文件（夹）")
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
        decrypt_card.add(hint("单个 .lwefile 还原到同目录的 <原名>_LWE_Decrypted.<后缀>，不会盖掉原文件；"
                              "文件夹只取第一层的 .lwefile，输出到 LWE_Decrypted 里。私钥不匹配或"
                              "文件被改动时 AES-GCM 会报错，不会输出半份明文。"))

        log_card = self.add_card("④ 结果日志")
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
                          "KEM 密文、若干分块（长度 + 密文 + 16 字节 tag）。"))

        self.pub_field.edit.textChanged.connect(self._public_path_changed)
        self.sec_field.edit.textChanged.connect(self._secret_path_changed)
        self.sec_password.textChanged.connect(self._secret_password_changed)
        self.encrypt_progress.connect(self._on_encrypt_progress)
        self.decrypt_progress.connect(self._on_decrypt_progress)

    def _message_label(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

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
        for button in (self.load_public_button, self.load_secret_button,
                       self.generate_button, self.encrypt_button, self.decrypt_button):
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
        if self._public_dirty and self.pub_field.path():
            if not self._load_public():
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
                on_file=lambda done, total, name: self.encrypt_progress.emit(done, total, name))

        run_async(self, work, self._on_encrypted)

    def _decrypt(self):
        if self._busy:
            return
        if self._secret_dirty and self.sec_field.path():
            if not self._load_secret():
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
            self.log.appendPlainText("%s中断：%s" % (action, error))
            return
        outcomes, out_dir = result
        failed = [item for item in outcomes if not item.ok]
        for outcome in outcomes:
            self.log.appendPlainText(self._format(outcome, action))
        self.log.appendPlainText("输出目录：%s" % out_dir)
        message = "%s完成：%d 个成功，%d 个失败。" % (
            action, len(outcomes) - len(failed), len(failed))
        self._say(status, message, C.warning if failed else C.success)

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
        self._say(self.dec_status, "等待开始")
