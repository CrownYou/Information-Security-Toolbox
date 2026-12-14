# -*- coding: utf-8 -*-
"""后台任务：在工作线程跑，回到界面线程回调。"""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    finished = Signal(object, object)   # (结果, 异常)


class _Task(QRunnable):
    def __init__(self, work):
        super().__init__()
        self._work = work
        self.signals = _Signals()

    def run(self):
        try:
            value = self._work()
        except Exception as exc:        # noqa: BLE001 - 边界统一转成对话框
            self.signals.finished.emit(None, exc)
        else:
            self.signals.finished.emit(value, None)


def run_async(owner, work, on_done):
    """在后台线程执行 work()，结束后在界面线程调用 on_done(value, error)。

    owner 用来持有信号对象，避免被垃圾回收。
    """
    task = _Task(work)
    task.signals.finished.connect(on_done)
    if not hasattr(owner, "_tasks"):
        owner._tasks = []
    owner._tasks.append(task)
    QThreadPool.globalInstance().start(task)
    return task
