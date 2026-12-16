# -*- coding: utf-8 -*-

"""Excel修改页及独立整本恢复；Tk不持有原生引用。"""

import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Queue
from threading import Event
from traceback import format_exception
from tkinter import filedialog

from core.constants import THEME
from core.excel_patch import parse_excel_patch
from core.result_text import append_result_record
from panels.base_panel import BasePanel
from services.excel_patch_service import ExcelPatchExecutionError, run_excel_patch
from services.excel_backup_restore_service import restore_excel_backup
from services.excel_failure import format_excel_failure
from ui.dialogs import create_managed_text_box
from ui.message_dialogs import safe_ask_risk_confirm, safe_show_error, safe_show_info
from ui.operation_lock import locked_page
from ui.page_settings import create_page_settings
from ui.patch_interaction import (
    PatchInteraction, format_failure_summary, format_grouped_operations,
)
from ui.patch_op_selection import PatchOpSelection
from ui.protocol_doc import ProtocolDocWindow
from ui.theme import styled_button, styled_frame
from ui.widgets import open_path_with_default_app


class ExcelPatchPanel(PatchInteraction, BasePanel):
    config_key = "excel_patch"
    result_task_label = "Excel信息修改"

    def build(self):
        body = self.make_body()
        self.running = None
        self.last_backup_path = ""
        tk.Label(
            body,
            text="修改当前已打开工作簿，先保存同目录整本副本，不自动保存原工作簿。"
                 "失败停止，可能保留部分修改，没有自动回滚。\n"
                 "恢复备份是独立整本操作：先备份当前，再关闭不保存、替换并重开。"
                 "请停止其他自动化、刷新及共同编辑。",
            bg=THEME["bg_panel"], fg=THEME["fg_label"],
            font=THEME["font_main"], anchor="w", justify="left", wraplength=1000,
        ).pack(fill="x", pady=(0, 4))
        create_page_settings(
            body, self.commits, self.cfg,
            ((
                "open_backup_after_done", "完成后打开备份",
                "打开本次副本所在文件夹，不自动打开副本",
            ),),
        )
        area = styled_frame(body, bg=THEME["bg_panel"])
        area.pack(fill="both", expand=True, pady=(10, 0))
        area.grid_columnconfigure(0, weight=1, uniform="excel_patch_columns")
        area.grid_columnconfigure(1, weight=1, uniform="excel_patch_columns")
        area.grid_rowconfigure(0, weight=1)
        left, right = styled_frame(area), styled_frame(area)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.patch_text = create_managed_text_box(
            left, "修改包内容", self.cfg["patch_text"], height=22,
            mono=True, show_statistics=True, commits=self.commits,
            config=self.cfg, field="patch_text", page=self.config_key,
            favorite_key="excel_patch_text", wrap="none", enable_import_text=True,
            wrap_config_key="excel_patch.patch_text",

            preserve_trailing_newlines=True, preserve_import_newlines=True,
            title_action_factory=lambda text, tools: PatchOpSelection(
                text, tools, self.commits,
                op_ranges=lambda source: parse_excel_patch(source).op_ranges,
            ),
        )
        self.result_text = create_managed_text_box(
            right, "预演 / 执行结果", self.cfg["last_result_text"],
            height=22, mono=True, readonly=True, commits=self.commits,
            enable_favorites=False, enable_copy=True, wrap="none",
            wrap_config_key="excel_patch.result_text",
            on_content_changed=self.accept_result_control,
        )
        row = styled_frame(body, bg=THEME["bg_panel"])
        row.pack(fill="x", pady=(12, 0))
        row.grid_columnconfigure(0, weight=1, uniform="excel_patch_columns")
        row.grid_columnconfigure(1, weight=1, uniform="excel_patch_columns")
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

        styled_button(
            right_actions, "预演并执行", lambda: self.run(True),
            danger=True, compact=True,
        ).pack(side="right", padx=(6, 0))
        styled_button(
            right_actions, "仅预演", lambda: self.run(False),
            accent=True, compact=True,
        ).pack(side="right", padx=(6, 0))

        styled_button(
            right_actions, "恢复备份", self.restore_backup,
            danger=True, compact=True,
        ).pack(side="right", padx=(6, 0))
        styled_button(
            right_actions, "修改包协议", self.show_protocol_doc, compact=True,
        ).pack(side="right")

        self.size_bottom_buttons(left_actions, right_actions)
        self.bind("<Destroy>", self.destroyed, add="+")

    def show_protocol_doc(self):
        return ProtocolDocWindow(self, "excel")

    def open_last_backup_dir(self):
        if not self.last_backup_path:
            safe_show_error("打开失败", "本会话尚未取得已确认副本。", self.root)
            return
        open_path_with_default_app(Path(self.last_backup_path).parent, self.root)


    def confirm_execution(self, preview):
        return safe_ask_risk_confirm(
            "Excel修改执行确认",
            "先SaveCopyAs保存当前内存整本副本，再修改。\n"
            "原工作簿不自动保存、关闭或重开；失败不自动回滚。\n"
            "改名不自动重构引用；UserForm删除包括设计与控件。\n\n"
            + format_grouped_operations(preview.summary)
            + "\n\n确认执行？",
            self.root, danger=True,
        )

    def failure_message(self, preview):
        return format_failure_summary(
            (*preview.check_results, *preview.global_checks),
            (
                "Dry Run 未通过，整包禁止执行。",
                f"操作总数：{len(preview.patch.operations)}",
                "本次没有启动副本备份或组件修改。",
            ),
            object_label="组件／工作簿",
        )

    def preview_section(self, preview):
        return self.result_section(
            "Dry Run 预演",
            preview.preview_text + "\n" + format_grouped_operations(preview.summary),
        )

    def run(self, execute):
        if self.running is not None or self.commits.operation_depth:
            return
        stack = ExitStack()
        transferred = False
        try:
            stack.enter_context(self.commits.operation())
            cfg = self.prepare({"patch_text", "open_backup_after_done"})
            if cfg is None:
                return
            if not cfg["patch_text"].strip():
                safe_show_error("参数未填写完整", "请先粘贴Excel修改包。", self.root)
                return
            stack.enter_context(locked_page(self))
            self.start_worker(
                stack, cfg, "patch", run_excel_patch,
                (cfg["patch_text"],), {"execute": execute},
            )
            transferred = True
        finally:
            if not transferred:
                stack.close()

    def restore_backup(self):
        if self.running is not None or self.commits.operation_depth:
            return
        stack = ExitStack()
        transferred = False
        try:
            stack.enter_context(self.commits.operation())
            cfg = self.prepare({"open_backup_after_done"})
            if cfg is None:
                return
            stack.enter_context(locked_page(self))
            self.start_worker(
                stack, cfg, "restore", restore_excel_backup, (), {},
            )
            transferred = True
        finally:
            if not transferred:
                stack.close()

    def start_worker(self, stack, cfg, task, action, arguments, keywords):
        queue, aborted, ready = Queue(), Event(), Event()
        answer = {"value": False}

        def check_cancel():
            # 仅协调界面异常或销毁触发；没有用户中途停止入口。
            if aborted.is_set():
                raise ValueError(
                    "任务协调界面已失效，禁止继续后台操作；"
                    "已经发生的改变不自动撤销"
                )

        def request(kind, value):
            check_cancel()
            ready.clear()
            queue.put((kind, value))
            while not ready.wait(0.1):
                check_cancel()
            check_cancel()
            return answer["value"]

        def confirm(value):
            return request("confirm", value)

        if task == "restore":
            keywords = {
                **keywords,
                "select_target": lambda choices: request("target", choices),
                "select_source": lambda target, issue:
                request("source", (target, issue)),
                "decide": lambda title, description, choices:
                request("decision", (title, description, choices)),
                "diagnostic_report": lambda message:
                queue.put(("diagnostic", message)),
            }

        executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ZipatchExcelWork",
        )
        try:
            future = executor.submit(
                action, *arguments, **keywords,
                confirm=confirm, check_cancel=check_cancel,
                report=(
                    (lambda message: queue.put(("progress", message)))
                    if self.app.progress_log.enabled else None
                ),
            )
        except RuntimeError:
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        self.running = {
            "stack": stack, "executor": executor, "future": future,
            "queue": queue, "aborted": aborted, "ready": ready,
            "answer": answer, "after": None, "section": "", "config": cfg,
            "task": task,
        }
        self.set_status("正在准备Excel任务...")
        self.log("用户启动：" + ("Excel信息修改" if task == "patch" else "Excel整本恢复"))
        self.commits.metrics["business_starts"] += 1
        self.running["after"] = self.after(50, self.poll)

    def poll(self):
        running = self.running
        if running is None:
            return
        running["after"] = None
        finished = False
        try:
            for _ in range(100):
                try:
                    kind, value = running["queue"].get_nowait()
                except Empty:
                    break
                if kind == "progress":
                    progress = self.progress
                    if progress is not None:
                        progress("Excel：" + value)
                    continue
                if kind == "diagnostic":
                    self.log("Excel恢复诊断：\n" + value)
                    continue
                returned = False
                try:
                    if running["aborted"].is_set():
                        running["answer"]["value"] = None
                    elif kind == "target":
                        from ui.excel_restore_target import select_restore_target
                        running["answer"]["value"] = select_restore_target(
                            self.root, value,
                        )
                    elif kind == "decision":
                        from ui.excel_task_decision import choose_excel_task_action

                        title, description, choices = value
                        self.set_status("等待用户决定；可返回Excel处理")
                        running["answer"]["value"] = choose_excel_task_action(
                            self.root, title, description, choices,
                        )
                    elif kind == "source":
                        target, issue = value
                        if issue:
                            safe_show_error(
                                "来源备份未接受，请重新选择",
                                issue, self.root,
                            )
                        selected = filedialog.askopenfilename(
                            title="选择来源备份（不选择目标本身）",
                            initialdir=str(Path(target).parent),
                            filetypes=[("Excel", "*.xlsx *.xlsm *.xlsb *.xls")],
                            parent=self.root,
                        )
                        running["answer"]["value"] = selected or None
                    elif running["task"] == "patch":
                        running["section"] = self.preview_section(value)
                        self.display_result(append_result_record(
                            self.cfg["last_result_text"], running["section"],
                        ))
                        running["answer"]["value"] = self.confirm_execution(value)
                    else:
                        running["section"] = self.result_section("整本恢复预检", value)
                        self.display_result(append_result_record(
                            self.cfg["last_result_text"], running["section"],
                        ))
                        running["answer"]["value"] = safe_ask_risk_confirm(
                            "备份当前并恢复", value, self.root, danger=True,
                        )
                    returned = True
                finally:
                    if not returned:
                        running["aborted"].set()
                    running["ready"].set()
            if not running["future"].done() or not running["queue"].empty():
                return
            finished = True
            failure = running["future"].exception()
            if failure is not None:
                from services.excel_failure import ExcelTaskCancelled

                if isinstance(failure, ExcelTaskCancelled):
                    task_label = (
                        "Excel信息修改" if running["task"] == "patch"
                        else "Excel整本恢复"
                    )
                    content = (
                        task_label + "已取消，后台已真实退出。\n"
                        + str(failure)
                        + "\n本次取消不重新执行任务。"
                    )
                    self.log(content)
                    self.finish_result(
                        running["section"] + "\n"
                        + self.result_section("任务已取消", content),
                        outcome=task_label + "已取消；结果保存不会重新执行任务",
                    )
                    self.app.status_var.set(task_label + "已取消")
                    return
                if isinstance(failure, ExcelPatchExecutionError):
                    if failure.backup_path:
                        self.last_backup_path = failure.backup_path
                    if failure.preview is not None and not running["section"]:
                        running["section"] = self.preview_section(failure.preview)
                detail = "".join(format_exception(
                    type(failure), failure, failure.__traceback__,
                ))
                self.log("Excel任务开发诊断：\n" + detail)
                business_failure = isinstance(
                    failure, (OSError, ValueError, ImportError),
                )
                if isinstance(failure, ExcelPatchExecutionError):
                    # str保留该异常的正式report，附注也进入主要报告。
                    content = format_excel_failure(failure)
                elif business_failure:
                    content = (
                        "【Excel任务未完整结束】\n"
                        "任务：" + (
                            "Excel信息修改" if running["task"] == "patch"
                            else "Excel整本恢复"
                        )
                        + "\n错误类型：" + type(failure).__name__
                        + "\n\n【失败原因与实际阶段】\n"
                        + format_excel_failure(failure)
                        + "\n\n停止后续，不自动回滚或重试。"
                        "\n没有完整任务结果，不认定本次成功。"
                        "\n详细程序调用位置保留在运行日志。"
                    )
                else:
                    content = (
                        "【程序异常，任务未完整结束】\n"
                        "错误类型：" + type(failure).__name__
                        + "\n原因：" + format_excel_failure(failure)
                        + "\n请提交本次修改包和运行日志中的完整开发诊断。"
                        "\n不继续执行、不自动重试；此前改变须按实际现场核对。"
                    )
                self.finish_result(
                    running["section"] + "\n"
                    + self.result_section("任务未完整结束", content),
                    outcome="任务停止；结果保存不会重新执行Excel任务",
                )
                self.set_status("Excel任务未完整结束")
                safe_show_error(
                    "Excel任务未完整结束",
                    "本次任务没有完整完成。\n"
                    "请查看右侧报告中的失败阶段、目标路径、相关OP和排错信息。"
                    "\n完整程序调用位置另存运行日志。"
                    "\n停止后续，不自动回滚或重试。",
                    self.root,
                )
                # 程序缺陷仍自然暴露；已记录上下文并在finally释放页面锁。
                if not isinstance(failure, (OSError, ValueError, ImportError)):
                    running["future"].result()
                return
            result = running["future"].result()
            if running["task"] == "restore":
                if result.backup_path:
                    self.last_backup_path = result.backup_path
                saved = self.finish_result(
                    running["section"] + "\n" + self.result_section("整本恢复结果", result.report),
                    outcome="整本恢复流程已结束",
                )
                self.set_status("整本恢复完成" if result.outcome == "completed" else "整本恢复已取消")
                if saved.persisted:
                    safe_show_info("整本恢复结果", result.report, self.root)
            else:
                if result.preview is None:
                    raise RuntimeError("Excel修改结果缺少正式预演")
                section = running["section"] or self.preview_section(result.preview)
                if result.outcome == "rejected":
                    self.finish_result(section, outcome="预演未通过，未执行")
                    self.set_status("Dry Run 未通过，整包禁止执行")
                    safe_show_error("Dry Run 存在失败项", self.failure_message(result.preview), self.root)
                    return
                if not result.executed:
                    self.finish_result(
                        section,
                        outcome="已取消" if result.outcome == "cancelled" else "独立预演完成",
                    )
                    self.set_status("任务已取消" if result.outcome == "cancelled" else "独立预演完成")
                    return
                self.last_backup_path = result.backup_path
                saved = self.finish_result(
                    section + "\n" + self.result_section("执行结果", result.execution_text),
                    outcome="Excel内存修改完成",
                )
                self.set_status("Excel修改完成，尚未保存")
                if saved.persisted:
                    safe_show_info(
                        "Excel修改完成",
                        "修改已在当前工作簿内存中完成，尚未由程序保存。"
                        "\n请在Excel检查后自行决定是否保存。"
                        "\n修改前副本：" + result.backup_path,
                        self.root,
                    )
            if result.outcome == "completed" and running["config"]["open_backup_after_done"]:
                self.open_last_backup_dir()
        finally:
            import sys

            if sys.exception() is not None and not finished:
                # 任一结果消费异常均通知原后台停止后续，
                # 仍等待同一Future退出后归还锁，不重放任务。
                running["aborted"].set()
                running["ready"].set()
            if finished:
                self.running = None
                running["executor"].shutdown(wait=False, cancel_futures=True)
                running["stack"].close()
            elif self.running is running:
                running["after"] = self.after(50, self.poll)

    def destroyed(self, event):
        if event.widget is not self or self.running is None:
            return
        running, self.running = self.running, None
        running["aborted"].set()
        running["ready"].set()
        if running["after"] is not None:
            self.root.after_cancel(running["after"])
            running["after"] = None
        from ui.realtime_input import observe_future_exit

        def cleanup():
            running["executor"].shutdown(wait=False, cancel_futures=True)
            running["stack"].close()

        observe_future_exit(
            self.root, running["future"], cleanup,
            label="Excel修改／整本恢复界面销毁",
        )
