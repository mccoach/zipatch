# -*- coding: utf-8 -*-

"""独立备份还原页面的恢复交互协调；不实现文件恢复或推导工作范围。"""

import traceback
import tkinter as tk

from pathlib import Path

from core.path_validation import strip_outer_quotes
from core.recovery_paths import checked_chain
from panels.base_panel import publication_failure_title

from services.patch_service import (
    apply_backup_restore, invalidate_preview, preview_backup_restore,
)
from ui.dialogs import create_managed_text_box
from ui.message_dialogs import safe_show_error, safe_show_info
from ui.operation_lock import locked_page
from ui.recovery_selection import select_backup_restore
from ui.theme import styled_button, styled_frame
from ui.widgets import open_path_with_default_app
from ui.window_manager import (
    center_window, register_popup, take_modal_control, unregister_popup,
)


def resolve_restore_source(config):
    """使用明确绝对来源，不借修改包的项目根或历史报告定位。"""
    source = strip_outer_quotes(config["restore_source_dir"])
    if not source:
        raise ValueError("请填写包含 recovery.json 和 backup.complete 的完整备份任务文件夹")
    path = Path(source)
    if not path.is_absolute():
        raise ValueError("备份来源文件夹必须是明确的绝对路径，不使用项目根文件夹作为基准")
    target, chain = checked_chain(path, include_observation=True)
    if chain[-1][1] != "directory":
        raise ValueError(f"备份来源不是既有普通任务文件夹：{target}")
    return target


def open_restore_source(panel):
    try:
        source = resolve_restore_source(panel.cfg)
    except (OSError, ValueError) as error:
        safe_show_error("打开备份来源失败", str(error), panel.root)
        return
    open_path_with_default_app(source, panel.root)


def open_last_backup_folder(panel):
    """只消费本会话实际任务结果，不解析持久化报告文字。"""
    if not panel.last_backup_root:
        safe_show_error(
            "打开失败", "本会话尚未生成可打开的备份任务文件夹。", panel.root,
        )
        return
    open_path_with_default_app(panel.last_backup_root, panel.root)



def show_restore_preview(panel, preview):
    """独立预检只读展示；关闭即消费该任务，不保留可执行缓存。"""
    dialog = None

    def close():
        invalidate_preview(preview)
        unregister_popup(dialog)
        dialog.destroy()
        return True

    try:
        dialog = tk.Toplevel(panel.root)
        dialog.title("备份还原 - 独立预演")
        dialog.transient(panel.root)
        take_modal_control(dialog)
        center_window(dialog, 1000, 760)
        bottom = styled_frame(dialog)
        bottom.pack(side="bottom", fill="x", padx=14, pady=12)
        styled_button(bottom, "关闭预演", close, width=14).pack(side="right")
        body = styled_frame(dialog)
        body.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        create_managed_text_box(
            body, "备份还原预演（关闭后任务作废）",
            preview.preview_text, height=28, mono=True, readonly=True,
            commits=panel.commits, enable_favorites=False, enable_clear=False,
            enable_wrap_toggle=False, enable_copy=True,
        )
        register_popup(dialog, close, exit_blocker=True)
        panel.root.wait_window(dialog)
    finally:
        invalidate_preview(preview)
        if dialog is not None and dialog.winfo_exists():
            unregister_popup(dialog)
            dialog.destroy()


def _prepare_preview(config, *, select_restore_scope, progress_func):
    source = resolve_restore_source(config)
    protection_directory = strip_outer_quotes(config["backup_dir"])
    if not protection_directory or not Path(protection_directory).is_absolute():
        raise ValueError("还原前备份位置必须是明确的绝对路径")
    # 用户只选择保护保存位置；材料布局基准自动使用来源上一级。
    # 内部基准不解释或改变清单目标，也不作为用户授权范围。
    return preview_backup_restore(
        restore_source_dir=str(source),
        backup_dir=protection_directory,
        backup_project_root=str(source.parent),
        select_restore_scope=select_restore_scope,
        progress_func=progress_func,
    )


def _remember_created_backup(panel, executor):
    protection = executor.protection
    if (
        protection is not None and protection.directory_results
        and executor.execution.backup_completed
    ):
        panel.last_backup_root = str(protection.task_root)


def run_backup_restore(panel, config, *, execute):
    """调用方已固定并保存配置、进入operation；页面只走本正式链。

    页面提供record_backup_restore_result，接受完整结果及配置更新。
    保存结果不提供再次执行恢复的入口。
    """
    preview = None
    with locked_page(panel):
        try:
            try:
                panel.set_status("正在准备备份还原预演...")
                panel.log("用户启动：备份还原 - 预演并还原" if execute else "用户启动：备份还原 - 仅预演")
                panel.commits.metrics["business_starts"] += 1
                from ui.restore_scope import make_recovery_selector

                preview = _prepare_preview(
                    config, progress_func=panel.progress,
                    select_restore_scope=make_recovery_selector(
                        panel.root, panel.commits,
                    ),
                )
                if not execute:
                    show_restore_preview(panel, preview)
                    panel.record_backup_restore_result(
                        preview.preview_text, {},
                        "备份还原独立预演已结束，任务已作废",
                    )
                    panel.set_status("备份还原独立预演已结束，任务已作废")
                    return

                accepted = select_backup_restore(
                    panel.root, preview,
                    keep_source_path=config["keep_restore_source_path"],
                    commits=panel.commits,
                )
                if not accepted:
                    invalidate_preview(preview)
                    panel.record_backup_restore_result(
                        preview.preview_text, {},
                        "恢复已取消，任务已作废，工作目标未改变",
                    )
                    panel.set_status("恢复已取消，任务已作废")
                    return

                panel.set_status("正在执行本次备份还原方案...")
                panel.commits.metrics["business_starts"] += 1
                result = apply_backup_restore(preview)
            except (OSError, ValueError) as error:
                if preview is not None:
                    invalidate_preview(preview)
                    _remember_created_backup(panel, preview.execution)
                title = publication_failure_title(error) or "备份还原未完整结束"
                report = (
                    (preview.preview_text + "\n\n" if preview is not None else "")
                    + str(error) + "\n\n" + traceback.format_exc()
                )
                panel.record_backup_restore_result(report, {}, title)
                panel.set_status(title)
                panel.log(f"{title}：{error}")
                safe_show_error(title, str(error), panel.root)
                return

            _remember_created_backup(panel, preview.execution)
            updates = {}
            if (
                result.complete_original_state
                and not config["keep_restore_source_path"]
            ):
                updates["restore_source_dir"] = ""
            outcome = (
                "全部对象原状态恢复完成" if result.complete_original_state else
                "所选对象原状态恢复完成，本次不是整份备份全部恢复"
            )
            saved = panel.record_backup_restore_result(
                preview.preview_text + "\n\n" + result.log_text,
                updates, outcome,
            )
            panel.set_status(outcome)
            panel.log(outcome)
            if saved.persisted:
                safe_show_info(
                    "恢复完成",
                    outcome + "\n备份材料没有删除。"
                    + (
                        "\n\n以下名称已独立重建；内容恢复，"
                        "不重建原硬链接关系：\n"
                        + "\n".join(str(path) for path in result.rebuilt_files)
                        if result.rebuilt_files else ""
                    ),
                    panel.root,
                )
            if config["open_backup_after_done"] and result.backup_root:
                open_path_with_default_app(result.backup_root, panel.root)
        finally:
            if preview is not None:
                invalidate_preview(preview)
