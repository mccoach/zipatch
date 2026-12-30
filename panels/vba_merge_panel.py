# -*- coding: utf-8 -*-

"""Excel阅读页：VBA和工作表用途共用工作线程交互生命周期。"""

import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from queue import Empty, Queue
from threading import Event
from traceback import format_exception

from services.excel_read_diagnostics import ExcelDiagnosticChannel


from core.constants import THEME

from core.file_observation import observe_file
from core.paths import resolve_output_path
from panels.base_panel import BasePanel
from services.vba_merge_service import export_open_excel
from services.excel_failure import format_excel_failure
from ui.excel_read_selection import select_excel_objects
from ui.message_dialogs import safe_show_info
from ui.operation_lock import locked_page
from ui.output_path import create_output_path_row
from ui.page_settings import create_page_settings
from ui.theme import styled_button, styled_frame

from ui.widgets import (
    open_path_with_default_app, resolve_output_file_conflict,
)


class VbaMergePanel(BasePanel):
    config_key = "vba_merge"

    def build(self):
        body = self.make_body()
        self.output_path = tk.StringVar(master=self, value=self.cfg["output_path"])
        create_output_path_row(body, self)
        _, _, variables = create_page_settings(
            body, self.commits, self.cfg,
            (
                ("open_after_done", "完成后打开成果", "打开本次UTF-8阅读文本"),
                ("force_overwrite", "直接覆盖已有成果", "只覆盖输出文本，不保存工作簿"),
            ),
        )
        for field, variable in variables.items():
            setattr(self, field, variable)
        actions = styled_frame(body, bg=THEME["bg_panel"])
        actions.pack(side="bottom", fill="x", pady=(10, 0))
        self.cancel_button = styled_button(
            actions, "终止导出", self.cancel_export, danger=True,
        )
        self.cancel_button.configure(state="disabled")
        self.cancel_button.pack(side="right", padx=(8, 0))
        styled_button(
            actions, "扫描已打开工作簿", self.run, accent=True,
        ).pack(side="right")
        tk.Label(
            body,
            text="使用步骤：扫描已打开工作簿 → 选择对象、范围和内容 → 导出阅读文本\n\n"
                 "• VBA代码与工作表可独立选择；留白使用UsedRange，明确范围与UsedRange取交集。\n"
                 "• 整行／整列不直接展开全网格；实际范围及涉及行列数见运行日志。\n"
                 "• 任务过大可点击“终止导出”；等待当前调用返回并完成资源归还，不强制打断Excel。\n"
                 "• UserForm同时读取设计与控件；工作表交互对象覆盖整张所选表，ActiveX仅外层。\n"
                 "• 公式与当前结果独立选择；格式、验证、显示等慢项按需勾选。\n"
                 "• 名称及绑定只记录表达式，不访问引用目标；敏感内容和资源按既定边界处理。\n"
                 "• 不保存、关闭、运行宏、主动计算或刷新；UserForm设计读取可能改变未保存标记。\n"
                 "• 扫描前请结束单元格编辑和Excel对话框，停止其他自动化、刷新及共同编辑。\n"
                 "• 扫描、选择、采集期间限制同实例普通交互，结束后恢复；这不是事务锁。\n"
                 "• 成果是阅读材料，不是工作簿备份；具体缺项见成果末尾“本次导出汇总”。",
            bg=THEME["bg_panel"], fg=THEME["fg_label"],
            font=THEME["font_main"], anchor="nw", justify="left",
            wraplength=1000,
        ).pack(fill="x", pady=(12, 0))
        self._running = None
        self.bind("<Destroy>", self._destroyed, add="+")


    def run(self):
        if self.commits.operation_depth or self._running is not None:
            return
        stack = ExitStack()
        transferred = False
        startup_completed = False
        try:
            stack.enter_context(self.commits.operation())
            stack.enter_context(locked_page(
                self, excluded_widgets=(self.cancel_button,),
            ))
            cfg = self.prepare({"output_path", "force_overwrite", "open_after_done"})
            if cfg is None:
                return
            selected = resolve_output_file_conflict(
                resolve_output_path(cfg["output_path"]),
                cfg["force_overwrite"], self.root,
            )
            if selected is None:
                return
            output = observe_file(selected, include_digest=True)
            requests = Queue()
            ready, cancelled = Event(), Event()
            answer = {"value": None}
            diagnostics = (
                ExcelDiagnosticChannel(
                    progress_sink=self.app.progress_log.publish,
                )
                if self.app.progress_log.enabled else None
            )

            def check_cancel():
                if cancelled.is_set():
                    from services.excel_read_diagnostics import ExcelReadCancelled
                    raise ExcelReadCancelled(
                        "Excel读取已请求终止，停止后续读取或发布；"
                        "资源归还结果由退出记录单独确认。"
                    )

            def request(kind, value):
                check_cancel()
                ready.clear()
                requests.put((kind, value))
                while not ready.wait(0.1):
                    check_cancel()
                check_cancel()
                return answer["value"]

            def choose(catalog):
                return request("objects", catalog)

            def recover_connection(detail):
                # 连接故障属于必要运行诊断，不受进度开关影响。
                self_message = "连接暂不可用，等待用户处理：\n" + detail
                requests.put(("diagnostic", self_message))
                return request("connection", detail)

            executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="ZipatchExcelRead",
            )
            try:
                future = executor.submit(
                    export_open_excel, output,
                    select_objects=choose, check_cancel=check_cancel,
                    report=diagnostics,
                    connection_recovery=recover_connection,
                    lifecycle_report=lambda message:
                    requests.put(("diagnostic", message)),
                    interactive_recovery=lambda description:
                    request("interactive", description),
                )
            except RuntimeError:
                executor.shutdown(wait=False, cancel_futures=True)
                raise
            self._running = {
                "stack": stack, "executor": executor, "future": future,
                "requests": requests, "ready": ready, "answer": answer,
                "cancelled": cancelled, "config": cfg, "after": None,
                "diagnostics": diagnostics,

            }
            transferred = True
            self.cancel_button.configure(state="normal")
            self.set_status("正在连接Excel；请先结束单元格编辑或Excel对话框")
            self.log("Excel：统一扫描已打开对象的模块与工作表")
            if diagnostics is not None:
                diagnostics(
                    "开始连接与扫描Excel；若Excel正在编辑单元格或显示对话框，"
                    "请先结束输入。等待响应不等于已经确认编辑状态。"
                )

            self._running["after"] = self.after(50, self._poll)
            startup_completed = True
        except (OSError, ValueError) as error:
            self.handle_error("Excel扫描准备", error)
        finally:
            if not transferred:
                stack.close()
            elif not startup_completed and self._running is not None:
                # 提交后台后，诊断窗或其他Tk初始化失败也不能丢失Future。
                # 通知停止并唤醒决定等待，继续观察同一个后台调用；
                # 真正退出后才由_poll归还页面锁，原程序异常仍自然传播。
                running = self._running
                running["cancelled"].set()
                running["ready"].set()
                if running["after"] is None:
                    running["after"] = self.after(50, self._poll)

    def cancel_export(self):
        """只通知本次后台取消；真实退出前保留页面锁及原Future。"""
        running = self._running
        if running is None or running["cancelled"].is_set():
            return
        running["cancelled"].set()
        running["answer"]["value"] = None
        running["ready"].set()
        self.cancel_button.configure(state="disabled")
        self.app.status_var.set(
            "正在终止导出，等待当前Excel调用返回及资源归还"
        )
        self.log(
            "用户请求终止Excel导出；不能强制打断已发起的COM调用。"
            "等待同一后台退出，不启动新任务，不保存或关闭Excel。"
            "若成果已经正式发布，终止请求不能撤销已发布文件。"
        )

    def _finish_running(self):
        running, self._running = self._running, None
        if running is None:
            return
        running["cancelled"].set()
        running["ready"].set()
        if running["after"] is not None:
            self.after_cancel(running["after"])
            running["after"] = None
        running["executor"].shutdown(wait=False, cancel_futures=True)
        running["stack"].close()
        self.cancel_button.configure(state="disabled")

    def _poll(self):
        running = self._running
        if running is None:
            return
        running["after"] = None
        completed = False
        try:
            # 这里只轮询业务决定和结果，进度直接交给全局通道。
            try:
                requested = running["requests"].get_nowait()
            except Empty:
                requested = None
            if requested is not None:
                kind, value = requested
                if kind == "diagnostic":
                    self.log("Excel阅读诊断：\n" + value)
                    return
                if running["cancelled"].is_set():
                    # 取消后只保留退出日志，不再弹出排队中的决定窗口。
                    running["answer"]["value"] = None
                    running["ready"].set()
                    return
                if kind == "interactive":
                    from ui.excel_task_decision import choose_excel_task_action

                    returned = False
                    try:
                        self.app.status_var.set("等待用户处理Excel原有交互锁")
                        running["answer"]["value"] = choose_excel_task_action(
                            self.root, "Excel原有交互锁 — 用户主动处理",
                            value,
                            (
                                ("unlock", "主动解锁并继续"),
                                ("cancel", "取消导出"),
                            ),
                        )
                        returned = True
                    finally:
                        if not returned:
                            running["cancelled"].set()
                        running["ready"].set()
                    return
                if kind == "connection":
                    from ui.excel_task_decision import choose_excel_task_action

                    returned = False
                    try:
                        self.set_status("等待处理Excel状态；处理后点击重试")
                        running["answer"]["value"] = choose_excel_task_action(
                            self.root, "暂时无法连接Excel",
                            "请结束单元格编辑或关闭Excel对话框，再点击重试。\n"
                            "可保持此窗口打开，返回Excel处理。\n"
                            "若仍失败，请查看诊断日志。",
                            (("retry", "重试"), ("cancel", "取消导出")),
                        )
                        returned = True
                    finally:
                        if not returned:
                            running["cancelled"].set()
                        running["ready"].set()
                    return
                if kind != "objects":
                    raise RuntimeError("未知Excel导出界面请求")
                catalog = value
                returned = False
                try:
                    running["answer"]["value"] = select_excel_objects(
                        self.root, self.commits, catalog,
                    )

                    returned = True
                finally:
                    if not returned or self._running is not running:
                        # 取消通知不代表后台已经退出。
                        # 窗口异常自然传播；现有轮询继续观察同一Future，
                        # 后台退出后才解除业务锁，不开放重入任务。
                        running["cancelled"].set()
                    running["ready"].set()
                if self._running is not running:
                    return
                self.set_status("正在一次采集所选代码与工作表...")
            if not running["future"].done() or not running["requests"].empty():
                return
            # Future退出后不会再生产请求；必要退出记录全部消费完毕，
            # 才发布最终结果和归还页面锁，不丢失尾部恢复证据。
            completed = True
            failure = running["future"].exception()
            if failure is not None:
                from services.excel_failure import (
                    ExcelReadRangeRejected, ExcelTaskCancelled,
                )

                if isinstance(failure, ExcelReadRangeRejected):
                    title = "未导出：指定范围没有有效交集"
                    self.log(
                        title + "\n" + str(failure)
                        + "\n后台已真实退出；交互恢复及STA释放"
                        "见本次退出记录。"
                    )
                    if running["diagnostics"] is not None:
                        running["diagnostics"](
                            "范围不适用，本次未发布新成果；"
                            "请重新扫描并调整选择。"
                        )
                    self.app.status_var.set(title)
                    safe_show_info(title, str(failure), self.root)
                    return
                if isinstance(failure, ExcelTaskCancelled):
                    self.log(
                        "Excel导出已取消，后台已真实退出。\n"
                        + str(failure)
                        + "\n已有输出文件保留；"
                        "交互归还及STA释放见本次退出记录。"
                    )
                    if running["diagnostics"] is not None:
                        running["diagnostics"](
                            "用户已取消，后台已经退出；"
                            "资源归还见本次退出记录。"
                        )
                    self.app.status_var.set("Excel导出已取消")
                    return
                detail = "".join(format_exception(
                    type(failure), failure, failure.__traceback__,
                ))
                # 完整错误属于运行诊断，不随进度机制关闭而丢失。
                self.log("Excel阅读任务失败，后台已经退出：\n" + detail)
                if running["diagnostics"] is not None:
                    running["diagnostics"](
                        "任务失败，后台已经退出；完整诊断见运行日志。"
                    )
                if not isinstance(
                    failure, (OSError, ValueError, ImportError),
                ):
                    # 程序异常保持原类型并在下面自然传播。
                    # 已发生的设置归还失败不能只藏在开发堆栈中。
                    self.handle_error(
                        "Excel阅读导出", format_excel_failure(failure),
                    )
            try:
                result = running["future"].result()
            except (OSError, ValueError, ImportError) as error:
                self.handle_error(
                    "Excel阅读导出", format_excel_failure(error),
                )
                return
            if running["diagnostics"] is not None:
                running["diagnostics"](
                    "任务正常结束；成果已发布：" + result.output_file
                )
            assessment = result.assessment
            if assessment is None:
                raise RuntimeError("正式Excel导出结果缺少统一读取结论")
            title = assessment["title"]
            message = (
                assessment["message"] + "\n\n"
                f"工作簿：{result.workbook_count} 个\n"
                f"完整代码组件：{result.component_count} 个\n"
                f"工作表：{result.sheet_count} 张\n"
                f"内容单元格：{result.cell_count} 个\n\n"
                "所选代码与工作表已合并到一份阅读文本；"
                "没有保存、关闭或主动重算工作簿，没有运行宏。\n"
                "正常反馈、真实读取缺项和策略限制已分别判断；"
                "发布完成不等于全部属性完整，待确认项不认定为程序故障。\n\n"
                f"输出：{result.output_file}"
            )
            self.set_status(title)
            self.log(title + "：" + result.output_file)
            safe_show_info(title, message, self.root)
            if running["config"]["open_after_done"]:
                open_path_with_default_app(result.output_file, self.root)
        finally:
            import sys

            if sys.exception() is not None and not completed:
                running["cancelled"].set()
                running["ready"].set()
            if completed:
                self._finish_running()
            elif self._running is running:
                running["after"] = self.after(50, self._poll)

    def _destroyed(self, event):
        if event.widget is not self or self._running is None:
            return
        running, self._running = self._running, None
        running["cancelled"].set()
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
            label="Excel阅读界面销毁",
        )
