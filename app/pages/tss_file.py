# -*- coding: utf-8 -*-
"""门限文件（夹）加解密页：文件输出 .tdec，文件夹只处理第一层并加固定后缀。"""
import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
    QWidget,
)

from app.core import threshold as tss
from app.pages.aes_file import TargetPicker, labeled_row, page_qss
from app.pages.base import PageBase
from app.pages.tss_common import SharePanel
from app.tasks import run_async
from app.theme import C, SPACE
from app.widgets import Card, TextArea, hint, make_button

ENCRYPTED_SUFFIX = "_TSS_Encrypted"
DECRYPTED_SUFFIX = "_TSS_Decrypted"


# ─────────────────────── 落盘辅助（与原版同名逻辑） ───────────────────────

def read_bytes(path):
    try:
        with open(path, "rb") as stream:
            return stream.read()
    except OSError as exc:
        raise RuntimeError("无法读取文件 %s：%s" % (os.path.basename(path), exc))


def write_bytes(path, data):
    try:
        with open(path, "wb") as stream:
            stream.write(data)
    except OSError as exc:
        raise RuntimeError("无法写入文件 %s：%s" % (os.path.basename(path), exc))


def read_package(path):
    try:
        with open(path, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise RuntimeError("无法读取文件 %s：%s" % (os.path.basename(path), exc))
    try:
        return tss.package_from_bytes(raw)
    except ValueError as exc:
        raise RuntimeError("%s 不是合法的门限密文：%s" % (os.path.basename(path), exc))


def write_package(path, document):
    try:
        raw = tss.package_to_bytes(document)
    except ValueError as exc:
        raise RuntimeError("无法打包门限密文：%s" % exc)
    try:
        with open(path, "wb") as stream:
            stream.write(raw)
    except OSError as exc:
        raise RuntimeError("无法写入文件 %s：%s" % (os.path.basename(path), exc))


def free_path(path):
    """还原时不覆盖已有文件：被占用就在扩展名前加 _TSS_Decrypted。"""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    candidate = stem + DECRYPTED_SUFFIX + ext
    index = 1
    while os.path.exists(candidate):
        candidate = "%s%s(%d)%s" % (stem, DECRYPTED_SUFFIX, index, ext)
        index += 1
    return candidate


def folder_output_dir(folder, suffix):
    folder = folder.rstrip("\\/")
    parent = os.path.dirname(os.path.abspath(folder))
    name = os.path.basename(folder)
    # 解密 docs_TSS_Encrypted 时输出 docs_TSS_Decrypted，而不是再叠一层后缀
    if suffix == DECRYPTED_SUFFIX and name.endswith(ENCRYPTED_SUFFIX):
        name = name[:-len(ENCRYPTED_SUFFIX)]
    return os.path.join(parent, name + suffix)


def first_level_files(folder):
    return sorted(name for name in os.listdir(folder)
                  if os.path.isfile(os.path.join(folder, name)))


def restore_name(document, fallback):
    name = document.get("name")
    if not isinstance(name, str) or not name.strip():
        name = fallback
        if name.lower().endswith(tss.PACKAGE_SUFFIX):
            name = name[:-len(tss.PACKAGE_SUFFIX)]
    name = os.path.basename(name.strip())
    if name in ("", ".", ".."):
        name = "restored_" + fallback
    return name


def reveal_path(path):
    target = os.path.abspath(path)
    folder = target if os.path.isdir(target) else os.path.dirname(target)
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    os.startfile(folder)


def encrypt_file(path, public_key, size_choice=tss.FULL_FILE, custom_units=None, zebra=None):
    """加密单个文件，输出同目录的 <名字>.tdec；包内记录原文件名供解密还原。"""
    package = tss.encrypt_data(public_key, read_bytes(path), size_choice=size_choice,
                               custom_units=custom_units, zebra=zebra)
    if not package.get("ok"):
        raise RuntimeError("加密失败：%s" % package.get("error", "未知原因"))
    package["name"] = os.path.basename(path)
    target = path + tss.PACKAGE_SUFFIX
    write_package(target, package)
    return target


def encrypt_folder(folder, public_key, step=None, size_choice=tss.FULL_FILE,
                   custom_units=None, zebra=None):
    """只处理第一层文件，输出到 <文件夹名>_TSS_Encrypted 子目录并保持文件名。"""
    folder = folder.rstrip("\\/")
    output_dir = folder_output_dir(folder, ENCRYPTED_SUFFIX)
    os.makedirs(output_dir, exist_ok=True)
    names = first_level_files(folder)
    for index, name in enumerate(names, 1):
        if step is not None:
            step(index - 1, len(names), name)
        package = tss.encrypt_data(public_key, read_bytes(os.path.join(folder, name)),
                                   size_choice=size_choice, custom_units=custom_units,
                                   zebra=zebra)
        if not package.get("ok"):
            raise RuntimeError("%s 加密失败：%s" % (name, package.get("error", "未知原因")))
        package["name"] = name
        write_package(os.path.join(output_dir, name), package)
    return output_dir, names


def decrypt_file(path, shares, delete_cipher=False, warnings=None):
    """解密单个 .tdec，还原到原文件旁；明文写出成功后才按需删除密文。"""
    document = read_package(path)
    result = tss.decrypt_data(document, shares)
    if not result.get("ok"):
        raise RuntimeError("解密失败：%s" % result.get("error", "未知原因"))
    name = restore_name(document, os.path.basename(path))
    target = free_path(os.path.join(os.path.dirname(os.path.abspath(path)), name))
    write_bytes(target, result["data"])
    if delete_cipher:
        try:
            os.remove(path)
        except OSError as exc:
            if warnings is not None:
                warnings.append("密文删除失败：%s（%s）" % (os.path.basename(path), exc))
    return target


def decrypt_folder(folder, shares, step=None, delete_cipher=False, warnings=None):
    """解密加密后的文件夹，输出到 <文件夹名>_TSS_Decrypted，返回（目录, 成功列表, 失败列表）。"""
    folder = folder.rstrip("\\/")
    output_dir = folder_output_dir(folder, DECRYPTED_SUFFIX)
    os.makedirs(output_dir, exist_ok=True)
    names = first_level_files(folder)
    written = []
    skipped = []
    for index, name in enumerate(names, 1):
        if step is not None:
            step(index - 1, len(names), name)
        source = os.path.join(folder, name)
        try:
            document = read_package(source)
            result = tss.decrypt_data(document, shares)
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "未知原因"))
            target = os.path.join(output_dir, restore_name(document, name))
            write_bytes(target, result["data"])
        except Exception as exc:      # noqa: BLE001 - 单个文件失败不影响其余文件
            skipped.append("%s（%s）" % (name, exc))
            continue
        written.append(target)
        if delete_cipher:
            try:
                os.remove(source)
            except OSError as exc:
                if warnings is not None:
                    warnings.append("%s（密文删除失败：%s）" % (name, exc))
    return output_dir, written, skipped


# ─────────────────────── 页面 ───────────────────────

class TssFilePage(PageBase):
    encrypt_progress = Signal(int, int, str)   # 已完成个数、总数、当前文件名
    decrypt_progress = Signal(int, int, str)

    def __init__(self):
        super().__init__(
            "文件（夹）加解密",
            "用组公钥加密文件或文件夹；可选完整文件、只加密开头若干单位或斑马线，"
            "密文头记录版本与加密范围。单个文件输出 <名字>.tdec，文件夹只处理第一层并输出 "
            "<名字>_TSS_Encrypted，解密至少需要 t 份份额。")
        self.setStyleSheet(page_qss())

        self._busy = False
        self._last_result = None
        self._plain_files = []
        self.panel = SharePanel()
        self.add_widget(self.panel)

        row = QHBoxLayout()
        row.setSpacing(SPACE["md"])
        encrypt_card = Card("① 加密文件 / 文件夹")
        decrypt_card = Card("② 解密文件 / 文件夹")
        row.addWidget(encrypt_card, 1)
        row.addWidget(decrypt_card, 1)
        self.add_layout(row)

        # ───────────── 加密 ─────────────

        self.enc_target = TargetPicker("待加密")
        encrypt_card.add(self.enc_target)

        self.size_choice = QComboBox()
        self.size_choice.addItems(tss.FILE_SIZE_CHOICES)
        encrypt_card.add(labeled_row("加密大小", self.size_choice))
        encrypt_card.add(hint("1 单位 = 16 字节。只加密开头时，剩下的内容保持明文写在密文里，"
                              "解密时按头部记录的加密范围自动还原。"))

        self.custom_units = QLineEdit("1")
        self.custom_units.setPlaceholderText("单位数")
        self.custom_row = labeled_row("自定义单位数", self.custom_units)
        encrypt_card.add(self.custom_row)

        self.zebra_holder = self._build_zebra()
        encrypt_card.add(self.zebra_holder)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.encrypt_button = make_button("加密", "primary", self._encrypt)
        actions.addWidget(self.encrypt_button)
        actions.addWidget(make_button("重置", "ghost", self._reset_encrypt))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        encrypt_card.add(action_holder)

        self.enc_bar = QProgressBar()
        self.enc_bar.setVisible(False)
        encrypt_card.add(self.enc_bar)
        self.enc_status = self._message_label("文件输出 <名字>.tdec；文件夹只处理第一层，输出 <名字>_TSS_Encrypted")
        encrypt_card.add(self.enc_status)
        encrypt_card.add(hint("加密前会把整个文件读进内存，特别大的文件请先分卷；"
                              "子文件夹不会被递归处理。完整文件沿用 version 1 的 JSON 密文，"
                              "部分加密和斑马线用 version 2，头部记录加密区间与参数，"
                              "未加密的区间保持明文。"))

        # ───────────── 解密 ─────────────

        self.dec_target = TargetPicker("待解密")
        decrypt_card.add(self.dec_target)

        self.delete_cipher = QCheckBox("解密完成后删除密文文件")
        decrypt_card.add(self.delete_cipher)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.decrypt_button = make_button("解密", "primary", self._decrypt)
        actions.addWidget(self.decrypt_button)
        actions.addWidget(make_button("重置", "ghost", self._reset_decrypt))
        actions.addStretch(1)
        action_holder = QWidget()
        action_holder.setLayout(actions)
        decrypt_card.add(action_holder)

        self.dec_bar = QProgressBar()
        self.dec_bar.setVisible(False)
        decrypt_card.add(self.dec_bar)
        self.dec_status = self._message_label("文件还原到原文件旁，文件夹输出 <名字>_TSS_Decrypted")
        decrypt_card.add(self.dec_status)

        result_row = QHBoxLayout()
        result_row.setSpacing(SPACE["sm"])
        result_row.addWidget(make_button("打开结果所在文件夹", "ghost", self._open_result))
        result_row.addWidget(make_button("阅后即焚", "ghost", self._burn))
        result_row.addStretch(1)
        result_holder = QWidget()
        result_holder.setLayout(result_row)
        decrypt_card.add(result_holder)
        decrypt_card.add(hint("「阅后即焚」只删除刚解密出来的明文，密文文件会保留。"
                              "勾选「解密完成后删除密文文件」后，只在单个文件解密并写出明文成功后"
                              "才删除对应密文；失败的文件保留。"))

        # ───────────── 日志 ─────────────

        log_card = Card("处理日志")
        self.log = TextArea(140, read_only=True)
        log_card.add(self.log)
        log_actions = QHBoxLayout()
        log_actions.addWidget(make_button("清空日志", "ghost", self.log.clear))
        log_actions.addStretch(1)
        log_holder = QWidget()
        log_holder.setLayout(log_actions)
        log_card.add(log_holder)
        self.add_widget(log_card)

        self.size_choice.currentTextChanged.connect(self._sync_size)
        self.zebra_unit.currentIndexChanged.connect(self._sync_zebra_unit)
        self._sync_size()
        self._sync_zebra_unit()
        self.encrypt_progress.connect(self._on_encrypt_progress)
        self.decrypt_progress.connect(self._on_decrypt_progress)

    # ───────────── 界面状态 ─────────────

    def _message_label(self, text=""):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: %s;" % C.text_muted)
        return label

    def _say(self, label, text, color=None):
        label.setText(text)
        label.setStyleSheet("color: %s;" % (color or C.text_muted))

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

    def _on_encrypt_progress(self, done, total, name):
        self._show_progress(self.enc_bar, self.enc_status, done, total, name, "加密")

    def _on_decrypt_progress(self, done, total, name):
        self._show_progress(self.dec_bar, self.dec_status, done, total, name, "解密")

    def _write_log(self, text):
        self.log.appendPlainText(text)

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
        grid.addWidget(self._grid_label("× %d 字节" % tss.ZEBRA_UNIT_BYTES), 2, 2)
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
        self.custom_row.setVisible(choice == tss.CUSTOM_UNITS)
        self.zebra_holder.setVisible(choice == tss.ZEBRA)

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
        return tss.ZebraParams(begin, width, number, end)

    # ───────────── 加密 ─────────────

    def _encrypt(self):
        public_key = self.panel.public_key()
        if not public_key:
            self._say(self.enc_status,
                      "加密失败：请先使用上方「使用刚生成的份额」，或导入份额文件取得组公钥",
                      C.danger)
            return
        target = self.enc_target.path()
        folder = self.enc_target.is_folder()
        if not target:
            self._say(self.enc_status, "加密失败：请先选择要加密的文件或文件夹", C.danger)
            return
        if folder and not os.path.isdir(target):
            self._say(self.enc_status, "加密失败：选择的文件夹不存在：%s" % target, C.danger)
            return
        if not folder and not os.path.isfile(target):
            self._say(self.enc_status, "加密失败：选择的文件不存在：%s" % target, C.danger)
            return
        try:
            size_choice = self.size_choice.currentText()
            custom = None
            if size_choice == tss.CUSTOM_UNITS:
                text = self.custom_units.text().strip()
                if not text.isdigit() or int(text) < 1:
                    raise ValueError("自定义单位数应为正整数")
                custom = int(text)
            zebra = self._zebra_params() if size_choice == tss.ZEBRA else None
        except ValueError as exc:
            self._say(self.enc_status, "加密失败：%s" % exc, C.danger)
            return

        self._set_busy(True, "加密")
        self.enc_bar.setVisible(True)
        self.enc_bar.setRange(0, 0)
        self._say(self.enc_status, "正在加密…")

        def work():
            if folder:
                output_dir, names = encrypt_folder(
                    target, public_key,
                    lambda done, total, name: self.encrypt_progress.emit(done, total, name),
                    size_choice=size_choice, custom_units=custom, zebra=zebra)
                return {"mode": "folder", "target": output_dir, "count": len(names)}
            return {"mode": "file",
                    "target": encrypt_file(target, public_key, size_choice=size_choice,
                                           custom_units=custom, zebra=zebra),
                    "count": 1}

        run_async(self, work, self._on_encrypted)

    def _on_encrypted(self, result, error):
        self._set_busy(False)
        self.enc_bar.setVisible(False)
        if error is not None:
            self._say(self.enc_status, "加密失败：%s" % error, C.danger)
            self._write_log("加密失败：%s" % error)
            return
        if result["mode"] == "folder":
            line = "已加密 %d 个文件到：%s" % (result["count"], result["target"])
        else:
            line = "已加密 1 个文件到：%s" % result["target"]
        self._last_result = {"mode": result["mode"], "path": result["target"]}
        self._plain_files = []
        self._say(self.enc_status, line, C.success)
        self._write_log(line)

    # ───────────── 解密 ─────────────

    def _decrypt(self):
        reason = self.panel.shortage()
        if reason:
            self._say(self.dec_status, "解密失败：%s" % reason, C.danger)
            return
        target = self.dec_target.path()
        folder = self.dec_target.is_folder()
        if not target:
            self._say(self.dec_status, "解密失败：请先选择要解密的密文文件或加密文件夹", C.danger)
            return
        if folder and not os.path.isdir(target):
            self._say(self.dec_status, "解密失败：选择的文件夹不存在：%s" % target, C.danger)
            return
        if not folder and not os.path.isfile(target):
            self._say(self.dec_status, "解密失败：选择的文件不存在：%s" % target, C.danger)
            return

        shares = self.panel.selected_shares()
        delete_cipher = self.delete_cipher.isChecked()
        self._set_busy(True, "解密")
        self.dec_bar.setVisible(True)
        self.dec_bar.setRange(0, 0)
        self._say(self.dec_status, "正在解密…")

        def work():
            warnings = []
            if folder:
                output_dir, written, skipped = decrypt_folder(
                    target, shares,
                    lambda done, total, name: self.decrypt_progress.emit(done, total, name),
                    delete_cipher=delete_cipher, warnings=warnings)
                return {"mode": "folder", "target": output_dir, "count": len(written),
                        "skipped": skipped, "files": list(written), "warnings": warnings}
            restored = decrypt_file(target, shares, delete_cipher=delete_cipher,
                                    warnings=warnings)
            return {"mode": "file", "target": restored, "count": 1,
                    "skipped": [], "files": [restored], "warnings": warnings}

        run_async(self, work, self._on_decrypted)

    def _on_decrypted(self, result, error):
        self._set_busy(False)
        self.dec_bar.setVisible(False)
        if error is not None:
            self._say(self.dec_status, "解密失败：%s" % error, C.danger)
            self._write_log("解密失败：%s" % error)
            return
        count = result["count"]
        skipped = result["skipped"]
        warnings = result.get("warnings") or []
        if result["mode"] == "folder":
            line = "已解密 %d 个文件到：%s" % (count, result["target"])
        else:
            line = "已解密 1 个文件到：%s" % result["target"]
        if skipped:
            line += "，%d 个跳过" % len(skipped)
        if warnings:
            line += "，%d 个密文删除失败" % len(warnings)
        self._last_result = {"mode": result["mode"], "path": result["target"]}
        self._plain_files = list(result.get("files") or [])
        self._say(self.dec_status, line, C.warning if (skipped or warnings) else C.success)
        self._write_log(line)
        for item in skipped:
            self._write_log("跳过：" + item)
        for item in warnings:
            self._write_log("提示：" + item)

    # ───────────── 结果操作 ─────────────

    def _open_result(self):
        if not self._last_result:
            self._say(self.dec_status, "还没有结果：先完成一次加密或解密，再来打开结果所在的文件夹",
                      C.warning)
            return
        try:
            reveal_path(self._last_result["path"])
        except Exception as exc:      # noqa: BLE001 - 打开资源管理器失败原因直接给用户看
            self._say(self.dec_status, "打开失败：%s\n%s" % (self._last_result["path"], exc),
                      C.danger)

    def _burn(self):
        files = self._plain_files
        if not files:
            self._say(self.dec_status,
                      "没有可销毁的文件：这个按钮只删除刚解密出来的明文，请先完成一次文件或文件夹解密",
                      C.warning)
            return

        removed = []
        failed = []
        for path in files:
            try:
                if os.path.isfile(path):
                    os.remove(path)
                    removed.append(path)
            except OSError as exc:
                failed.append((path, str(exc)))

        self._plain_files = [path for path, _ in failed]
        info = self._last_result
        if (not failed and info and info.get("mode") == "folder"
                and os.path.isdir(info["path"])):
            try:
                if not os.listdir(info["path"]):
                    os.rmdir(info["path"])
            except OSError:
                pass

        line = "已销毁 %d 个刚解密的明文" % len(removed)
        if failed:
            line += "，%d 个删除失败" % len(failed)
        self._say(self.dec_status, line, C.danger if failed else C.success)
        self._write_log(line)
        for path, reason in failed:
            self._write_log("删除失败：%s（%s）" % (path, reason))

    # ───────────── 重置 ─────────────

    def _reset_encrypt(self):
        self.enc_target.clear()
        self.enc_bar.setVisible(False)
        self._say(self.enc_status, "文件输出 <名字>.tdec；文件夹只处理第一层，输出 <名字>_TSS_Encrypted")

    def _reset_decrypt(self):
        self.dec_target.clear()
        self.dec_bar.setVisible(False)
        self._say(self.dec_status, "文件还原到原文件旁，文件夹输出 <名字>_TSS_Decrypted")
