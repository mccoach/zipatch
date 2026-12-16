# -*- coding: utf-8 -*-

"""Excel任务的线程安全诊断事件与最新位置；不持有Tk或COM对象。"""

import sys
import traceback
from contextlib import contextmanager
from datetime import datetime
from queue import Empty, Queue
from threading import Lock
from time import monotonic

from services.excel_failure import ExcelTaskCancelled


class ExcelReadCancelled(ExcelTaskCancelled, ValueError):
    """用户取消读取；不是成功发布、程序故障或设置恢复成功证明。"""


class ExcelDiagnosticChannel:
    """完整阶段事件入队；高频位置仅按秒入队，最新位置始终可查询。"""

    def __init__(self, *, progress_sink=None):
        if progress_sink is not None and not callable(progress_sink):
            raise TypeError("Excel进度接收能力必须可调用")
        self._progress_sink = progress_sink
        self._queue = Queue()
        self._lock = Lock()
        self._started = monotonic()
        self._updated = self._started
        self._last_progress = self._started
        self._latest = "任务准备"
        self._ended = False

    def __call__(self, message, *, progress=False):
        if self._progress_sink is not None:
            # 全局记录消费实际事件，不受旧诊断队列节流影响。
            # 接收端只处理普通文字，不访问Tk或Excel。
            self._progress_sink(message)
        now = monotonic()
        with self._lock:
            self._latest = message
            self._updated = now
            if progress and now - self._last_progress < 1.0:
                return
            self._last_progress = now
            stamp = datetime.now().strftime("%H:%M:%S")
            self._queue.put(
                f"[{stamp} | +{now - self._started:.3f}s] {message}\n"
            )

    def snapshot(self):
        with self._lock:
            return self._latest, max(0.0, monotonic() - self._updated), self._ended

    def drain(self, limit=200):
        records = []
        for _ in range(limit):
            try:
                records.append(self._queue.get_nowait())
            except Empty:
                break
        return records

    @property
    def has_pending_records(self):
        """队列是否仍有待显示记录；不保存第二份队列长度状态。"""
        return not self._queue.empty()

    def finish(self, message):
        self(message)
        with self._lock:
            self._ended = True


@contextmanager
def diagnostic_step(report, label):
    """只观察本步骤退出事实，不捕获任何业务或程序异常。"""
    if report is None:
        yield
        return
    started = monotonic()
    if report is not None:
        report("开始：" + label)
    completed = False
    try:
        yield
        completed = True
    finally:
        if report is not None:
            elapsed = monotonic() - started
            if completed:
                report(f"完成：{label}；耗时{elapsed:.3f}秒")
            else:
                # completed区分本步骤失败与外层异常期间的正常清理。
                error_type, error, trace = sys.exc_info()
                if isinstance(error, ExcelTaskCancelled):
                    report(
                        f"已取消：{label}；耗时{elapsed:.3f}秒\n{error}"
                    )
                else:
                    detail = (
                        "".join(traceback.format_exception(error_type, error, trace))
                        if error is not None else "步骤未正常返回"
                    )
                    report(f"失败：{label}；耗时{elapsed:.3f}秒\n{detail}")
