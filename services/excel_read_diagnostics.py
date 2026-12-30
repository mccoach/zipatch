# -*- coding: utf-8 -*-

"""Excel进度转接及阶段诊断；不持有Tk或COM对象。"""

import sys
import traceback
from contextlib import contextmanager

from time import monotonic

from services.excel_failure import ExcelTaskCancelled


class ExcelReadCancelled(ExcelTaskCancelled, ValueError):
    """用户取消读取；不是成功发布、程序故障或设置恢复成功证明。"""


class ExcelDiagnosticChannel:
    """适配读取器的progress关键字，记录和线程安全由接收端拥有。"""

    def __init__(self, *, progress_sink=None):
        if progress_sink is not None and not callable(progress_sink):
            raise TypeError("Excel进度接收能力必须可调用")
        self._progress_sink = progress_sink

    def __call__(self, message, *, progress=False):
        if self._progress_sink is not None:
            self._progress_sink(message)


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
                from services.excel_failure import ExcelReadRangeRejected

                if isinstance(error, ExcelTaskCancelled):
                    report(
                        f"已取消：{label}；耗时{elapsed:.3f}秒\n{error}"
                    )
                elif isinstance(error, ExcelReadRangeRejected):
                    report(
                        f"范围不适用，已停止：{label}；"
                        f"耗时{elapsed:.3f}秒\n{error}"
                    )
                else:
                    detail = (
                        "".join(traceback.format_exception(error_type, error, trace))
                        if error is not None else "步骤未正常返回"
                    )
                    report(f"失败：{label}；耗时{elapsed:.3f}秒\n{detail}")
