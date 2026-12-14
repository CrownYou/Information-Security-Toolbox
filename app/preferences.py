# -*- coding: utf-8 -*-
"""用户偏好：QSettings 读写，跨启动保留。"""
from PySide6.QtCore import QSettings

ORGANIZATION = "信安工具箱"
APPLICATION = "PySide6重构版"
ALWAYS_ON_TOP_KEY = "window/always_on_top"


def store():
    return QSettings(ORGANIZATION, APPLICATION)


def always_on_top():
    value = store().value(ALWAYS_ON_TOP_KEY, False)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def set_always_on_top(enabled):
    preferences = store()
    preferences.setValue(ALWAYS_ON_TOP_KEY, bool(enabled))
    preferences.sync()
