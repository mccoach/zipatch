# -*- coding: utf-8 -*-

"""输入正文的疑似角标污染扫描、导航和用户逐处修复。

正文由Text控件拥有；匹配仅为当前正文的派生视图。
只在可见编辑框扫描，不访问文件或Excel，不阻断业务执行。
不自动修复、不批量替换、不推断数字或代码语义。
用户点击修复只替换当前完整格式，保留显示数字，并经过原完成链。
"""

import re
import tkinter as tk
from bisect import bisect_left

from core.constants import THEME
from ui.patch_op_selection import _source_index
from ui.theme import styled_button, styled_frame
from ui.widgets import add_tooltip
from ui.window_manager import restore_editor_interaction


CITATION_PATTERN = re.compile(r"\[\[([0-9]+)\]\]\(#__[0-9]+\)")
SCAN_DELAY_MS = 180


class CitationWarning:
    """两个修改页面复用同一实现，各输入框保持独立派生状态。"""

    def __init__(self, widget, parent, commits):
        self.widget = widget
        self.commits = commits
        self.destroyed = False
        self.after_id = None
        self.dirty = True
        self.source = ""
        self.matches = ()
        self.current = None

        # 横向聚合而不是带上方标题的LabelFrame，不增加底部行高度。
        self.row = styled_frame(parent, bg=parent.cget("bg"))
        self.row.pack(side="right", padx=(18, 0))
        tk.Label(
            self.row, text="角标检查：", anchor="w",
            bg=self.row.cget("bg"), fg=THEME["fg_label"],
            font=(THEME["font_main"][0], 9), padx=0, pady=0,
        ).pack(side="left", padx=(0, 4))
        self.status = tk.StringVar(master=widget, value="待扫描")
        self.label = tk.Label(
            self.row, textvariable=self.status, width=0, anchor="w",
            bg=self.row.cget("bg"), fg=THEME["fg_dim"],
            font=(THEME["font_main"][0], 9),
        )
        controls = styled_frame(self.row, bg=self.row.cget("bg"))
        controls.pack(side="right")
        self.buttons = []
        for label, callback in (
            ("上一处", lambda: self.navigate(-1)),
            ("下一处", lambda: self.navigate(1)),
            ("修复此处", self.repair_current),
        ):
            button = styled_button(controls, label, callback, compact=True)
            button.pack(side="left", padx=(4, 0))
            self.buttons.append(button)
        self.label.pack(side="left", fill="x", expand=True, padx=(0, 6))
        add_tooltip(
            self.label,
            "自动检查疑似浏览器角标链接污染，仅提示，不自动修改或阻止执行。"
            "上一处／下一处循环定位；修复此处只去掉链接包装，保留显示数字。"
            "合法正文也可能匹配，请核对上下文；Ctrl+Z可撤销修复。",
        )
        widget.configure(exportselection=False)
        widget.tag_configure(
            "citation_warning", background=THEME["danger_bg"],
            foreground=THEME["danger"],
        )
        widget._citation_warning = self

        # 使用执行完成监听，不依赖其他插件会重置的Modified标记。
        # 不替换Text命令、不拦截输入、不增加第二套编辑或撤销机制。
        self.python_command = widget._register(self.observe)
        self.trace_command = widget._w + "_zipatch_citation_trace"
        widget.tk.call(
            "proc", self.trace_command, "args",
            f"set response [{self.python_command} {{*}}$args]\n"
            'if {$response ne "ZIPATCH_CITATION_OBSERVED"} {\n'
            '    return -code error "角标监听失败；详见Python回调错误"\n'
            "}\n"
            "return",
        )
        widget.tk.call(
            "trace", "add", "execution", widget._w, "leave",
            self.trace_command,
        )
        widget.bind("<Map>", self.mapped, add="+")
        widget.bind("<Unmap>", self.unmapped, add="+")
        widget.bind("<Destroy>", self.on_destroy, add="+")
        self.render_status()

    def observe(self, command, *details):
        arguments = self.widget.tk.splitlist(command)
        if len(arguments) >= 2:
            kind = arguments[1]
            if kind in ("insert", "delete", "replace") or (
                kind == "edit" and len(arguments) > 2
                and arguments[2] in ("undo", "redo")
            ):
                self.dirty = True
                self.current = None
                self.schedule()
        return "ZIPATCH_CITATION_OBSERVED"

    def mapped(self, event):
        if event.widget is self.widget:
            self.schedule()

    def unmapped(self, event):
        if event.widget is self.widget:
            self.cancel_scheduled_scan()

    def cancel_scheduled_scan(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None

    def schedule(self):
        if (
            not self.destroyed and self.widget.winfo_ismapped()
            and self.after_id is None
        ):
            self.after_id = self.widget.after(SCAN_DELAY_MS, self.refresh)

    def refresh(self):
        self.cancel_scheduled_scan()
        if self.destroyed or not self.widget.winfo_ismapped():
            return
        if self.dirty:
            source = self.widget.get("1.0", "end-1c")
            self.source = source
            self.matches = tuple(CITATION_PATTERN.finditer(source))
            self.current = None
            self.dirty = False
            self.widget.tag_remove("citation_warning", "1.0", "end")
            for match in self.matches:
                self.widget.tag_add(
                    "citation_warning",
                    _source_index(self.widget, source, match.start()),
                    _source_index(self.widget, source, match.end()),
                )
            self.widget.tag_lower("citation_warning")
            self.widget.tag_raise("sel")
        self.render_status()

    def render_status(self):
        count = len(self.matches)
        if self.dirty:
            description = "待扫描"
        elif not count:
            description = "未发现"
        else:
            number = 0 if self.current is None else self.current + 1
            description = f"疑似 {number}/{count} 处"
        self.status.set(description)
        self.label.configure(
            fg=THEME["danger"] if count or self.dirty else THEME["fg_dim"],
        )
        for button in self.buttons:
            button.configure(state="normal" if count else "disabled")

    def can_operate(self):
        return (
            not self.destroyed
            and self.widget.winfo_ismapped()
            and not self.commits.operation_depth
            and str(self.widget.cget("state")) == "normal"
        )

    def focus_current(self):
        match = self.matches[self.current]
        first = _source_index(self.widget, self.source, match.start())
        last = _source_index(self.widget, self.source, match.end())
        self.widget._text_editor_controller.invalidate_current_match()
        self.widget.tag_remove("sel", "1.0", "end")
        self.widget.tag_add("sel", first, last)
        self.widget.tag_raise("sel")
        self.widget.mark_set("insert", first)
        self.widget.see(first)
        restore_editor_interaction(self.widget)
        self.render_status()

    def navigate(self, direction):
        if not self.can_operate():
            return
        self.refresh()
        if not self.matches:
            return
        if self.current is None:
            position = len(self.widget.get("1.0", "insert"))
            starts = tuple(match.start() for match in self.matches)
            number = bisect_left(starts, position)
            self.current = (
                number % len(starts) if direction > 0
                else (number - 1) % len(starts)
            )
        else:
            self.current = (self.current + direction) % len(self.matches)
        self.focus_current()

    def repair_current(self):
        if not self.can_operate():
            return
        self.refresh()
        if self.current is None:
            # 尚未通过导航选定时，首次点击只定位，不修改。
            self.navigate(1)
            return
        match = self.matches[self.current]
        first = _source_index(self.widget, self.source, match.start())
        last = _source_index(self.widget, self.source, match.end())
        if self.widget.get(first, last) != match.group():
            self.dirty = True
            self.refresh()
            return
        replacement = "[" + match.group(1) + "]"
        position = match.start()
        automatic = self.widget.cget("autoseparators")
        self.widget.edit_separator()
        self.widget.configure(autoseparators=False)
        try:
            self.widget.replace(first, last, replacement)
        finally:
            self.widget.edit_separator()
            self.widget.configure(autoseparators=automatic)

        # 实际正文已经改变：新扫描只消费新正文，完成提交复用原入口。
        self.refresh()
        if self.matches:
            starts = tuple(member.start() for member in self.matches)
            self.current = bisect_left(starts, position) % len(starts)
            self.focus_current()
        else:
            self.widget.tag_remove("sel", "1.0", "end")
            self.widget.mark_set(
                "insert", _source_index(self.widget, self.source, position),
            )
            self.render_status()
        self.widget._content_operation_completed()
        restore_editor_interaction(self.widget)

    def on_destroy(self, event):
        if event.widget is not self.widget or self.destroyed:
            return
        self.destroyed = True
        self.cancel_scheduled_scan()
        if self.widget.tk.call("info", "commands", self.widget._w):
            self.widget.tk.call(
                "trace", "remove", "execution", self.widget._w, "leave",
                self.trace_command,
            )
        self.widget.tk.call("rename", self.trace_command, "")
        self.widget.deletecommand(self.python_command)
        self.widget._citation_warning = None
        self.source = ""
        self.matches = ()