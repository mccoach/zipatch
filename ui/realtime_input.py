# -*- coding: utf-8 -*-

"""只读输入检查的共同调度、取消及版本消费。

Tk只在主线程读取输入和显示；工作线程只消费固定普通快照。
不保存配置，不授予执行资格，不解释具体字段的业务契约。
"""

from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import Event
from traceback import format_exception, print_exception


def observe_future_exit(root, future, cleanup, *, label):
    """界面销毁后仍观察原Future，真实退出后才归还所属资源。

    根窗口存活时由主线程消费；根窗口销毁后只输出异常并清理，
    不从工作线程访问Tk，不把取消通知当作线程已经退出。
    """
    if not callable(cleanup):
        raise TypeError("后台退出观察必须提供资源清理能力")
    finished = Event()
    timer = {"id": None}
    binding = {"id": None}

    def finish(headless):
        if finished.is_set():
            return
        finished.set()
        try:
            if future.cancelled():
                if not headless:
                    reporter = getattr(root, "_zipatch_popup_report", None)
                    if reporter is not None:
                        reporter(label + "：后台调用未启动，已取消。")
                return
            failure = future.exception()
            if failure is not None:
                if headless:
                    print_exception(
                        type(failure), failure, failure.__traceback__,
                    )
                else:
                    root.report_callback_exception(
                        type(failure), failure, failure.__traceback__,
                    )
            elif not headless:
                reporter = getattr(root, "_zipatch_popup_report", None)
                if reporter is not None:
                    reporter(
                        label + "：后台已真实退出；界面销毁后未发布新的完成提示。"
                    )
        finally:
            if not headless and binding["id"] is not None:
                root.unbind("<Destroy>", binding["id"])
                binding["id"] = None
            cleanup()

    def poll():
        timer["id"] = None
        if finished.is_set():
            return
        if future.done():
            finish(False)
        else:
            timer["id"] = root.after(50, poll)

    def root_destroyed(event):
        if event.widget is not root or finished.is_set():
            return
        if timer["id"] is not None:
            root.after_cancel(timer["id"])
            timer["id"] = None
        # 直接销毁根窗口同样建立正式关闭事实。
        # 后台退出时ExitStack中的页面锁据此跳过全部Tk访问。
        root._zipatch_closed = True
        # 回调只消费Python Future和已关闭界面的退出资源，不访问Tk。
        future.add_done_callback(lambda actual: finish(True))

    if getattr(root, "_zipatch_closed", False):
        future.add_done_callback(lambda actual: finish(True))
    else:
        binding["id"] = root.bind("<Destroy>", root_destroyed, add="+")
        poll()


class RealtimeInputCheck:
    def __init__(
        self, widget, snapshot, inspect, consume, display_state, *,
        delay_ms=200, poll_ms=50,
    ):
        for callback in (snapshot, inspect, consume, display_state):
            if not callable(callback):
                raise TypeError("实时检查必须提供快照、检查和结果消费能力")
        self.widget = widget
        self.root = widget._root()
        self.snapshot = snapshot
        self.inspect = inspect
        self.consume = consume
        self.display_state = display_state
        self.delay_ms = delay_ms
        self.poll_ms = poll_ms
        self.version = 0
        self.running = None
        self.pending = False
        self.after_id = None
        self.destroyed = False
        self.last_event = "尚未检查"
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ZipatchInputCheck",
        )
        widget.bind("<Map>", self.mapped, add="+")
        widget.bind("<Unmap>", self.unmapped, add="+")
        widget.bind("<Destroy>", self.on_destroy, add="+")

    def _cancel_timer(self):
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None

    def _schedule(self, milliseconds):
        if self.after_id is None:
            self.after_id = self.root.after(milliseconds, self.poll)

    def request(self, *_):
        if self.destroyed:
            return
        self.version += 1
        self.pending = True
        if self.running is not None:
            self.running[2].set()
            self.last_event = "旧检查已请求取消，仍等待真实退出"
        else:
            self.last_event = "输入变化，等待检查"
        self.display_state("待检查")
        self._cancel_timer()
        self._schedule(self.delay_ms)

    def mapped(self, event):
        if event.widget is self.widget:
            self.request()

    def unmapped(self, event):
        if event.widget is not self.widget or self.destroyed:
            return
        self.version += 1
        self.pending = False
        self.display_state("输入已隐藏，结果已失效")
        self._cancel_timer()
        if self.running is not None:
            self.running[2].set()
            self.last_event = "输入已隐藏，旧检查取消中"
            self._schedule(self.poll_ms)

    def poll(self):
        import sys

        self.after_id = None
        try:
            if self.running is not None and self.running[3].done():
                version, snapshot, cancel, future = self.running
                self.running = None
                if future.cancelled():
                    self.last_event = "检查未启动，已取消"
                else:
                    failure = future.exception()
                    if failure is not None:
                        from services.demand_rules import DemandCheckCancelled

                        if isinstance(failure, (DemandCheckCancelled, CancelledError)):
                            self.last_event = "取消检查已真实退出"
                        else:
                            self.last_event = (
                                "整批检查异常，后台已退出；未伪装成单行路径错误。\n"
                                + "".join(format_exception(
                                    type(failure), failure, failure.__traceback__,
                                ))
                            )
                            self.display_state("检查异常，查看检查报告或运行日志")
                            future.result()
                    elif cancel.is_set():
                        self.last_event = "取消检查已真实退出，结果未使用"
                    elif version != self.version:
                        self.last_event = "过期结果已拒绝"
                    elif snapshot != self.snapshot():
                        self.last_event = "输入快照已变化，过期结果已拒绝"
                        self.request()
                    else:
                        self.consume(snapshot, future.result())
                        self.last_event = "本次检查及结果消费完成，后台已退出"

            if (
                not self.destroyed and self.running is None and self.pending
                and self.widget.winfo_ismapped()
            ):
                self.pending = False
                snapshot = self.snapshot()
                cancel = Event()
                future = self.executor.submit(self.inspect, snapshot, cancel)
                self.running = (self.version, snapshot, cancel, future)
                self.last_event = "本次检查进行中"
                self.display_state("检查中")
        finally:
            error = sys.exception()
            if error is not None:
                self.last_event = (
                    "实时检查或结果消费未完整结束；原异常继续报告。\n"
                    + "".join(format_exception(
                        type(error), error, error.__traceback__,
                    ))
                )
            if not self.destroyed and (
                self.running is not None
                or self.pending and self.widget.winfo_ismapped()
            ):
                self._schedule(self.poll_ms)

    def on_destroy(self, event):
        if event.widget is not self.widget or self.destroyed:
            return
        self.destroyed = True
        self.version += 1
        self.pending = False
        self._cancel_timer()
        if self.running is not None:
            self.running[2].set()
            future = self.running[3]
            self.running = None
            observe_future_exit(
                self.root, future,
                lambda: self.executor.shutdown(
                    wait=False, cancel_futures=True,
                ),
                label="实时路径检查",
            )
        else:
            self.executor.shutdown(wait=False, cancel_futures=True)


class EntryPathFeedback:
    """单行输入消费共同调度；颜色和提示不改变输入正文。"""

    def __init__(self, entry, variable, inspect, dependencies=()):
        import tkinter as tk
        from core.constants import THEME

        self.entry = entry
        self.variable = variable
        self.dependencies = tuple(dependencies)
        self.result = None
        self.label = tk.Label(
            entry._row_frame, text="待检查", width=10, anchor="w",
            bg=THEME["bg_panel"], fg=THEME["fg_dim"],
            font=THEME["font_main"],
        )
        self.label.pack(side="left", padx=(0, 6))
        from ui.widgets import add_tooltip
        add_tooltip(self.label, "只读实时检查；正式执行仍重新检查")
        self.check = RealtimeInputCheck(
            entry, self.snapshot, inspect, self.consume, self.display_state,
        )
        self.traces = [
            (current, current.trace_add("write", self.check.request))
            for current in (variable, *self.dependencies)
        ]
        entry.bind("<Destroy>", self.on_destroy, add="+")
        self.check.request()

    def snapshot(self):
        return (
            self.variable.get(),
            *(variable.get() for variable in self.dependencies),
        )

    def display_state(self, state):
        from core.constants import THEME

        self.result = None
        self.entry.configure(fg=THEME["fg"])
        self.label.configure(text=state, fg=THEME["fg_dim"])
        self.label._tooltip.text = (
            state + "；旧检查结果不再适用。正式执行仍重新检查。"
        )

    def consume(self, snapshot, result):
        from core.constants import THEME
        from services.path_inputs import PathInputFeedback

        if not isinstance(result, PathInputFeedback):
            raise TypeError("路径输入必须交付正式反馈")
        self.result = result
        color = {
            "valid": "#175c25",
            "error": THEME["danger"],
            "authorization": THEME["warning"],
            "optional": THEME["fg_dim"],
        }[result.state]
        label = {
            "valid": "路径有效",
            "error": "路径错误",
            "authorization": "链接待授权",
            "optional": "可选留白",
        }[result.state]
        self.entry.configure(fg=color)
        self.label.configure(text=label, fg=color)
        self.label._tooltip.text = (
            result.message
            + "\n检查只涉及路径元信息；不代表已取得写入或正式执行资格。"
        )

    def on_destroy(self, event):
        if event.widget is not self.entry:
            return
        for variable, identifier in self.traces:
            variable.trace_remove("write", identifier)
        self.traces.clear()
