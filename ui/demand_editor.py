# -*- coding: utf-8 -*-

"""常驻目录／文件列表的后台检查、高亮和行悬浮摘要。

控件拥有正文，配置绑定负责接受；检查结果仅是本次派生视图。
后台不接触Tk、不授权链接、不读取普通文件正文或执行合并。
"""

import tkinter as tk


from core.constants import THEME
from core.path_validation import normalize_windows_display_path
from core.rule_lists import clean_rule_quotes, is_exclusion_layout_line
from services.demand_rules import (
    DemandCheckCancelled, DemandMatch, build_demand_selection,
    demand_physical_lines, inspect_demand_rules,
)
from ui.dialogs import create_managed_text_box
from ui.list_text_editing import ListTextEditing
from ui.theme import styled_button, styled_frame, styled_text_with_scrollbars
from ui.widgets import add_tooltip
from ui.window_manager import (
    center_window, register_popup, take_modal_control, unregister_popup,
)


CHECK_DELAY_MS = 200
POLL_MS = 50
HIGHLIGHTS = {
    "error": (THEME["danger"], THEME["danger_bg"]),
    "warning": (THEME["fg"], "#fff2a8"),
    "success": ("#175c25", "#cde8cf"),
    "disabled": ("#555555", "#c6c6c6"),
}

SOURCE_LIST_HELP = r"""文件夹列表与文件列表

一、填写与匹配
• 每行一条；半角双引号实时删除，空行及纯半角空格行保留但不参与选择。
• 行首 | 停用；Ctrl+反引号逐物理行切换。选区结束在下一行行首时不处理该行；
  屏幕折行不算新行。空行变为 |，||abc 变为 |abc，可一次撤销。
• 实际规则首尾空格参与匹配，不自动裁剪。
• 支持完整盘符、UNC绝对路径和相对路径；相对规则使用页面“相对路径基准”。
  基准不自动加入合并；全部为绝对规则时可留空。
• 不展开环境变量或 ~；相对路径禁止 ..；不支持设备路径、正则、花括号及取反。
• 不用逗号或分号分隔规则，不支持行尾注释。
• * 匹配当前路径段零个或多个字符，? 匹配一个字符；
  ** 必须独占路径段，表示零层或多层文件夹。

二、两份列表的区别
文件夹列表：
• 明确路径或通配符只选文件夹，例如 E:\项目、E:\工作区\项目*，明确文件拒绝。
• 随后递归取文件；同一排除名单分别以每个名义源文件夹为根匹配。
• 按规则行顺序，单条命中按完整路径排序，每个源文件夹内部保持原文件排序。
• 相同文件夹去重，上下级不擅自归并；重叠来源的同一名义文件只保留首次位置。

文件列表：
• 明确文件或通配符选文件，不使用文件夹来源的排除名单。
• 不能直接选普通文件夹；明确文件夹软链接／Junction的授权展开行为保留。
• 按规则行顺序，单条命中文件按完整路径排序。
• “组合合并”先处理文件夹列表，再补充文件列表。
  明确补回的排除文件归入首次对应源文件夹的文件排序；
  被排除文件夹内部及其他外部补充保持文件列表顺序。

三、检查反馈
• 绿：本行路径有效；黄：有效且确定与前面重复；红：本行规则、路径或访问错误；
  灰：停用；无色：检查中、排版或链接待授权。
• 前序结果未知时，重复尚未确定，不取消后面合法行的绿色。
• 悬浮规则行查看摘要；底部显示统计，“检查报告”提供可复制的逐行结果。
• 后台只查元信息，不弹授权、不读普通正文；遇首个待授权链接停止，不进入目标。
• 输入或基准变化、窗口隐藏／销毁使旧检查失效，过期结果不能覆盖新输入。
• 可保存含红项的列表，但正式使用的列表任一错误，整次合并停止。
  “合并文件夹”只用左侧，“合并文件”只用右侧，“组合合并”使用两份。
• 每次正式执行重新检查，颜色不代表执行资格。

四、编辑与保存
• Ctrl+F查找、Ctrl+H替换、Ctrl+Z撤销、Ctrl+Y重做。
• 收藏、导入、清空和自动换行分别属于各文本框；换行开关只改变显示。
• 浏览文件夹每次选一个，浏览文件可多选；绝对路径逐行追加到末尾，不替换原文。
  重复路径保留并由检查提示，追加可整体撤销；取消不修改。
• 每个文本框的浏览、导入分别记住最近有效文件夹，重启保留；
  取消或失败不覆盖记录，旧位置失效时从程序所在文件夹重新选择。
• 浏览只填写路径，不授予访问或合并资格。
• 正文沿编辑完成点保存，不逐字写盘。

五、链接与成果
• 正式任务先完整预扫描可用来源的文件夹元信息，包括根外目录及链接目标；
  不读取普通正文，排除文件夹不进入。取消不能撤销已发生的预扫描。
• 文件硬链接、文件软链接、文件夹软链接和Junction统一进入一次树形选择。
  取消父节点取消下游，选中子节点接通祖先；不同名义路线分别选择。
  同一实际文件夹名称快照只在本任务内共享。
• 普通来源静默保留；未选路线不读正文。选择前后现场变化则停止，重新启动任务。
• 来源隔离、固定路线复核及严格解码保持；文件列表明确选中输出文件时拒绝，
  文件夹遍历自动跳过输出。
• 成果保留成功名义路径；同对象正文只存一次，其他路径保留正文引用，不造空代码块。
  拆分从容器取得完整正文，按各自路径建立普通文件，不重建硬链接。
• 同对象别名要求不同换行成果时拒绝。
• 附加实际路径只作说明，拆分仍按名义主路径定位。
• 主动忽略及正文失败集中列成果尾部，不作为拆分输入；
  未选父路线只列最外层断点，不重复展开后代。
"""


def show_source_list_help(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("文件夹与文件列表 - 填写规则")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    footer = styled_frame(dialog)
    footer.pack(side="bottom", fill="x", padx=16, pady=12)
    frame, text = styled_text_with_scrollbars(
        dialog, height=25, wrap="word", readonly=True,
    )
    frame.pack(fill="both", expand=True, padx=16, pady=(12, 0))
    text.configure(state="normal")
    text.insert("1.0", SOURCE_LIST_HELP)
    text.configure(state="disabled")

    def close():
        unregister_popup(dialog)
        dialog.destroy()
        return True

    styled_button(footer, "关闭", close, width=10).pack(side="right")
    try:
        center_window(dialog, 860, min(720, dialog.winfo_screenheight() - 100))
        take_modal_control(dialog)
        register_popup(dialog, close)
        parent.wait_window(dialog)
    finally:
        unregister_popup(dialog)
        if dialog.winfo_exists():
            dialog.destroy()


def _check_jobs(jobs, base, cancel, object_kind, inspector=inspect_demand_rules):
    """单行故障归领域检查；整批异常保持原异常，不复制给全部行。"""
    return inspector(jobs, base, cancel, object_kind=object_kind)


class PointerSummaryTooltip:
    """规则摘要靠近鼠标显示；不改变其他控件的通用Tooltip行为。"""

    def __init__(self, widget):
        self.widget = widget
        self.text = ""
        self.after_id = None
        self.window = None
        self.label = None
        self.x = self.y = 0

    def move(self, event):
        self.x, self.y = event.x_root, event.y_root
        if self.window is not None:
            self.position()

    def position(self):
        if self.window is None:
            return
        self.window.update_idletasks()
        width = self.window.winfo_reqwidth()
        height = self.window.winfo_reqheight()
        screen_width = self.widget.winfo_screenwidth()
        screen_height = self.widget.winfo_screenheight()
        x = self.x + 16
        y = self.y + 20
        if x + width > screen_width - 8:
            x = self.x - width - 16
        if y + height > screen_height - 8:
            y = self.y - height - 12
        self.window.geometry(f"+{max(0, x)}+{max(0, y)}")

    def schedule_show(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
        if self.text:
            self.after_id = self.widget.after(350, self.show)

    def show(self):
        self.after_id = None
        if not self.text or not self.widget.winfo_exists():
            return
        window = tk.Toplevel(self.widget)
        self.window = window
        window.withdraw()
        window.overrideredirect(True)
        self.label = tk.Label(
            window, text=self.text, justify="left",
            bg="#fff8dc", fg="#222222",
            relief="solid", borderwidth=1,
            padx=8, pady=5, wraplength=420,
            font=THEME["font_main"],
        )
        self.label.pack()
        self.position()
        window.deiconify()

    def hide(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
            self.label = None


class SourceListEditor:
    """目录／文件列表共用输入检查生命周期，各行独立展示有效性。"""

    def __init__(
        self, parent, panel, *, field, title, object_kind,
        favorite_key, wrap_key, inspector=inspect_demand_rules,
    ):
        if not callable(inspector):
            raise TypeError("来源列表检查能力必须可调用")
        self.inspector = inspector
        self.panel = panel
        self.object_kind = object_kind
        self.title = title
        self.destroyed = False
        self.matches = ()
        self.summaries = ()
        self.checked_lines = ()
        self.checked_base = ""
        self.hover_line = None
        self.text = create_managed_text_box(
            parent, title, panel.cfg[field], height=15, mono=True,
            commits=panel.commits, config=panel.cfg, field=field,
            page=panel.config_key,
            favorite_key=favorite_key, enable_import_text=True,
            browse_kind=object_kind,
            preserve_trailing_newlines=True, wrap_config_key=wrap_key,
        )
        for name, (foreground, background) in HIGHLIGHTS.items():
            self.text.tag_configure(
                "source_" + name, foreground=foreground, background=background,
            )
        self.status = tk.StringVar(master=self.text, value="待检查")
        summary_row = styled_frame(parent, bg=THEME["bg_panel"])
        summary_row.pack(fill="x", pady=(4, 0))
        status_label = tk.Label(
            summary_row, textvariable=self.status, anchor="w", width=1,
            bg=THEME["bg_panel"], fg=THEME["fg_dim"], font=THEME["font_main"],
        )
        status_label.pack(side="left", fill="x", expand=True)
        add_tooltip(
            status_label,
            "绿色表示该行路径有效；黄色表示确定重复；红色表示该行错误。"
            "重复未确定不取消合法行的绿色。正式执行仍重新检查。",
        )
        styled_button(
            summary_row, "检查报告", self.show_report, compact=True,
        ).pack(side="right")
        self.editing = ListTextEditing(
            self.text, panel.commits, self.on_text,
        )
        self.text._prepare_favorite_content = self.prepare_favorite
        self.text._tooltip = PointerSummaryTooltip(self.text)
        self.text.bind("<Motion>", self.on_hover, add="+")
        self.text.bind("<Leave>", self.leave_hover, add="+")
        from ui.realtime_input import RealtimeInputCheck
        self.check = RealtimeInputCheck(
            self.text, self.snapshot, self.inspect_snapshot,
            self.consume_results, self.display_state,
            delay_ms=CHECK_DELAY_MS, poll_ms=POLL_MS,
        )
        self.text.bind("<Destroy>", self.on_destroy, add="+")
        self.base_trace = panel.relative_base_folder.trace_add(
            "write", self.base_changed,
        )
        self.check.request()

    def prepare_favorite(self, content, display=True):
        return clean_rule_quotes(content)

    def snapshot(self):
        from services.demand_rules import rule_is_relative

        content = self.editing.complete()
        uses_base = any(
            rule_is_relative(line) for line in demand_physical_lines(content)
        )
        return (
            content,
            normalize_windows_display_path(
                self.panel.relative_base_folder.get(),
            ) if uses_base else "",
        )

    def inspect_snapshot(self, snapshot, cancel):
        content, base = snapshot
        jobs = tuple(enumerate(demand_physical_lines(content), 1))
        return _check_jobs(
            jobs, base, cancel, self.object_kind, self.inspector,
        )

    def on_text(self, content):
        if hasattr(self, "check"):
            self.check.request()

    def base_changed(self, *_):
        from services.demand_rules import rule_is_relative

        if any(
            rule_is_relative(line)
            for line in demand_physical_lines(self.editing.complete())
        ):
            self.check.request()

    def display_state(self, state):
        self.matches = ()
        self.summaries = ()
        self.checked_lines = ()
        self.clear_highlights()
        self.status.set(state)
        self.hover_line = None
        self.text._tooltip.hide()

    def consume_results(self, snapshot, results):
        content, base = snapshot
        lines = tuple(demand_physical_lines(content))
        expected = set(range(1, len(lines) + 1))
        if type(results) is not dict or set(results) != expected:
            raise RuntimeError("来源检查没有准确交付全部独立行")
        if any(not isinstance(result, DemandMatch) for result in results.values()):
            raise TypeError("来源检查结果必须是DemandMatch")
        self.matches = tuple(
            results[number] for number in range(1, len(lines) + 1)
        )
        self.render(lines)
        self.checked_lines = lines
        self.checked_base = base

    def clear_highlights(self):
        for name in HIGHLIGHTS:
            self.text.tag_remove("source_" + name, "1.0", "end")

    def render(self, lines):
        selection = build_demand_selection(self.matches)
        self.clear_highlights()
        summaries = []
        enabled = errors = waiting = repeated = unfinished = 0
        noun = "文件夹" if self.object_kind == "directory" else "文件"
        for number, (raw, match, duplicate) in enumerate(
            zip(lines, self.matches, selection.duplicates), 1,
        ):
            tag = None
            if is_exclusion_layout_line(raw):
                summary = ""
            elif raw.startswith("|"):
                summary, tag = "已停用，不参与合并", "disabled"
            else:
                enabled += 1
                if match.requires_authorization:
                    waiting += 1
                    summary = (
                        "涉及链接，执行时选择；后台停在未授权节点，未进入目标"
                    )
                elif match.issue:
                    errors += 1
                    summary, tag = match.issue, "error"
                elif match.disabled:
                    summary, tag = "本次来源路线未接通", "disabled"
                elif not match.completed:
                    unfinished += 1
                    summary = "该行检查尚未完成"
                else:
                    # 路径有效性属于该行；去重确定性属于前缀。
                    # 前序未知不取消已经完成的合法路径结果。
                    tag = "success"
                    summary = f"路径有效；命中{len(match.files)}个{noun}"
                    if duplicate.determined:
                        repeated += bool(duplicate.duplicates)
                        summary += (
                            f"；重复{duplicate.duplicates}个"
                            f"；新增{duplicate.additions}个"
                        )
                        if duplicate.duplicates:
                            tag = "warning"
                    else:
                        summary += "；前序待定，重复尚未确定"
            summaries.append(summary)
            if tag is not None:
                self.text.tag_add(
                    "source_" + tag, f"{number}.0", f"{number}.end",
                )
        for name in HIGHLIGHTS:
            self.text.tag_lower("source_" + name)
        for name in ("search_match", "search_current", "sel"):
            self.text.tag_raise(name)
        self.summaries = tuple(summaries)
        self.status.set(
            f"启用{enabled}条 · 确定重复{repeated}条 · "
            f"错误{errors}条 · 待授权{waiting}条 · 未完成{unfinished}条"
        )

    def show_report(self):
        from ui.dialogs import show_rule_help
        from services.demand_rules import rule_is_relative

        current, base = self.snapshot()
        fresh = (
            tuple(demand_physical_lines(current)) == self.checked_lines
            and base == self.checked_base
        )
        uses_base = any(
            rule_is_relative(line) for line in demand_physical_lines(current)
        )
        lines = [
            "【" + self.title + "实时路径检查报告】",
            "检查阶段：只读路径元信息与规则匹配",
            "后台状态：" + self.check.last_event,
            "当前展示：" + self.status.get(),
            "相对路径基准：" + (
                base or "留白" if uses_base else "未使用；没有启用的相对规则"
            ),
            "结果对应当前输入：" + ("是" if fresh else "否；旧结果不适用"),
            "实时检查不授予链接许可或正式执行资格。",
            "正式使用的列表任一错误，整次执行仍拒绝，不执行通过子集。",
        ]
        if fresh:
            for number, (raw, summary) in enumerate(
                zip(self.checked_lines, self.summaries), 1,
            ):
                lines.extend((
                    "",
                    f"第 {number} 行",
                    "输入原文：" + raw,
                    "结果：" + (summary or "空白排版，不参与选择"),
                ))
        else:
            lines.append(
                "尚无对应当前输入的完整行结果；不以旧颜色认证新输入。"
            )
        show_rule_help(
            self.text.winfo_toplevel(), self.title + " — 实时检查报告",
            "\n".join(lines), width=900, height=650,
        )

    def on_hover(self, event):
        tooltip = self.text._tooltip
        tooltip.move(event)
        number = int(self.text.index(f"@{event.x},{event.y}").split(".")[0])
        if number == self.hover_line:
            return
        self.hover_line = number
        tooltip.hide()
        summary = (
            self.summaries[number - 1]
            if number <= len(self.summaries) else "当前规则待检查"
        )
        tooltip.text = summary[:240]
        if summary:
            tooltip.schedule_show()

    def leave_hover(self, event=None):
        self.hover_line = None
        self.text._tooltip.hide()

    def on_destroy(self, event):
        if event.widget is not self.text or self.destroyed:
            return
        self.destroyed = True
        self.text._tooltip.hide()
        self.panel.relative_base_folder.trace_remove("write", self.base_trace)