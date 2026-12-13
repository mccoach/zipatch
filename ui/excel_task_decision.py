# -*- coding: utf-8 -*-

"""Excel流程中的用户决定；等待期间允许用户返回Excel处理。

只消费普通文字与按钮值，不访问COM、不保存或执行恢复。
不取得Tk模态grab，避免把处理外部应用的等待变成操作阻塞。
"""

import tkinter as tk

from core.constants import THEME
from ui.theme import styled_button, styled_frame
from ui.window_manager import center_window, register_popup, unregister_popup


def choose_excel_task_action(parent, title, description, choices):
    choices = tuple(choices)
    if (
        not choices
        or any(
            type(value) is not str or type(label) is not str
            for value, label in choices
        )
        or len({value for value, _ in choices}) != len(choices)
        or "cancel" not in {value for value, _ in choices}
    ):
        raise ValueError("Excel决定须具有唯一按钮值及cancel")
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title(title)
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    result = "cancel"

    tk.Label(
        dialog, text=description, anchor="w", justify="left",
        bg=THEME["bg"], fg=THEME["fg_label"],
        font=THEME["font_main"], wraplength=610,
    ).pack(fill="x", padx=18, pady=(18, 12))
    buttons = styled_frame(dialog)
    buttons.pack(fill="x", padx=18, pady=(0, 16))

    def finish(value="cancel"):
        nonlocal result
        result = value
        unregister_popup(dialog)
        dialog.destroy()
        return True

    for value, label in choices:
        button = styled_button(
            buttons, label, lambda selected=value: finish(selected),
            accent=value == "retry",
        )
        button.configure(width=12)
        button.pack(side="left", padx=(0, 8))
    try:
        dialog.update_idletasks()
        center_window(dialog, 650, max(200, dialog.winfo_reqheight()))
        register_popup(
            dialog, finish, exit_blocker=True, focus_on_register=False,
        )
        dialog.deiconify()
        parent.wait_window(dialog)
        return result
    finally:
        unregister_popup(dialog)
        if dialog.winfo_exists():
            dialog.destroy()