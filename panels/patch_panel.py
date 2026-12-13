# -*- coding: utf-8 -*-

import traceback
import tkinter as tk
from pathlib import Path

from core.constants import THEME
from ui.message_dialogs import safe_ask_risk_confirm, safe_show_error, safe_show_info
from ui.widgets import open_path_with_default_app
from core.path_validation import normalize_windows_display_path
from core.paths import (
    get_initial_dir_from_path, validate_required_path,
)
from core.recovery_paths import identity

from ui.operation_lock import locked_page
from ui.page_settings import create_page_settings
from ui.patch_op_selection import PatchOpSelection
from core.result_text import append_result_record
from panels.base_panel import BasePanel, publication_failure_title
from ui.patch_interaction import (
    PatchInteraction, format_failure_summary, format_grouped_operations,
)
from services.patch_backup import resolve_backup_base_dir
from services.path_inputs import check_project_root, check_patch_backup
from services.patch_file_plan import patch_observation_kind
from ui.backup_restore import open_last_backup_folder

from services.patch_service import (
    apply_patch, invalidate_preview, preview_patch,
)

from ui.dialogs import create_managed_text_box
from ui.newline_settings import edit_newline_settings
from ui.theme import styled_button, styled_frame
from ui.widgets import browse_folder, create_entry_row



# 弹窗只提供概览；完整检查正文始终保留在预演报告中。
from ui.patch_interaction import FAILURE_REASON_CHARACTERS


class PatchPanel(PatchInteraction, BasePanel):
    config_key = "patch"

    def build(self):
        body = self.make_body()
        self.project_root = tk.StringVar(value=self.cfg["project_root"])
        self.backup_dir = tk.StringVar(value=self.cfg["backup_dir"])
        self.last_backup_root = ""
        self.project_root_entry = create_entry_row(
            body, "项目根文件夹", self.project_root,
            commits=self.commits, config=self.cfg, field="project_root", page="patch",
            history_key="patch.project_root",
            value_normalizer=normalize_windows_display_path,
            path_check=check_project_root,
            browse_command=lambda: browse_folder(
                self.project_root, "选择项目根文件夹", parent=self.root,
                commits=self.commits, history_key="patch.project_root",
            ),
            open_command=lambda: open_path_with_default_app(
                self.project_root.get(), self.root,
            ),
        )
        self.backup_dir_entry = create_entry_row(
            body, "备份保存位置", self.backup_dir,
            commits=self.commits, config=self.cfg, field="backup_dir", page="patch",
            history_key="patch.backup_dir",
            value_normalizer=normalize_windows_display_path,
            path_check=check_patch_backup,
            path_dependencies=(self.project_root,),
            browse_command=lambda: self.browse_project_relative_folder(
                self.backup_dir, "选择备份保存位置",
            ),
            open_command=self.open_configured_backup_dir,
            tooltip_text="相对路径基于项目根文件夹，绝对路径直接定位；执行时在此新建备份任务文件夹。",
        )
        _, _, variables = create_page_settings(
            body, self.commits, self.cfg,
            (
                ("open_backup_after_done", "完成后打开备份", "完成后打开本次修改备份"),
                ("normalize_text_newlines", "标准化换行", "按换行设置转换修改成果"),
                ("allow_multi_replace_exact", "允许多处精确替换", "允许 count 大于 1 的精确替换"),
                ("allow_delete", "允许删除（危险）", "允许删除文件或文件夹的修改包操作"),
            ),
            (

                ("newline", "换行设置", self.open_newline_settings),
            ),
        )
        for field, variable in variables.items():
            setattr(self, field, variable)
        area = styled_frame(body, bg=THEME["bg_panel"])
        area.pack(fill="both", expand=True, pady=(10, 0))
        area.grid_columnconfigure(0, weight=1, uniform="patch_text_columns")
        area.grid_columnconfigure(1, weight=1, uniform="patch_text_columns")
        area.grid_rowconfigure(0, weight=1)
        left, right = styled_frame(area), styled_frame(area)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.patch_text = create_managed_text_box(
            left, "修改包内容", self.cfg["patch_text"],
            height=22, mono=True, show_statistics=True,
            commits=self.commits, config=self.cfg,
            field="patch_text", page="patch", favorite_key="patch_text",
            wrap="none", enable_import_text=True,
            wrap_config_key="patch.patch_text",

            preserve_trailing_newlines=True, preserve_import_newlines=True,
            title_action_factory=lambda text, title_row:
            PatchOpSelection(text, title_row, self.commits),
        )
        self.result_text = create_managed_text_box(
            right, "预演 / 执行结果", self.cfg["last_result_text"],
            height=22, mono=True, readonly=True, commits=self.commits,
            enable_favorites=False, enable_copy=True,
            wrap="none", wrap_config_key="patch.result_text",
            on_content_changed=self.accept_result_control,
        )
        row = styled_frame(body, bg=THEME["bg_panel"])
        row.pack(fill="x", pady=(12, 0))
        row.grid_columnconfigure(0, weight=1, uniform="patch_text_columns")
        row.grid_columnconfigure(1, weight=1, uniform="patch_text_columns")
        left_actions = styled_frame(row, bg=THEME["bg_panel"])
        right_actions = styled_frame(row, bg=THEME["bg_panel"])
        left_actions.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        right_actions.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        styled_button(
            left_actions, "清空输入和结果", self.clear_all, compact=True,
        ).pack(side="left", padx=(0, 8))
        styled_button(
            left_actions, "打开本次备份", self.open_last_backup_dir, compact=True,
        ).pack(side="left")
        from ui.citation_warning import CitationWarning
        CitationWarning(self.patch_text, left_actions, self.commits)

        self.apply_button = styled_button(
            right_actions, "预演并执行", self.apply, danger=True,
        )
        self.apply_button.pack(side="right", padx=(8, 0))
        self.preview_button = styled_button(
            right_actions, "仅预演", self.preview, accent=True,
        )
        self.preview_button.pack(side="right")
        styled_button(
            right_actions, "修改包协议", self.show_protocol_doc,
        ).pack(side="right", padx=(0, 8))
        self.size_bottom_buttons(left_actions, right_actions)


    def resolve_project_relative_initial_dir(self, value):
        root_text = normalize_windows_display_path(self.project_root.get())
        if not root_text:
            return None
        from core.recovery_paths import checked_chain
        root, root_chain = checked_chain(
            Path(root_text).expanduser(), include_observation=True,
        )
        if root_chain[-1][1] != "directory":
            return None
        value = normalize_windows_display_path(value)
        target = Path(value).expanduser() if value else root
        if not target.is_absolute():
            target = root / target
        return get_initial_dir_from_path(str(target)) or str(root)

    def browse_project_relative_folder(self, variable, title):

        return browse_folder(
            variable, title,
            initial_dir=self.resolve_project_relative_initial_dir(variable.get()),
            parent=self.root, commits=self.commits,
            history_key="patch.backup_dir",
        )

    def open_configured_backup_dir(self):
        try:
            editors = self.commits.select("patch", {"project_root"})
            self.commits.submit_editors(editors, self.root)
            if any(editor.dirty for editor in editors):
                return
            path = resolve_backup_base_dir(
                self.cfg["project_root"], self.cfg["backup_dir"],
            )
        except (OSError, ValueError) as error:
            safe_show_error("打开失败", str(error), self.root)
            return
        open_path_with_default_app(str(path), self.root)

    def open_newline_settings(self):
        if edit_newline_settings(self.root, self.commits):
            self.log("换行设置已保存")

    def prepare_parameters(self):
        parameters = self.prepare({
            "project_root", "backup_dir", "open_backup_after_done",
            "allow_delete", "allow_multi_replace_exact",
            "normalize_text_newlines", "patch_text",
        })
        if parameters is not None:
            parameters["output_rules"] = (
                self.commits.prepare_rule(
                    self.config_data["settings"], "crlf_file_list", "file",
                ) if parameters["normalize_text_newlines"] else None
            )
        return parameters

    def run_preview(self, cfg):
        """消费本次固定参数；计算结果不写入面板或配置状态。"""
        project = validate_required_path(cfg["project_root"], "项目根文件夹")

        patch = validate_required_path(cfg["patch_text"], "修改包内容")
        from ui.patch_link_authorization import make_patch_scope_authorizer
        return preview_patch(
            authorize_patch_scope=make_patch_scope_authorizer(
                self.root, self.commits,
            ),

            output_rules=cfg["output_rules"],
            normalize_text_newlines=cfg["normalize_text_newlines"],
            project_root=project, patch_text=patch,
            allow_delete=cfg["allow_delete"],
            allow_multi_replace_exact=cfg["allow_multi_replace_exact"],
            backup_dir=cfg["backup_dir"],
            progress_func=self.progress,
        )

    def preview_failure(self, error, cfg):
        content = "【Dry Run 失败】\n\n" + str(error) + "\n\n" + traceback.format_exc()
        self.finish_result(
            self.result_section("Dry Run 失败", content, cfg),
            outcome="预演未能完成，以下保存失败仅针对失败报告",
        )
        self.set_status("Dry Run 失败")
        reason = str(error)
        if len(reason) > FAILURE_REASON_CHARACTERS:
            reason = (
                reason[:FAILURE_REASON_CHARACTERS]
                + "…（完整错误见报告）"
            )
        safe_show_error(
            "Dry Run 失败",
            "预演未能完成，本次不执行工作目标修改。\n\n"
            f"错误类型：{type(error).__name__}\n"
            f"主要原因：{reason}\n\n"
            "完整错误及上下文已保留在结果报告中。"
            "请排除问题后重新预演。",
            self.root,
        )

    def failure_message(self, result):
        failures = tuple(check for check in result.check_results if not check.ok)
        single = sum(check.op_type != "global_contract" for check in failures)
        return format_failure_summary(
            result.check_results,
            (
                "Dry Run 未通过，整包禁止执行.", "",
                f"操作总数：{len(result.patch['operations'])}",
                f"单项检查失败：{single}；全局检查失败：{len(failures) - single}",
                "最终可执行 OP：0",
                "单项检查通过不表示取得部分执行资格。",
                "本次没有开始工作目标修改。",
            ),
        )

    def preview(self):
        if self.commits.operation_depth:
            return
        with self.commits.operation(), locked_page(self):
            return self._preview()

    def _preview(self):
        cfg = self.prepare_parameters()
        if cfg is None:
            return

        self.set_status("正在执行 Dry Run 预演...")
        result = None
        try:
            try:
                self.commits.metrics["business_starts"] += 1
                result = self.run_preview(cfg)
            except (OSError, ValueError) as error:
                self.preview_failure(error, cfg)
                return
            self.set_status("Dry Run 预演完成")
            self.log("Dry Run 预演完成")
            saved = self.finish_result(
                self.result_section("Dry Run 预演", result.preview_text, cfg),
            )
            if result.failed_count:
                safe_show_error(
                    "Dry Run 存在失败项", self.failure_message(result), self.root,
                )
            elif saved.persisted:
                safe_show_info(
                    "Dry Run 完成",
                    "校验完成，请查看右侧预演结果。\n"
                    "本次独立预演结束后任务作废；执行时会重新准备并确认。",
                    self.root,
                )
        finally:
            if result is not None:
                invalidate_preview(result)

    def build_apply_operation_summary(self, cfg, preview):
        """确认范围只从固定计划派生，不读取磁盘或消费内部执行单元。"""
        groups = [
            ("create", "新增文件"), ("create_dir", "创建文件夹"),
            ("overwrite", "覆盖已有路径"), ("append_text", "追加文本"),
            ("replace_exact", "精确替换"), ("replace_between", "锚点区间替换"),
            ("rename_file", "文件改名"), ("move_file", "移动文件"),
            ("copy_file", "复制文件"), ("rename_dir", "文件夹改名"),
            ("move_dir", "移动文件夹"), ("copy_dir", "复制文件夹"),
            ("delete_file", "删除文件"), ("delete_dir", "删除文件夹"),
            ("skip", "固定跳过"),
        ]
        actions = preview.execution.plan.actions
        paths = {key: [] for key, _ in groups}
        counts = {key: 0 for key, _ in groups}
        object_paths = {"file": set(), "directory": set()}
        absent_paths = {"file": set(), "directory": set()}
        replacements = 0
        for action in actions:
            operation = action.payload
            kind = operation["op"]

            # expectations 已持有实际源、目标身份及预演存在性。
            # 不存在的目标没有实体类型，按已校验操作的文件/目录语义分类。
            for expected in action.expectations:
                observed_kind = patch_observation_kind(expected)
                object_kind = (
                    "file" if observed_kind == "file_symlink" else
                    "directory" if observed_kind in (
                        "directory_symlink", "junction",
                    ) else observed_kind
                )
                if object_kind == "absent":
                    object_kind = "directory" if kind.endswith("_dir") else "file"
                if object_kind not in object_paths:
                    raise ValueError("执行确认遇到固定计划中的非法对象类型")
                path_key = identity(expected.path)
                object_paths[object_kind].add(path_key)
                if observed_kind == "absent":
                    absent_paths[object_kind].add(path_key)

            display = operation["path"]
            group = kind
            if not action.execute:
                group = "skip"
            elif kind == "write_file":
                group = (
                    "create" if action.expectations[0].kind == "absent"
                    else "overwrite"
                )
            if "new_path" in operation:
                display += " -> " + operation["new_path"]
                if (
                    action.execute
                    and patch_observation_kind(action.expectations[1]) != "absent"
                ):
                    group = "overwrite"
            counts[group] += 1
            if group == "replace_exact":
                replacements += int(operation["count"])
            if display not in paths[group]:
                paths[group].append(display)
        existing = {
            "overwrite", "append_text", "replace_exact", "replace_between",
            "rename_file", "move_file", "copy_file", "rename_dir",
            "move_dir", "copy_dir", "delete_file", "delete_dir",
        }
        return {
            "groups": groups, "paths": paths, "counts": counts,
            "replacements": replacements, "existing": existing,

            "total_op_count": len(actions),
            "file_path_count": len(object_paths["file"]),
            "directory_path_count": len(object_paths["directory"]),
            "absent_file_path_count": len(absent_paths["file"]),
            "absent_directory_path_count": len(absent_paths["directory"]),
        }

    def format_grouped_file_list(self, summary, only_existing=False):
        return format_grouped_operations({
            **summary,
            "record_label": "路径",
            "headings": (
                f"总 OP：{summary['total_op_count']} 个（包含固定跳过，不代表提交数量）。",
                f"涉及路径：文件 {summary['file_path_count']} 个；"
                f"文件夹 {summary['directory_path_count']} 个。",
                "其中预演时尚不存在："
                f"文件目标 {summary['absent_file_path_count']} 个；"
                f"文件夹目标 {summary['absent_directory_path_count']} 个。",
                "路径按实际身份去重；双路径操作计入源和目标，文件夹内部对象不展开统计。",
                "尚不存在的目标按操作类型分类，不表示对应对象已经存在。",
            ),
        }, only_existing)

    def confirm_apply_execution(self, cfg, patch):
        summary = self.build_apply_operation_summary(cfg, patch)
        backup = (
            "本次强制备份：全部必要原状态及完整清单保存成功后才开始修改。"
            "\n备份失败清理本次任务目录，清理失败提示人工处理。"
            "\n工作失败自动恢复完整原备份，不生成二次备份，不自动续执行。"
            "\n执行消费固定成果；操作期间请勿外部修改涉及文件。"
        )
        return safe_ask_risk_confirm(
            "执行确认",
            "即将执行文件修改。\n\n" + backup + "\n\n【本次操作清单】\n\n"
            + self.format_grouped_file_list(summary) + "\n\n确认执行？",
            self.root,
        )

    def apply(self):
        if self.commits.operation_depth:
            return
        with self.commits.operation(), locked_page(self):
            return self._apply()

    def _apply(self):
        cfg = self.prepare_parameters()
        if cfg is None:
            return

        self.set_status("正在执行 Dry Run 预演...")
        preview = None
        try:
            try:
                self.commits.metrics["business_starts"] += 1
                preview = self.run_preview(cfg)
            except (OSError, ValueError) as error:
                self.preview_failure(error, cfg)
                return

            self.set_status("Dry Run 预演完成")
            self.log("Dry Run 预演完成")
            report = self.result_section("Dry Run 预演", preview.preview_text, cfg)
            history = self.cfg["last_result_text"]
            self.display_result(append_result_record(history, report))
            if preview.failed_count:
                self.finish_result(report)
                safe_show_error(
                    "Dry Run 未通过，整包禁止执行",
                    self.failure_message(preview), self.root,
                )
                return
            if not self.confirm_apply_execution(cfg, preview):
                invalidate_preview(preview)
                self.set_status("本次操作已取消，任务已作废")
                self.finish_result(
                    report,
                    outcome="本次操作已取消，任务已作废，工作目标未修改",
                )
                return

            try:
                self.set_status("正在执行修改包...")
                self.commits.metrics["business_starts"] += 1
                result = apply_patch(preview)
            except (OSError, ValueError) as error:
                title = publication_failure_title(error) or "执行失败"
                content = str(error) + "\n\n" + traceback.format_exc()
                self.finish_result(
                    report + "\n\n" + self.result_section(title, content, cfg),
                    outcome="执行流程已停止；以下保存失败仅针对本次结果记录",
                )
                self.set_status(title)
                protection = preview.execution.protection
                if (
                    protection is not None
                    and preview.execution.backup_completed
                    and protection.directory_results
                ):
                    self.last_backup_root = str(protection.task_root)
                safe_show_error(
                    title,
                    str(error)
                    + "\n\n请以上述失败处理结果判断当前状态。"
                    "\n最后清理或回滚失败时，请人工处理。"
                    "\n旧任务已失效，不会自动再次执行修改包。",
                    self.root,
                )
                return

            self.last_backup_root = result.backup_root
            saved = self.finish_result(
                report + "\n\n" + self.result_section("执行结果", result.log_text, cfg),
                outcome="文件修改已经完成",
            )
            self.set_status("修改包执行完成")
            self.log(f"文件修改已经完成，本次备份路径：{result.backup_root}")
            if saved.persisted:
                safe_show_info("执行完成", "业务已完成，请查看执行结果。", self.root)
            if cfg["open_backup_after_done"] and result.backup_root:
                open_path_with_default_app(result.backup_root, self.root)
        finally:
            if preview is not None:
                invalidate_preview(preview)

    def open_last_backup_dir(self):
        return open_last_backup_folder(self)

    def show_protocol_doc(self):
        from ui.protocol_doc import ProtocolDocWindow
        return ProtocolDocWindow(self, "text")
