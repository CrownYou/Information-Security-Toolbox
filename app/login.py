# -*- coding: utf-8 -*-
"""登录窗口：左侧品牌区，右侧密码表单。校验规则与原版一致。"""
import hashlib
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from app.icon import app_icon
from app.theme import C, SPACE
from app.widgets import make_button

SALT = "Promelan^Like_the2wind"
MAX_ATTEMPTS = 2


def project_dir():
    """PySide6 重构版所在目录。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir():
    """优先用重构版自带的 system_resource，没有就回落到原版目录。"""
    local = os.path.join(project_dir(), "system_resource")
    if os.path.isdir(local):
        return local
    return os.path.join(os.path.dirname(project_dir()), "system_resource")


def stored_hash_path():
    return os.path.join(resource_dir(), "check_enc.dll")


def read_stored_hash():
    try:
        with open(stored_hash_path(), "rb") as stream:
            return stream.read()
    except OSError:
        return b""


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("登录 · 信安工具箱")
        self.setWindowIcon(app_icon())
        self.setFixedSize(780, 430)
        self.setModal(True)
        self._attempts = 0

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_brand(), 4)
        root.addWidget(self._build_form(), 5)

    def _build_brand(self):
        frame = QFrame()
        frame.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #4338CA, stop:1 #7C3AED);")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(SPACE["xl"], SPACE["xl"], SPACE["xl"], SPACE["xl"])
        layout.setSpacing(SPACE["md"])

        logo = QLabel("信")
        logo.setFixedSize(54, 54)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            "background: rgba(255,255,255,0.18); color: white; border-radius: 14px;"
            "font-size: 22pt; font-weight: 600;")
        layout.addWidget(logo)
        layout.addSpacing(SPACE["sm"])

        title = QLabel("信安工具箱")
        title.setStyleSheet("color: white; font-size: 21pt; font-weight: 600;")
        layout.addWidget(title)

        sub = QLabel("Information Security Toolbox")
        sub.setStyleSheet("color: rgba(255,255,255,0.75); font-size: 9pt;")
        layout.addWidget(sub)
        layout.addSpacing(SPACE["lg"])

        for text in ("RSA / ECC / AES 加解密与签名",
                     "图片、视频、二维码隐写与水印",
                     "门限签名、纠错码、哈希校验"):
            item = QLabel("·  " + text)
            item.setStyleSheet("color: rgba(255,255,255,0.9);")
            layout.addWidget(item)

        layout.addStretch(1)
        footnote = QLabel("完全离线运行 · 数据不离开本机")
        footnote.setStyleSheet("color: rgba(255,255,255,0.65); font-size: 9pt;")
        layout.addWidget(footnote)
        return frame

    def _build_form(self):
        widget = QWidget()
        widget.setObjectName("LoginForm")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(SPACE["xl"] + 12, SPACE["xl"] + 12, SPACE["xl"] + 12, SPACE["lg"])
        layout.setSpacing(SPACE["sm"])

        greeting = QLabel("欢迎回来")
        greeting.setObjectName("H1")
        layout.addWidget(greeting)
        layout.addWidget(self._muted("请输入登录密码以使用信安工具箱"))
        layout.addSpacing(SPACE["lg"])

        label = QLabel("登录密码")
        label.setObjectName("SectionLabel")
        layout.addWidget(label)

        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("初始密码为空，直接登录即可")
        self.password.returnPressed.connect(self._submit)
        layout.addWidget(self.password)

        self.message = QLabel("")
        self.message.setStyleSheet("color: %s;" % C.danger)
        self.message.setFixedHeight(20)
        layout.addWidget(self.message)

        submit = make_button("登 录", "primary", self._submit)
        submit.setMinimumHeight(40)
        layout.addWidget(submit)
        layout.addWidget(self._muted("初始密码为空，直接点击登录即可"))
        layout.addStretch(1)
        return widget

    @staticmethod
    def _muted(text):
        label = QLabel(text)
        label.setObjectName("Muted")
        return label

    def _submit(self):
        if self._attempts >= MAX_ATTEMPTS:
            return
        expected = read_stored_hash()
        if not expected:
            self.message.setText("找不到密码文件 system_resource/check_enc.dll")
            self.password.setEnabled(False)
            return
        actual = hashlib.sha256((self.password.text() + SALT).encode("utf-8")).digest()
        if actual == expected:
            self.accept()
            return
        self._attempts += 1
        if self._attempts >= MAX_ATTEMPTS:
            self.message.setText("密码错误，尝试次数已用完")
            self.password.setEnabled(False)
        else:
            self.message.setText("密码错误，请再试一次")
            self.password.selectAll()
            self.password.setFocus()
