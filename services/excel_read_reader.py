# -*- coding: utf-8 -*-

"""统一已打开Excel目录、VBA绑定与一次采集窗口。

工作簿身份和归属由共同工作表读取器绑定拥有。
本类只增加对应工程绑定，不构造第二读取器或第二STA生命周期。
"""

import sys
from contextlib import contextmanager

from services.excel_failure import ExcelSettingsRestoreError

from core.excel_read_selection import ExcelReadCatalog
from core.vba_text import (
    COMPONENT_LABELS, VbaComponentChoice, VbaComponentText,
    VbaInstanceScan, VbaScanCatalog, VbaWorkbookScan,
)
from services.excel_sheet_reader import ExcelSheetReader
from services.excel_vba_reader import (
    require_vba_design_state, resolve_vba_component, vba_component_inventory,
)


class ExcelReadReader(ExcelSheetReader):
    def __init__(self):
        super().__init__()
        self._code_bindings = []
        self._read_catalog = None
        self._capture_workbooks = None

    def scan(self, output, check_cancel):
        if self._read_catalog is not None:
            raise ValueError("统一阅读任务只扫描一次")
        # 调序用于避免工程尚未准备时将空CodeName固定进工作表目录。
        # 工程、组件和代码行数仍只作原有元信息扫描，不读取源码；
        # 最终目录建立后不再接受变化后的名称或身份作为新基线。
        sheets = super().scan_open_workbooks(
            output, check_cancel,
            prepare_workbook=lambda index, workbook:
            self._prepare_code_binding(index, workbook, check_cancel),
        )
        vba_workbooks, choices, notices = [], [], []
        for workbook_scan in sheets.workbooks:
            check_cancel()
            original = self._bindings[workbook_scan.index]
            self.check_workbook(workbook_scan.index)
            binding = self._code_bindings[workbook_scan.index]
            unavailable = binding["unavailable"]
            components, unsupported = [], []

            if binding["project"] is not None and not unavailable:
                document_owners = {
                    choice.code_name: choice.name
                    for choice in workbook_scan.sheets
                }
                document_owners[binding["workbook_code_name"]] = None
                for name, kind, line_count in binding["component_metadata"]:
                    check_cancel()
                    if kind not in COMPONENT_LABELS:
                        unsupported.append((name, kind))
                        continue
                    if kind == 100 and name not in document_owners:
                        unsupported.append((name, kind))
                        continue
                    components.append(VbaComponentChoice(
                        workbook_scan.index, name, kind, line_count,
                        document_owners[name] if kind == 100 else None,
                    ))

            if unavailable:
                notices.append(
                    f"{workbook_scan.path}：{unavailable}；"
                    "本次没有可选VBA组件，工作表仍可选择。"
                )
            elif not components:
                notices.append(f"{workbook_scan.path}：没有可导出的VBA组件。")
            if unsupported:
                notices.append(
                    f"{workbook_scan.path}：未纳入的代码组件："
                    + "、".join(name for name, _ in unsupported),
                )

            choices.extend(components)
            vba_workbooks.append(VbaWorkbookScan(
                workbook_scan.index, workbook_scan.instance_index,
                workbook_scan.path, original["name"],
                tuple(components), tuple(unsupported),
            ))
            self.check_workbook(workbook_scan.index)

        instances = tuple(
            VbaInstanceScan(
                number, pid,
                tuple(
                    workbook.index for workbook in sheets.workbooks
                    if workbook.instance_index == number
                ),
            )
            for number, (_, _, pid) in enumerate(self._applications)
        )
        vba = VbaScanCatalog(
            instances, tuple(vba_workbooks), tuple(choices), tuple(notices),
        )
        self._read_catalog = ExcelReadCatalog(sheets, vba)
        return self._read_catalog

    def _prepare_code_binding(self, index, workbook, check_cancel):
        """工作表快照之前完成原有工程及组件元信息准备。

        Excel可能在工程访问前返回空CodeName，因此先完成工程、
        组件及CodeModule行数查询，再由工作表读取器取得最终目录。
        不打开编辑器、不运行宏、不读取源码、不修改工作簿属性。
        工程不可访问的原政策保持；身份或目录变化仍停止任务。
        """
        if index != len(self._code_bindings):
            raise ValueError("工程准备顺序与工作簿目录不一致")
        project = None
        project_id = None
        inventory = ()
        component_metadata = []
        workbook_code_name = None
        unavailable = ""
        check_cancel()
        try:
            if bool(workbook.HasVBProject):
                project = workbook.VBProject
        except self.com_error as error:
            unavailable = f"VBA工程不可访问：{error}"

        if project is not None:
            # 运行、中断及非法状态不能降为代码不可选后继续。
            if int(project.Protection) == 0:
                mode = project.Mode
                if type(mode) is not int or mode != 2:
                    raise ValueError(
                        f"{workbook.FullName}：VBA工程不处于待机设计状态；"
                        f"Mode={mode!r}。本次停止，请先结束运行或中断；"
                        "不自动停止宏或重置调试。"
                    )
            try:
                require_vba_design_state(project)
            except (ValueError, self.com_error) as error:
                unavailable = str(error)

        if project is not None and not unavailable:
            try:
                project_id = self._identity(project)
                inventory = vba_component_inventory(project, self._identity)
                for name, kind, identifier in inventory:
                    check_cancel()
                    if kind not in COMPONENT_LABELS:
                        component_metadata.append((name, kind, None))
                        continue
                    component = project.VBComponents.Item(name)
                    if self._identity(component) != identifier:
                        raise ValueError("扫描期间VBA组件对象变化")
                    line_count = int(component.CodeModule.CountOfLines)
                    if line_count < 0:
                        raise ValueError(f"扫描代码行数非法：{name}")
                    component_metadata.append((name, kind, line_count))

                workbook_code_name = str(workbook.CodeName)
                if vba_component_inventory(project, self._identity) != inventory:
                    raise ValueError("扫描期间VBA组件清单变化")
                if self._identity(workbook.VBProject) != project_id:
                    raise ValueError("扫描期间VBA工程身份变化")
            except self.com_error as error:
                unavailable = f"VBA组件清单不可访问：{error}"
                inventory = ()
                component_metadata = []
                project_id = None
                workbook_code_name = None

        if unavailable:
            project = None
        check_cancel()
        # 工作簿对象、身份和归属仍由共同工作表绑定拥有。
        # 元信息供本次目录构建复用，不成为正文或未来执行资格。
        self._code_bindings.append({
            "project": project,
            "project_id": project_id,
            "inventory": inventory,
            "component_metadata": tuple(component_metadata),
            "workbook_code_name": workbook_code_name,
            "unavailable": unavailable,
        })

    def _check_capture_objects(self, workbook_indices, code_workbooks):
        """采集期间比较采集开始基线，不重新获取正文。"""
        for index in workbook_indices:
            workbook = self.check_workbook(index)
            if index not in code_workbooks:
                continue
            binding = self._code_bindings[index]
            project = binding["project"]
            if project is None:
                raise ValueError("所选代码没有可访问的固定VBA工程")
            if self._identity(workbook.VBProject) != binding["project_id"]:
                raise ValueError("所选VBA工程身份变化")
            require_vba_design_state(project)
            if vba_component_inventory(project, self._identity) != binding["inventory"]:
                raise ValueError("采集期间VBA组件清单或身份变化")

    def _check_scan_applications(self, check_cancel):
        """比较原实例及普通交互、就绪和计算状态，不取得独占写入权。"""
        for application, identifier, pid in self._applications:
            check_cancel()
            if self._identity(application) != identifier:
                raise ValueError(f"Excel PID {pid}：原实例身份变化")
            if application.Interactive is not False:
                raise ValueError(f"Excel PID {pid}：普通交互限制未保持")
            ready = application.Ready
            if type(ready) is not bool or not ready:
                raise ValueError(
                    f"Excel PID {pid}：应用未就绪或返回状态非法；"
                    "请先完成输入或现有对话框，不自动代替操作"
                )
            state = application.CalculationState
            if type(state) is not int or state != 0:
                raise ValueError(
                    f"Excel PID {pid}：计算未完成或状态非法；"
                    "不等待、重算或改变计算模式"
                )

    @contextmanager
    def scan_protection(self, check_cancel):
        """最小发现后先限制全部实例，覆盖目录扫描、选择及正文采集。

        不提供跨对象原子快照，不阻止全部外部自动化或后台写入。
        先登记setter恢复责任；异常、取消及部分建立失败均恢复原值。
        """
        if getattr(self, "_scan_protected", False):
            raise ValueError("扫描至采集保护窗口不能重入")
        if self._read_catalog is not None:
            raise ValueError("统一阅读任务不能重新建立扫描窗口")
        self._discover_applications(check_cancel)
        restore = []
        report = getattr(self, "report", None)
        lifecycle_report = getattr(self, "lifecycle_report", None)
        recovery = getattr(self, "interactive_recovery", None)
        try:
            # 全部旧锁决定先于任何本任务新锁，等待用户处理时
            # 不先锁住其他实例。主动解锁是明确用户操作，
            # 不登记为稍后必须恢复False的临时设置。
            for application, identifier, pid in self._applications:
                check_cancel()
                if self._identity(application) != identifier:
                    raise ValueError(f"Excel PID {pid}：原实例身份变化")
                interactive = application.Interactive
                if type(interactive) is not bool:
                    raise ValueError("Excel交互状态不是明确布尔值")
                if interactive:
                    continue
                description = (
                    f"Excel PID {pid}：当前Interactive=False，"
                    "普通键盘和鼠标交互被限制。\n"
                    "本任务尚未建立新的交互锁，也没有开始目录或正文扫描。\n\n"
                    "无法仅凭此状态判断锁来自历史遗留还是其他自动化。"
                    "请确认其他Zipatch任务、宏及外部自动化已经停止。\n"
                    "点击“主动解锁并继续”将明确设置这个Excel实例"
                    "的Interactive=True，影响该实例全部工作簿；"
                    "不停止宏、不修改单元格、不保存或关闭工作簿。\n"
                    "随后重新核验就绪状态并进入正常扫描保护；"
                    "本任务完成、失败或终止时恢复True。\n"
                    "若有其他任务仍在运行，请取消，不要解除它的限制。"
                )
                if lifecycle_report is not None:
                    lifecycle_report(description)
                if recovery is None:
                    raise ValueError(
                        description + "\n当前调用未提供主动解锁决定入口。"
                    )
                decision = recovery(description)
                check_cancel()
                if decision == "cancel":
                    from services.excel_read_diagnostics import ExcelReadCancelled

                    raise ExcelReadCancelled(
                        f"Excel PID {pid}：用户取消原有交互锁处理；"
                        "本任务未解锁该实例，未开始采集。"
                    )
                if decision != "unlock":
                    raise TypeError("交互锁决定必须为unlock或cancel")
                if self._identity(application) != identifier:
                    raise ValueError("用户决定后Excel原实例身份变化")
                # 即使setter或核验失败，也不自动重新设为False；
                # 这里执行的是用户明确要求的解锁，不是临时借锁。
                try:
                    application.Interactive = True
                    if application.Interactive is not True:
                        raise ValueError("主动解锁后的Interactive不是True")
                except (self.com_error, OSError, ValueError) as error:
                    raise OSError(
                        f"Excel PID {pid}：用户主动解锁未完整确认；"
                        "设置调用可能已有作用，但本次不继续扫描。"
                        "未重新设为False，也未保存或关闭工作簿。\n"
                        + str(error)
                    ) from error
                if lifecycle_report is not None:
                    lifecycle_report(
                        f"Excel PID {pid}：用户主动解锁已确认，"
                        "Interactive=True；这不证明其他写入者已经停止。"
                    )
                check_cancel()

            for application, identifier, pid in self._applications:
                check_cancel()
                if self._identity(application) != identifier:
                    raise ValueError(f"Excel PID {pid}：原实例身份变化")
                ready = application.Ready
                if type(ready) is not bool or not ready:
                    raise ValueError(
                        f"Excel PID {pid}：扫描前应用未就绪；"
                        "请先完成输入或现有对话框"
                    )
                state = application.CalculationState
                if type(state) is not int or state != 0:
                    raise ValueError(
                        f"Excel PID {pid}：扫描前计算未完成或状态非法"
                    )
                original = application.Interactive
                if type(original) is not bool:
                    raise ValueError("Excel交互状态不是明确布尔值")
                if not original:
                    raise ValueError(
                        f"Excel PID {pid}：旧锁处理完成后、"
                        "本任务取得保护之前，Interactive再次变为False。"
                        "可能有其他控制者正在改变设置；"
                        "停止本任务，不循环解锁或覆盖新的限制。"
                    )
                # 改变调用之前登记责任；setter失败也必须尝试归还。
                restore.append((application, original, pid))
                application.Interactive = False
                if application.Interactive is not False:
                    raise ValueError("Excel普通交互限制未成立")
                lifecycle_report = getattr(self, "lifecycle_report", None)
                if lifecycle_report is not None:
                    lifecycle_report(
                        f"Excel PID {pid}：本任务已限制普通交互；"
                        "原Interactive=True，退出时必须恢复并核验。"
                    )
                if report is not None:
                    report(
                        f"扫描保护：Excel PID {pid}；普通交互已限制，"
                        "保持至选择及采集结束；不是全部写入者事务锁"
                    )

            self._scan_protected = True
            self._check_scan_applications(check_cancel)
            yield
            self._check_scan_applications(check_cancel)
        finally:
            primary_error = sys.exception()
            self._scan_protected = False
            failures = []
            for application, original, pid in reversed(restore):
                try:
                    application.Interactive = original
                    if application.Interactive is not original:
                        raise ValueError("恢复后的交互状态不符")
                except (self.com_error, OSError, ValueError) as error:
                    failures.append(f"Excel PID {pid}：{error}")
            lifecycle_report = getattr(self, "lifecycle_report", None)
            restoration_message = (
                "Excel交互恢复未完整确认：\n" + "\n".join(failures)
                if failures else
                "Excel交互恢复已确认：本任务改变的全部Interactive已归还原值。"
                if restore else
                "本任务未改变Interactive，没有自有交互锁需要解除。"
            )
            # 必要恢复事实独立于可关闭的高频进度通道。
            # 报告只安排普通文字入队，不取得原生对象或改变恢复资格。
            if lifecycle_report is not None:
                lifecycle_report(restoration_message)
            elif report is not None:
                report(restoration_message)
            if failures:
                failure = ExcelSettingsRestoreError(
                    "扫描至采集退出时普通交互恢复失败；本次不发布成果。"
                    "请核对以下Excel实例的Interactive状态。",
                    failures, primary_error,
                )
                if primary_error is not None and not isinstance(
                    primary_error, (self.com_error, OSError, ValueError),
                ):
                    primary_error.add_note(str(failure))
                else:
                    raise failure from primary_error
            elif report is not None and restore:
                report("扫描至采集保护已解除，Excel普通交互已恢复")

    @contextmanager
    def capture(self, decision, check_cancel):
        """按已展示的固定目录读取；不更新名称、路径或组件基线。"""
        if not getattr(self, "_scan_protected", False):
            raise ValueError("正文采集必须处于扫描至采集保护窗口")
        if self._capture_workbooks is not None:
            raise ValueError("Excel采集不能重入")
        catalog = self._read_catalog
        code_workbooks = {
            catalog.vba.choices[number].workbook_index
            for number in decision.components
        }
        sheet_by_index = {
            choice.index: choice for choice in catalog.sheets.choices
        }
        workbook_indices = tuple(sorted({
            *code_workbooks,
            *(sheet_by_index[number].workbook_index
              for number, _ in decision.sheets),
        }))

        def check_selected():
            self._check_scan_applications(check_cancel)
            self._check_capture_objects(workbook_indices, code_workbooks)
            for number, _ in decision.sheets:
                check_cancel()
                self.check_sheet(sheet_by_index[number])

        try:
            self._capture_workbooks = frozenset(workbook_indices)
            check_selected()
            yield
            check_selected()
        finally:
            self._capture_workbooks = None

    def _resolve_read_component(self, binding, choice, identity):
        """原组件身份核查失败停止，不归入可继续发布的正文缺项。"""
        try:
            return resolve_vba_component(binding, choice, identity)
        except self.com_error as error:
            raise OSError(
                "无法核实所选原VBA组件身份或类型，停止本次导出："
                + choice.name
            ) from error

    def read_code(self, choice, check_cancel):
        """所选窗体先取得设计，再一次读取源码；不作前后全文比较。"""
        if (
            self._capture_workbooks is None
            or choice.workbook_index not in self._capture_workbooks
        ):
            raise ValueError("代码读取必须处于本次正式采集窗口")
        check_cancel()
        component = self._resolve_read_component(
            self._code_bindings[choice.workbook_index],
            choice, self._identity,
        )
        design = None
        if choice.kind == 3:
            from services.excel_userform_reader import read_userform_design

            design = read_userform_design(
                self, component, choice,
                self.check_workbook(choice.workbook_index), check_cancel,
            )
            # Designer访问后只复核原组件身份，不接受同名替代。
            component = self._resolve_read_component(
                self._code_bindings[choice.workbook_index],
                choice, self._identity,
            )
        check_cancel()
        module = component.CodeModule
        count = int(module.CountOfLines)
        if count < 0:
            raise ValueError(f"当前代码行数非法：{choice.name}")
        code = module.Lines(1, count) if count else ""
        if type(code) is not str:
            raise ValueError(f"原生代码没有返回完整字符串：{choice.name}")
        check_cancel()
        return VbaComponentText(choice, code, design)

    def close(self):
        self._code_bindings.clear()
        self._read_catalog = None
        super().close()
