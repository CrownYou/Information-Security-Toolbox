# -*- coding: utf-8 -*-
"""读取帮助正文，不 import Qt。

正文随仓库自带：system_resource/HelpTexts.py。优先读本地副本；如果
只搬走了 app 目录，再回退到上一级目录的资源。
"""
import functools
import importlib.util
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOCAL_PATH = os.path.join(PROJECT_ROOT, "system_resource", "HelpTexts.py")
FALLBACK_PATH = os.path.join(os.path.dirname(PROJECT_ROOT), "system_resource", "HelpTexts.py")
SHARED_PATH = LOCAL_PATH if os.path.isfile(LOCAL_PATH) else FALLBACK_PATH


@functools.lru_cache(maxsize=1)
def load():
    """返回加载好的 HelpTexts 模块；找不到文件时抛 FileNotFoundError。"""
    spec = importlib.util.spec_from_file_location("xinan_shared_help_texts", SHARED_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
