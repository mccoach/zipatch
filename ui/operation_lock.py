# -*- coding: utf-8 -*-

"""同步业务期间的页面控件锁定；不拥有任务、确认或保存逻辑。"""

import tkinter as tk
from contextlib import contextmanager


@contextmanager
def locked_page(panel, *, excluded_widgets=()):
    """恢复原控件状态；明确的任务取消按钮可保留交互能力。"""
    locked = []
    excluded_widgets = tuple(excluded_widgets)

    def lock(parent):
        for widget in parent.winfo_children():
            if widget in excluded_widgets:
                continue
            if isinstance(
                widget,
                (tk.Text, tk.Entry, tk.Button, tk.Checkbutton, tk.Radiobutton),
            ):
                locked.append((widget, str(widget.cget("state"))))
                widget.configure(state="disabled")
            lock(widget)

    try:
        lock(panel)
        yield
    finally:
        if not getattr(panel.root, "_zipatch_closed", False):
            for widget, state in reversed(locked):
                if widget.winfo_exists():
                    widget.configure(state=state)
