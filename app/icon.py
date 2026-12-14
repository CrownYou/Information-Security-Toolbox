# -*- coding: utf-8 -*-
"""程序图标与 Windows 任务栏身份。"""
import ctypes
import os
import sys

from PySide6.QtGui import QIcon

APP_USER_MODEL_ID = "CrownYou.InformationSecurityToolbox"


def icon_path():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    local = os.path.join(root, "app", "assets", "快捷方式图标.ico")
    project_root = os.path.join(root, "快捷方式图标.ico")
    return local if os.path.isfile(local) else project_root


def app_icon():
    return QIcon(icon_path())


def set_app_user_model_id(app_id=APP_USER_MODEL_ID):
    """让 Windows 任务栏把进程识别为独立程序，而不是 python.exe。"""
    if sys.platform != "win32":
        return False
    try:
        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        return shell32.SetCurrentProcessExplicitAppUserModelID(app_id) == 0
    except (AttributeError, OSError):
        return False
