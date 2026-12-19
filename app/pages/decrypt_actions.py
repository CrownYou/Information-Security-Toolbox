# -*- coding: utf-8 -*-
"""文件（夹）解密结果的两个通用动作：打开结果所在文件夹、阅后即焚。"""
import os

from PySide6.QtWidgets import QHBoxLayout, QWidget

from app.theme import C, SPACE
from app.widgets import make_button


def reveal_path(path):
    """单文件打开所在文件夹，文件夹直接打开；路径已不存在时退回它的上一级目录。"""
    target = os.path.abspath(os.fspath(path))
    folder = target if os.path.isdir(target) else os.path.dirname(target)
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    os.startfile(folder)


class DecryptActions(QWidget):
    """记录一次解密的产出，提供打开目录与只删除本次明文的能力。"""

    def __init__(self, say, write_log, parent=None):
        super().__init__(parent)
        self._say = say
        self._write_log = write_log
        self._result = None
        self._plain_files = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["sm"])
        self.open_button = make_button("打开结果所在文件夹", "ghost", self.open_result)
        self.burn_button = make_button("阅后即焚", "ghost", self.burn)
        layout.addWidget(self.open_button)
        layout.addWidget(self.burn_button)
        layout.addStretch(1)
        self._sync()

    def _sync(self):
        self.open_button.setEnabled(self._result is not None)
        self.burn_button.setEnabled(bool(self._plain_files))

    def clear(self):
        self._result = None
        self._plain_files = []
        self._sync()

    def set_result(self, mode, path, files):
        self._result = {"mode": mode, "path": path}
        self._plain_files = [str(item) for item in files if item]
        self._sync()

    def open_result(self):
        if not self._result:
            self._say("还没有结果：先完成一次解密，再来打开结果所在的文件夹", C.warning)
            return
        try:
            reveal_path(self._result["path"])
        except Exception as exc:      # noqa: BLE001 - 打开资源管理器失败原因直接给用户看
            self._say("打开失败：%s\n%s" % (self._result["path"], exc), C.danger)

    def burn(self):
        files = self._plain_files
        if not files:
            self._say("没有可销毁的文件：这个按钮只删除刚解密出来的明文，请先完成一次文件或文件夹解密",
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

        self._plain_files = [path for path, _reason in failed]
        info = self._result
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
        self._say(line, C.danger if failed else C.success)
        self._write_log(line)
        for path, reason in failed:
            self._write_log("删除失败：%s（%s）" % (path, reason))
        self._sync()
