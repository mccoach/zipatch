# -*- coding: utf-8 -*-

"""可整体停用的全局会话进度记录与按需查看。

关闭时没有进度记录、轮询或界面刷新；原有会话记录只留在内存。
工作线程只追加普通文字，Tk由主线程消费。
不读取业务来源，不执行任务，不承担运行日志或业务结果职责。
"""

import tkinter as tk
from threading import Lock
from time import monotonic

from core.constants import THEME
from core.time_utils import current_log_time
from ui.theme import styled_button, styled_frame, styled_text_with_scrollbars
from ui.window_manager import center_window, register_popup, unregister_popup


PROGRESS_POLL_MS = 50
PROGRESS_DRAW_SECONDS = 0.05
WINDOW_BATCH_RECORDS = 200
DISABLED_STATUS = "进度日志已关闭"


class ProgressLog:
    def __init__(self, root, status_variable, *, enabled=True):
        if type(enabled) is not bool:
            raise TypeError("进度日志开关必须是布尔值")
        self.root = root
        self.status_variable = status_variable
        self._lock = Lock()
        self._records = []
        self._status_cursor = 0
        self._window_cursor = 0
        self._last_draw = 0.0
        self._after_id = None
        self._destroyed = False
        self._enabled = enabled
        self.window = None
        self.text = None
        root.bind("<Destroy>", self._on_root_destroyed, add="+")
        if enabled:
            self._after_id = root.after(PROGRESS_POLL_MS, self._poll)
        else:
            status_variable.set(DISABLED_STATUS)

    @property
    def enabled(self):
        return self._enabled and not self._destroyed

    def set_enabled(self, enabled):
        """主线程切换；关闭定时器和窗口，不改变任何业务任务资格。"""
        if type(enabled) is not bool:
            raise TypeError("进度日志开关必须是布尔值")
        if self._destroyed or enabled == self._enabled:
            return
        with self._lock:
            self._enabled = enabled
            # 已显示状态的游标跳过停用前记录，重开不回放旧状态。
            self._status_cursor = len(self._records)
        if not enabled:
            if self._after_id is not None:
                self.root.after_cancel(self._after_id)
                self._after_id = None
            self.close()
            self.status_variable.set(DISABLED_STATUS)
            return
        self.status_variable.set("就绪")
        self._last_draw = 0.0
        self._after_id = self.root.after(PROGRESS_POLL_MS, self._poll)

    def publish(self, message):
        """线程安全入口；停用时不取时间、不加锁、不追加记录。"""
        if not self.enabled:
            return
        if type(message) is not str:
            raise TypeError("进度必须是普通字符串")
        with self._lock:
            if self._enabled and not self._destroyed:
                self._records.append((current_log_time(), message))

    def report(self, message):
        """主线程状态入口；停用时不刷新Tk或处理历史记录。"""
        if not self.enabled:
            return
        self.publish(message)
        now = monotonic()
        if now - self._last_draw >= PROGRESS_DRAW_SECONDS:
            self.flush()
            self.root.update_idletasks()

    def flush(self):
        if not self.enabled:
            return
        with self._lock:
            count = len(self._records)
            latest = self._records[-1][1] if count else None
            changed = count != self._status_cursor
            self._status_cursor = count
            records = tuple(self._records[
                self._window_cursor:
                self._window_cursor + WINDOW_BATCH_RECORDS
            ]) if self.window is not None else ()
        if changed and latest is not None:
            self.status_variable.set(" ".join(latest.splitlines()))
        if records and self.text is not None:
            following = self.text.yview()[1] >= 0.999
            self.text.configure(state="normal")
            try:
                self.text.insert(
                    "end",
                    "".join(f"[{stamp}] {message}\n" for stamp, message in records),
                )
            finally:
                self.text.configure(state="disabled")
            self._window_cursor += len(records)
            if following:
                self.text.see("end")
        self._last_draw = monotonic()

    def _poll(self):
        self._after_id = None
        if not self.enabled:
            return
        try:
            self.flush()
        finally:
            if self.enabled:
                self._after_id = self.root.after(PROGRESS_POLL_MS, self._poll)

    def show(self):
        if not self.enabled:
            return
        if self.window is not None:
            self.window.deiconify()
            self.window.lift()
            return

        window = tk.Toplevel(self.root)
        window.withdraw()
        self.window = window
        self._window_cursor = 0
        window.title("进度日志")
        window.configure(bg=THEME["bg"])
        window.transient(self.root)
        footer = styled_frame(window)
        footer.pack(side="bottom", fill="x", padx=12, pady=10)
        styled_button(footer, "关闭", self.close).pack(side="right")
        styled_button(footer, "复制全部", self.copy_all).pack(
            side="right", padx=(0, 8),
        )
        body = styled_frame(window)
        body.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        tk.Label(
            body,
            text="只记录进度日志开启期间的事件；关闭查看窗口不停止记录。"
                 "全局停用不补记停用期间事件，已有记录保留至本次程序退出。"
                 "最新位置不代表任务已经完成。",
            bg=THEME["bg"], fg=THEME["fg_dim"], anchor="w",
            justify="left", wraplength=940,
        ).pack(fill="x", pady=(0, 6))
        frame, self.text = styled_text_with_scrollbars(
            body, height=24, mono=True, wrap="none", readonly=True,
        )
        frame.pack(fill="both", expand=True)
        window.bind("<Destroy>", self._on_window_destroyed, add="+")
        center_window(window, 1000, min(700, window.winfo_screenheight() - 100))
        register_popup(window, self.close, focus_on_register=False)
        window.deiconify()
        window.lift()
        self.flush()

    def copy_all(self):
        from ui.message_dialogs import safe_show_error

        if not self.enabled or self.window is None:
            return
        with self._lock:
            records = tuple(self._records)
        content = "".join(
            f"[{stamp}] {message}\n" for stamp, message in records
        )
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(content)
        except tk.TclError as error:
            safe_show_error("进度复制失败", str(error), self.window)

    def close(self):
        window = self.window
        if window is not None:
            unregister_popup(window)
            window.destroy()
        return True

    def _on_window_destroyed(self, event):
        if event.widget is self.window:
            self.window = None
            self.text = None
            self._window_cursor = 0

    def _on_root_destroyed(self, event):
        if event.widget is not self.root:
            return
        with self._lock:
            self._destroyed = True
            self._enabled = False
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self.window = None
        self.text = None
