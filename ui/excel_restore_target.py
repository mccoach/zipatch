# -*- coding: utf-8 -*-

"""恢复目标的已打开工作簿选择；只消费路径和PID，不访问COM。"""

import tkinter as tk

from core.constants import THEME
from ui.theme import styled_button, styled_frame
from ui.window_manager import (
    center_window, register_popup, take_modal_control, unregister_popup,
)


def select_restore_target(parent, choices):
    choices = tuple(choices)
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title("恢复备份 — 选择已打开的目标工作簿")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    selected = None

    body = styled_frame(dialog)
    body.pack(fill="both", expand=True, padx=16, pady=(14, 0))
    tk.Label(
        body,
        text="选择将被整本替换的目标，不是来源备份。\n"
             "列表来自本次Excel扫描；下一步在目标所在文件夹选择来源。"
             "没有自动认证备份归属，最终确认请核对两端路径。",
        bg=THEME["bg"], fg=THEME["fg_label"],
        anchor="w", justify="left", wraplength=850,
    ).pack(fill="x", pady=(0, 10))
    listing = tk.Listbox(
        body, height=8, width=1, exportselection=False,
        bg=THEME["bg_input"], fg=THEME["fg"],
        selectbackground=THEME["select_bg"],
        selectforeground=THEME["select_fg"], font=THEME["font_main"],
    )
    listing.pack(fill="both", expand=True)
    for path, pid in choices:
        listing.insert("end", f"PID {pid}｜{path}")
    if choices:
        listing.selection_set(0)
    bottom = styled_frame(dialog)
    bottom.pack(fill="x", padx=16, pady=14)

    def close():
        unregister_popup(dialog)
        dialog.destroy()
        return True

    def accept():
        nonlocal selected
        numbers = listing.curselection()
        if not numbers:
            return
        number, = numbers
        path, _ = choices[number]
        selected = path
        close()

    styled_button(bottom, "取消", close).pack(side="right", padx=(8, 0))
    styled_button(bottom, "选择此目标", accept, accent=True).pack(side="right")
    listing.bind("<Double-Button-1>", lambda event: accept())
    listing.bind("<Return>", lambda event: accept())
    try:
        center_window(dialog, 900, 360)
        take_modal_control(dialog)
        register_popup(dialog, close, exit_blocker=True, focus_on_register=False)
        dialog.deiconify()
        listing.focus_set()
        parent.wait_window(dialog)
        return selected
    finally:
        unregister_popup(dialog)
        if dialog.winfo_exists():
            dialog.destroy()