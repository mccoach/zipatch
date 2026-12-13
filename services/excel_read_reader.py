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
        sheets = super().scan_open_workbooks(output, check_cancel)
        vba_workbooks, choices, notices = [], [], []
        for workbook_scan in sheets.workbooks:
            check_cancel()
            original = self._bindings[workbook_scan.index]
            workbook = self.check_workbook(workbook_scan.index)
            project = None
            unavailable = ""
            try:
                if bool(workbook.HasVBProject):
                    project = workbook.VBProject
            except self.com_error as error:
                unavailable = f"VBA工程不可访问：{error}"
            if project is not None:
                # 可访问且未锁定的工程须处于设计状态。
                # 运行、中断不降为“代码不可选”后继续读取工作表。
                # 锁定工程仍沿用访问限制说明，不解除保护。
                if int(project.Protection) == 0:
                    mode = project.Mode
                    if type(mode) is not int or mode != 2:
                        raise ValueError(
                            f"{workbook_scan.path}：VBA工程不处于待机设计状态；"
                            f"Mode={mode!r}。本次停止，请先结束运行或中断；"
                            "不自动停止宏或重置调试。"
                        )
                try:
                    require_vba_design_state(project)
                except (ValueError, self.com_error) as error:
                    unavailable = str(error)

            inventory = ()
            components, unsupported = [], []
            project_id = None
            if project is not None and not unavailable:
                try:
                    project_id = self._identity(project)
                    inventory = vba_component_inventory(project, self._identity)
                    document_owners = {
                        choice.code_name: choice.name
                        for choice in workbook_scan.sheets
                    }
                    document_owners[str(workbook.CodeName)] = None
                    for name, kind, identifier in inventory:
                        check_cancel()
                        if kind not in COMPONENT_LABELS:
                            unsupported.append((name, kind))
                            continue
                        component = project.VBComponents.Item(name)
                        if self._identity(component) != identifier:
                            raise ValueError("扫描期间VBA组件对象变化")
                        if kind == 100 and name not in document_owners:
                            unsupported.append((name, kind))
                            continue
                        components.append(VbaComponentChoice(
                            workbook_scan.index, name, kind,
                            int(component.CodeModule.CountOfLines),
                            document_owners[name] if kind == 100 else None,
                        ))
                    if vba_component_inventory(project, self._identity) != inventory:
                        raise ValueError("扫描期间VBA组件清单变化")
                except self.com_error as error:
                    unavailable = f"VBA组件清单不可访问：{error}"
                    components, unsupported = [], []
                    inventory = ()
                    project_id = None

            if unavailable:
                project = None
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

            # 工作簿对象、身份和归属不复制到工程绑定。
            self._code_bindings.append({
                "project": project,
                "project_id": project_id,
                "inventory": inventory,
            })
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
        try:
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
                if original:
                    restore.append((application, original, pid))
                    application.Interactive = False
                if application.Interactive is not False:
                    raise ValueError("Excel普通交互限制未成立")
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
