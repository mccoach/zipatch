# -*- coding: utf-8 -*-

"""混合导出树、逐工作表范围输入和分组多行选择。"""

import tkinter as tk

from core.constants import THEME
from core.excel_read_selection import ExcelReadSelection
from core.excel_sheet_export import EXCEL_READ_OPTIONS
from ui.message_dialogs import safe_show_error
from ui.theme import styled_button, styled_frame
from ui.window_manager import (
    center_window, register_popup, take_modal_control, unregister_popup,
)


def select_excel_objects(parent, commits, catalog):
    selection = ExcelReadSelection(catalog)
    config = commits.manager.config_data["vba_merge"]
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title("Excel信息导出 — 选择代码、工作表及范围")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    decision = None
    busy = False
    collapsed = set()
    ranges = {
        choice.index: tk.StringVar(master=dialog, value="")
        for choice in catalog.sheets.choices
    }
    options = {
        field: tk.BooleanVar(master=dialog, value=config[field])
        for field, _ in EXCEL_READ_OPTIONS
    }
    preset = tk.StringVar(master=dialog, value="all")


    bottom = styled_frame(dialog)
    bottom.pack(side="bottom", fill="x", padx=14, pady=(6, 12))
    class_row = styled_frame(bottom)
    class_row.pack(fill="x", pady=2)
    sheet_row = styled_frame(bottom)
    sheet_row.pack(fill="x", pady=2)
    actions = styled_frame(bottom)
    actions.pack(fill="x", pady=(8, 0))

    statistics = tk.StringVar(master=dialog)
    tk.Label(
        actions, textvariable=statistics, anchor="w",
        bg=THEME["bg"], fg=THEME["fg_label"],
    ).pack(side="left", fill="x", expand=True)

    body = styled_frame(dialog)
    body.pack(fill="both", expand=True, padx=14, pady=(12, 0))
    tk.Label(
        body,
        text="在同一树中选择模块和工作表；展开／折叠不改变勾选。"
             "范围留白＝Excel UsedRange；明确范围与UsedRange取交集，"
             "整行／整列不直接展开全网格。多个范围用半角逗号或空格分隔。\n"
             "扫描只获取目录；点击“读取并导出”后才读取所选正文及格式。"
             "普通交互已在扫描前限制，选择期间保持，采集或取消结束立即恢复。"
             "同实例其他工作簿也受影响；需要返回Excel操作时请取消本窗口。\n"
             "请停止外部自动化、后台刷新和共同编辑；"
             "采集完成后的修改不会影响本次内存快照。\n"
             "工作簿及工作表代码在VBA树内独立勾选，不随单元格选择联动。"
             "定义名称开关作用于实际选中工作簿的全部名称，不展开引用正文；"
             "表格结构只读取与所选工作表范围相交的表格。\n"
             "交互对象开关读取所选整张工作表的形状、组成员和支持的表单字段，"
             "不按单元格选区裁剪；工作表ActiveX实体不加载。\n"
             "选择UserForm组件同时读取其设计与控件；允许加载Designer，"
             "未保存标记变化不阻断，不运行窗体或主动保存。\n"
             "基础填充、边框和当前显示格式逐格读取，同格共享范围定位。\n"
             "数据验证集中取得位置名单，只读取有规则的格子；"
             "保留取得的全部验证位置及配置，不按上述单元格范围裁剪。\n"
             "标“（慢）”的项目请避免无必要的大范围勾选。\n"
             "公式结果与公式独立选择，不主动重算；"
             "当前显示格式读取字体、填充、边框和数字格式，不提取像素或图形资源。",
        bg=THEME["bg"], fg=THEME["fg_label"],
        anchor="w", justify="left", wraplength=1120,
    ).pack(fill="x", pady=(0, 8))
    viewport = styled_frame(body)
    viewport.pack(fill="both", expand=True)
    canvas = tk.Canvas(
        viewport, bg=THEME["bg_input"], highlightthickness=0, width=1,
    )
    vertical = tk.Scrollbar(viewport, command=canvas.yview)
    horizontal = tk.Scrollbar(
        viewport, orient="horizontal", command=canvas.xview,
    )
    canvas.configure(
        yscrollcommand=vertical.set, xscrollcommand=horizontal.set,
    )
    canvas.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    viewport.grid_rowconfigure(0, weight=1)
    viewport.grid_columnconfigure(0, weight=1)
    rows = tk.Frame(canvas, bg=THEME["bg_input"])
    embedded = canvas.create_window((0, 0), window=rows, anchor="nw")
    rows.grid_columnconfigure(0, weight=1)
    rows.grid_columnconfigure(1, minsize=320)

    def resize(event=None):
        width = max(1000, canvas.winfo_width())
        canvas.itemconfigure(embedded, width=width)
        canvas.configure(scrollregion=canvas.bbox("all"))

    rows.bind("<Configure>", resize)
    canvas.bind("<Configure>", resize)
    checks, arrows, entries = {}, {}, {}

    def depth(number):
        value = 0
        parent_number = selection.nodes[number].parent
        while parent_number is not None:
            value += 1
            parent_number = selection.nodes[parent_number].parent
        return value

    def visible(number):
        parent_number = selection.nodes[number].parent
        while parent_number is not None:
            if parent_number in collapsed:
                return False
            parent_number = selection.nodes[parent_number].parent
        return True

    def refresh():
        for number, node in enumerate(selection.nodes):
            state = selection.state(number)
            symbols = {
                "checked": "☑", "unchecked": "☐",
                "partial": "◩", "unavailable": "—",
            }
            checks[number].configure(
                text=symbols[state] + " " + node.label,
                state="disabled" if state == "unavailable" else "normal",
            )
            if number in arrows:
                arrows[number].configure(text="▶" if number in collapsed else "▼")
            widgets = (row_frames[number],)
            if node.leaf is not None and node.leaf[0] == "sheet":
                entry = entries[node.leaf[1]]
                entry.configure(
                    state="normal" if node.leaf in selection.selected else "disabled",
                )
                widgets += (entry,)
            for widget in widgets:
                if visible(number):
                    widget.grid()
                else:
                    widget.grid_remove()
        preset.set(selection.preset_state)
        code_count = sum(kind == "vba" for kind, _ in selection.selected)
        sheet_count = sum(kind == "sheet" for kind, _ in selection.selected)
        statistics.set(f"所选组件 {code_count} 个 · 工作表 {sheet_count} 张")
        next_button.configure(state="normal" if selection.selected else "disabled")

    def toggle(number):
        selection.toggle(number)
        refresh()

    def fold(number):
        if number in collapsed:
            collapsed.remove(number)
        else:
            collapsed.add(number)
        refresh()

    row_frames = {}
    parents = {node.parent for node in selection.nodes if node.parent is not None}
    for number, node in enumerate(selection.nodes):
        row = tk.Frame(rows, bg=THEME["bg_input"])
        row.grid(row=number, column=0, sticky="ew", pady=1)
        row_frames[number] = row
        tk.Frame(
            row, width=depth(number) * 20, bg=THEME["bg_input"],
        ).pack(side="left")
        if number in parents:
            arrow = tk.Button(
                row, text="▼", width=2, relief="flat", bd=0,
                bg=THEME["bg_input"], command=lambda n=number: fold(n),
            )
            arrow.pack(side="left")
            arrows[number] = arrow
        else:
            tk.Frame(row, width=24, bg=THEME["bg_input"]).pack(side="left")
        check = tk.Button(
            row, anchor="w", relief="flat", bd=0,
            bg=THEME["bg_input"], fg=THEME["fg"],
            font=THEME["font_main"], command=lambda n=number: toggle(n),
        )
        check.pack(side="left", fill="x", expand=True)
        check.bind("<space>", lambda event, n=number: toggle(n) or "break")
        checks[number] = check
        if node.leaf is not None and node.leaf[0] == "sheet":
            index = node.leaf[1]
            entry = tk.Entry(
                rows, textvariable=ranges[index], width=34,
                bg=THEME["bg_input"], font=THEME["font_main"],
                relief="solid", bd=1,
            )
            entry.grid(row=number, column=1, sticky="ew", padx=(8, 4), pady=2)
            entries[index] = entry

    notices = (*catalog.sheets.notices, *catalog.vba.notices)
    if notices:
        notice = tk.Text(
            body, height=3, width=1, wrap="word",
            bg=THEME["bg_input"], fg=THEME["fg_dim"],
            font=THEME["font_main"],
        )
        notice.pack(fill="x", pady=(6, 0))
        notice.insert("1.0", "\n".join(dict.fromkeys(notices)))
        notice.configure(state="disabled")

    def change_preset(value):
        if busy:
            return
        selection.preset(value)
        refresh()

    for label, value in (("全选", "all"), ("全不选", "none")):
        styled_button(
            class_row, label,
            lambda current=value: change_preset(current), compact=True,
        ).pack(side="left", padx=(0, 6))
    tk.Label(
        class_row, text="导出对象：", bg=THEME["bg"],
    ).pack(side="left", padx=(4, 0))
    for label, value in (
        ("代码和工作表", "all"),
        ("只选择代码", "vba"),
        ("只导出工作表", "sheet"),
    ):
        tk.Radiobutton(
            class_row, text=label, variable=preset, value=value,
            command=lambda current=value: change_preset(current),
            bg=THEME["bg"], selectcolor=THEME["bg_input"],
        ).pack(side="left", padx=(0, 10))
    tk.Radiobutton(
        class_row, text="自定义", variable=preset, value="custom",
        state="disabled", bg=THEME["bg"],
    ).pack(side="left")

    # 分组只决定显示和本行批量选择，不另建业务选项或用途预设。
    # 标签及变量仍消费正式选项表；取消窗口不保存这些草稿。
    option_groups = (
        ("数据与公式", (
            "sheet_values", "sheet_formulas", "sheet_formula_results",
        )),
        ("结构与引用", (
            "sheet_tables", "workbook_names", "sheet_merges", "sheet_layout",
        )),
        ("界面与交互", (
            "sheet_interaction", "sheet_annotations", "sheet_links",
        )),
        ("基础格式", (
            "sheet_number_formats", "sheet_styles", "sheet_fills", "sheet_borders",
        )),
        ("规则与显示", (
            "sheet_conditions", "sheet_validation", "sheet_display_formats",
        )),
        ("运行环境", (
            "workbook_environment", "sheet_structure", "vba_references",
        )),
        ("筛选与来源", (
            "sheet_filters", "sheet_sources", "workbook_dependencies",
        )),
    )
    option_labels = dict(EXCEL_READ_OPTIONS)
    slow_options = frozenset((
        "sheet_number_formats", "sheet_styles", "sheet_merges",
        "sheet_layout", "sheet_fills", "sheet_borders",
        "sheet_validation", "sheet_display_formats",
    ))
    # 每个正式开关恰好展示一次，禁止遗漏或重复排列。
    displayed_fields = tuple(
        field for _, fields in option_groups for field in fields
    )
    if (
        len(displayed_fields) != len(set(displayed_fields))
        or set(displayed_fields) != set(option_labels)
    ):
        raise RuntimeError("Excel选择分组没有准确覆盖正式选项")
    option_rows = []

    def set_group(fields, enabled):
        if busy:
            return
        for field in fields:
            options[field].set(enabled)

    master_row = styled_frame(sheet_row)
    master_row.pack(fill="x", pady=(5, 4))
    tk.Label(
        master_row, text="导出内容与属性：", anchor="w",
        bg=THEME["bg"], fg=THEME["fg_label"], font=THEME["font_title"],
    ).pack(side="left", padx=(4, 12))
    for label, enabled in (("全部选择", True), ("全部取消", False)):
        styled_button(
            master_row, label,
            lambda checked=enabled: set_group(displayed_fields, checked),
            compact=True,
        ).pack(side="left", padx=(0, 6))
    tk.Label(
        master_row, text="只改变下方全部类别，不改变导出对象或工作表范围。",
        bg=THEME["bg"], fg=THEME["fg_dim"], anchor="w",
    ).pack(side="left", padx=(8, 0))
    dialog._excel_content_master = master_row
    dialog._excel_set_all_options = (
        lambda enabled: set_group(displayed_fields, enabled)
    )

    for title, fields in option_groups:
        row = styled_frame(sheet_row)
        row.pack(fill="x", pady=2, padx=(16, 0))
        row._excel_option_fields = fields
        option_rows.append(row)
        for label, enabled in (("全选", True), ("全不选", False)):
            styled_button(
                row, label,
                lambda selected=fields, checked=enabled:
                set_group(selected, checked),
                compact=True,
            ).pack(side="left", padx=(0, 6))
        tk.Label(
            row, text=title + "：", width=11, anchor="w",
            bg=THEME["bg"],
        ).pack(side="left", padx=(4, 0))
        for field in fields:
            tk.Checkbutton(
                row,
                text=option_labels[field] + (
                    "（慢）" if field in slow_options else ""
                ),
                variable=options[field],
                bg=THEME["bg"], selectcolor=THEME["bg_input"],
            ).pack(side="left", padx=(0, 6))
    dialog._excel_sheet_rows = tuple(option_rows)

    def finish(value):
        nonlocal decision
        if busy:
            return False
        decision = value
        unregister_popup(dialog)
        dialog.destroy()
        return True

    def accept():
        nonlocal busy
        if busy:
            return
        try:
            result = selection.decision(
                {index: variable.get() for index, variable in ranges.items()},
                {field: variable.get() for field, variable in options.items()},
            )
        except ValueError as error:
            safe_show_error("选择或范围无效", str(error), dialog)
            return
        busy = True
        try:
            # 控件是可取消草稿；只在继续时接受当前导出及诊断偏好。
            if not commits.accept_draft(
                config,
                result.options,
                dialog,
            ):
                return
        finally:
            busy = False
        finish(result)

    cancel = styled_button(actions, "取消", lambda: finish(None))
    cancel.pack(side="right", padx=(8, 0))
    next_button = styled_button(actions, "读取并导出", accept, accent=True)
    next_button.pack(side="right")
    tag = viewport._w

    def scroll(event):
        if event.num == 4:
            units = -1
        elif event.num == 5:
            units = 1
        elif event.delta:
            units = -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
        else:
            return None
        canvas.yview_scroll(units, "units")
        return "break"

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        viewport.bind(sequence, scroll)

    def route(widget):
        widget.bindtags((tag, *(value for value in widget.bindtags() if value != tag)))
        for child in widget.winfo_children():
            route(child)

    route(viewport)
    dialog._excel_selection = selection
    dialog._excel_ranges = ranges
    dialog._excel_options = options

    dialog._excel_preset = change_preset
    dialog._excel_toggle = toggle
    dialog._excel_fold = fold
    dialog._excel_next = next_button
    dialog._excel_class_row = class_row
    dialog._excel_sheet_row = sheet_row
    refresh()
    try:
        center_window(dialog, 1180, min(780, dialog.winfo_screenheight() - 100))
        # 按最长的实际分组行设最小宽度，不再把全部选项挤成一行。
        dialog.update_idletasks()
        dialog.minsize(
            max(
                class_row.winfo_reqwidth(), master_row.winfo_reqwidth(),
                *(row.winfo_reqwidth() + 16 for row in option_rows),
            ) + 32,
            400,
        )
        take_modal_control(dialog)
        register_popup(
            dialog, lambda: finish(None),
            exit_blocker=True, focus_on_register=False,
        )
        dialog.deiconify()
        cancel.focus_set()
        parent.wait_window(dialog)
        return decision
    finally:
        unregister_popup(dialog)
        if dialog.winfo_exists():
            dialog.destroy()
