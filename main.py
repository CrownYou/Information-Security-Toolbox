# -*- coding: utf-8 -*-
"""信安工具箱 · PySide6 重构版入口。

直接运行：  python main.py
跳过登录：  python main.py --no-login
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from app.icon import app_icon, set_app_user_model_id
from app.login import LoginDialog
from app.shell import MainWindow
from app.styles import build_qss


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    set_app_user_model_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("信安工具箱")
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")
    app.setStyleSheet(build_qss())

    if "--no-login" not in argv:
        dialog = LoginDialog()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return 0

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
