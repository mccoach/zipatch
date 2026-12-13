# -*- coding: utf-8 -*-

"""修改页面共有的正文、结果及纯展示规则；不执行业务或管理备份。

页面提供patch_text、result_text、cfg、commits及result_task_label。
正式业务完成事实来自所属服务，不从历史文字重建。
"""

from core.config import SaveStatus
from core.result_text import append_result_record, build_result_section
from core.time_utils import current_timestamp_text
from ui.message_dialogs import safe_show_error
from ui.text_editor import replace_text_keep_undo, replace_text_preserve_view


FAILURE_SUMMARY_ITEMS = 3
FAILURE_REASON_CHARACTERS = 320
FAILURE_PATH_CHARACTERS = 160


def _short(value, maximum, notice):
    return value if len(value) <= maximum else value[:maximum] + notice


def format_failure_summary(checks, introduction, *, object_label="路径"):
    """只截短弹窗概览，完整检查结果仍由所属报告保留。"""
    failures = tuple(check for check in checks if not check.ok)
    if not failures:
        raise ValueError("失败概览必须消费本次失败检查")
    selected = sorted(
        failures, key=lambda check: check.op_type != "global_contract",
    )[:FAILURE_SUMMARY_ITEMS]
    lines = [*introduction, "", "主要问题："]
    for number, check in enumerate(selected, 1):
        heading = (
            "全局检查" if check.op_type == "global_contract"
            else f'id="{check.op_id}" {check.op_type}'
        )
        if check.op_type == "global_contract" and check.op_id:
            heading += f'，相关 OP：{check.op_id}'
        path = _short(
            check.path, FAILURE_PATH_CHARACTERS,
            "…（完整对象见报告）",
        )
        reason = _short(
            check.message, FAILURE_REASON_CHARACTERS,
            "…（完整原因及相关 OP 见报告）",
        )
        lines.extend((
            f"{number}. {heading}",
            f"   {object_label}：{path}",
            "   原因：" + reason.replace("\n", "\n   "),
        ))
    remaining = len(failures) - len(selected)
    if remaining:
        lines.append(f"\n另有 {remaining} 条失败检查，详见完整预演报告。")
    lines.extend((
        "",
        "完整报告保留全部原因、对象及相关 OP。",
        "请修正修改包或排除故障后重新预演；不执行通过子集。",
    ))
    return "\n".join(lines)


def format_grouped_operations(summary, only_existing=False):
    """业务提供统计和记录；共有分类排版只维护一份。"""
    lines = [*summary["headings"], "", "【分类操作清单】", ""]
    for key, title in summary["groups"]:
        if only_existing and key not in summary["existing"]:
            continue
        records = summary["paths"][key]
        if not records:
            continue
        extra = (
            f"，文本替换 {summary['replacements']} 处"
            if key == "replace_exact" else ""
        )
        lines.append(
            f"{title}：OP {summary['counts'][key]} 个{extra}，"
            f"{summary['record_label']}记录 {len(records)} 条"
        )
        lines.extend("- " + record for record in records)
        lines.append("")
    return "\n".join(lines).rstrip()


class PatchInteraction:
    """两个修改页面共有的具体交互职责，不管理业务任务生命周期。"""

    result_task_label = "执行修改"

    def size_bottom_buttons(self, *containers):
        """两个修改页面的普通底部按钮使用同一字体及最长标签尺寸。

        只处理明确底部容器的直接按钮，角标子组不进入名单。
        Tk文字按钮width是字体字符单位，按实际标签像素宽度换算；
        不改变全项目styled_button的有限尺寸政策。
        """
        import math
        import tkinter as tk
        from tkinter import font
        from core.constants import THEME

        buttons = tuple(
            widget
            for container in containers
            for widget in container.winfo_children()
            if isinstance(widget, tk.Button)
        )
        if not buttons:
            return
        actual_font = font.Font(root=self.root, font=THEME["font_main"])
        longest = max(
            actual_font.measure(str(button.cget("text")))
            for button in buttons
        )
        character_width = max(1, actual_font.measure("0"))
        width = math.ceil(longest / character_width) + 2
        for button in buttons:
            # 在共同按钮创建之后显式统一，不再被styled_button档位覆盖。
            button.configure(
                font=THEME["font_main"], width=width, height=1,
                padx=6, pady=3, wraplength=0,
            )

    def display_result(self, text):
        self.result_text.configure(state="normal")
        try:
            replace_text_preserve_view(self.result_text, text)
        finally:
            self.result_text.configure(state="disabled")
        return text

    def accept_result_control(self):
        if self.commits.operation_depth:
            return False
        text = self.commits.read_text(
            self.result_text, preserve_trailing_newlines=True,
        )
        return self.commits.submit_values(
            self.cfg, {"last_result_text": text}, self.root,
        ).request_satisfied

    def clear_all(self):
        """清空左右正文；设置、收藏、备份和运行日志保持。"""
        if self.commits.operation_depth:
            return
        with self.commits.operation():
            replace_text_keep_undo(self.patch_text, "")
            self.display_result("")
            self.patch_text._config_binding.commit("")
            self.commits.manager.accept(self.cfg, {"last_result_text": ""})
            self.commits.finish(self.root, include_session=True)
            self.log(self.result_task_label + "：已一键清空输入和结果")

    def result_section(self, title, content, cfg=None):
        return build_result_section(
            f"{current_timestamp_text()}｜{title}｜{self.result_task_label}",
            content,
        )

    def finish_result(self, text, updates=None, outcome="预演已完成"):
        history = self.cfg["last_result_text"]
        final = self.display_result(append_result_record(history, text))
        self.commits.manager.accept(
            self.cfg, {"last_result_text": final, **(updates or {})},
        )
        saved = self.commits.manager.save(include_session=True)
        if saved.status is SaveStatus.FAILED:
            safe_show_error(
                "结果未持久化",
                outcome + "。\n\n" + saved.failure_description
                + "\n\n完整结果和关联设置仍保留在已接受内存配置中。"
                "\n保存重试不会再次追加记录，也不会自动再次执行业务。",
                self.root,
            )
        return saved