# -*- coding: utf-8 -*-

"""Excel完整预演、整本副本及一次内存修改；不保存原工作簿。"""

import sys
from dataclasses import dataclass
from pathlib import Path
from services.excel_failure import clear_excel_exception_frames

from core.excel_patch import CODE_OPS, compare_vba_code, parse_excel_patch
from services.excel_native_session import ExcelNativeSession
from services.excel_patch_reporter import (
    ExcelPatchPreview, format_excel_execution, prepare_excel_preview,
    format_excel_preparation_failure,
)
from services.excel_vba_reader import require_vba_design_state, vba_component_inventory
from services.excel_workbook_actions import (
    locate_open_workbook, path_key, require_ready, save_workbook_copy,
    temporary_application_settings, workbook_is_open,
)


@dataclass(frozen=True)
class ExcelPatchResult:
    report: str
    backup_path: str = ""
    executed: bool = False
    preview: ExcelPatchPreview | None = None
    execution_text: str = ""
    outcome: str = "preview"


class ExcelPatchExecutionError(OSError):
    def __init__(self, report, *, preview=None, backup_path="", stage=""):
        self.report = report
        self.preview = preview
        self.backup_path = backup_path
        self.stage = stage
        super().__init__(report)


def _read_code(component):
    module = component.CodeModule
    count = module.CountOfLines
    if type(count) is not int or count < 0:
        raise ValueError("CodeModule.CountOfLines不是非负整数")
    code = module.Lines(1, count) if count else ""
    if type(code) is not str:
        raise ValueError("CodeModule.Lines未返回完整字符串")
    return code


def _property_matches(field, actual, expected):
    if field in ("Left", "Top", "Width", "Height"):
        # MSForms尺寸会按原生点单位整理；只允许小于半点的舍入差异。
        return type(actual) in (int, float) and abs(actual - expected) <= 0.5
    return type(actual) is type(expected) and actual == expected


def _run(session, patch, execute, confirm, check_cancel, report):
    target = Path(patch.workbook)
    try:
        application, workbook, pid = locate_open_workbook(session, target, check_cancel)
        require_ready(application)
        if workbook.ReadOnly is not False or workbook.VBASigned is not False:
            raise ValueError("工作簿须可写且无VBA签名；不解除限制")
        if workbook.HasVBProject is not True:
            raise ValueError("工作簿须具有现成VBA工程")
    except (session.com_error, OSError, ValueError) as error:
        raise ExcelPatchExecutionError(
            format_excel_preparation_failure(
                patch, error, "工作簿定位与修改入场检查",
            ),
            stage="工作簿定位与修改入场检查",
        ) from error
    try:
        book_id = session._identity(workbook)
        app_id = session._identity(application)
        project = workbook.VBProject
        project_id = session._identity(project)
        file_format = workbook.FileFormat
    except (session.com_error, OSError, ValueError) as error:
        raise ExcelPatchExecutionError(
            format_excel_preparation_failure(
                patch, error, "固定工作簿、应用及工程身份",
            ),
            stage="固定工作簿、应用及工程身份",
        ) from error
    preview = None
    backup = ""
    stage = "预演准备"
    current = ""
    completed = []
    events = []
    code_verifications = []

    def verify_code(expected, actual, *, final=False):
        """同次回读交付纯比较；进度关闭也保留正式差异报告。"""
        comparison = compare_vba_code(expected, actual)
        code_verifications.append(
            current + " / " + stage + "：" + comparison.description
        )
        if not comparison.matches:
            message = (
                "最终代码内容或内部行结构与预期不符；保留现场及副本。"
                if final else
                "本组件原代码存在非容错差异；停止，不覆盖后来正文。"
            )
            if final:
                raise OSError(message + "\n" + comparison.description)
            raise ValueError(message + "\n" + comparison.description)
        return comparison

    def failure_text(error):
        completed_ids = {
            identifier for group in completed for identifier in group.split("；")
        }
        lines = [
            "【Excel修改流程未完整结束】",
            "工作簿：" + str(target),
            f"当前组件：{current or '尚未开始'}；阶段：{stage}",
            "已确认副本：" + (backup or "未取得；失败可能仍留下副本文件"),
            "",
        ]
        for op in patch.operations:
            state = (
                "完成" if op["id"] in completed_ids else
                "当前未完成" if op["component"].casefold() == current.casefold()
                else "未执行"
            )
            lines.append(f'[{state}] id="{op["id"]}" {op["op"]} {op["component"]}')
        lines.extend(("", "【实际改变调用】"))
        lines.extend(
            f"- {entry['component']} / {entry['step']}；正常返回={entry['returned']}"
            for entry in events
        )
        lines.extend(("", "【代码比较结果】"))
        lines.extend(code_verifications or ("尚未进行代码比较。",))
        lines.extend((
            "", "失败原因：" + str(error),
            "停止后续；前序及当前部分修改可能保留，不自动回滚或重试。",
            "没有保存原工作簿；其他保存机制是否写盘不由本程序保证。",
        ))
        return "\n".join(lines)

    try:
        with temporary_application_settings(
            session, application, (("Interactive", False), ("EnableEvents", False)),
        ):
            require_vba_design_state(project)
            inventory = vba_component_inventory(project, session._identity)
            expected_inventory = inventory
            components = {name: project.VBComponents.Item(name) for name, _, _ in inventory}
            expected_sheets = tuple(
                (session._identity(sheet), sheet.Name, sheet.CodeName)
                for sheet in workbook.Worksheets
            )
            sheet_bindings = {sheet.CodeName: sheet for sheet in workbook.Worksheets}

            def guard():
                check_cancel()
                require_ready(application)
                if (
                    session._identity(workbook) != book_id
                    or session._identity(workbook.Application) != app_id
                    or not workbook_is_open(session, application, book_id)
                    or path_key(workbook.FullName) != path_key(target)
                    or workbook.FileFormat != file_format
                    or session._identity(workbook.VBProject) != project_id
                    or workbook.ReadOnly is not False
                    or workbook.VBASigned is not False
                    or application.Interactive is not False
                    or application.EnableEvents is not False
                ):
                    raise ValueError("原工作簿、工程或应用前提变化")
                require_vba_design_state(project)
                if vba_component_inventory(project, session._identity) != expected_inventory:
                    raise ValueError("组件清单、名称、类型或身份变化")
                actual_sheets = tuple(
                    (session._identity(sheet), sheet.Name, sheet.CodeName)
                    for sheet in workbook.Worksheets
                )
                if actual_sheets != expected_sheets:
                    raise ValueError("工作表清单、标签或CodeName变化")

            def mutation(label, action):
                nonlocal stage
                guard()
                stage = label
                event = {"component": current, "step": label, "returned": False}
                events.append(event)
                if report is not None:
                    report("执行：" + current + " / " + label)
                returned = action()
                event["returned"] = True
                return returned

            guard()
            needed = {
                op["component"].casefold()
                for op in patch.operations if op["op"] in CODE_OPS
            }
            codes = {}
            for name, _, identifier in inventory:
                check_cancel()
                if session._identity(components[name]) != identifier:
                    raise ValueError("组件定位期间身份变化")
                if name.casefold() in needed:
                    codes[name] = _read_code(components[name])
            preview = prepare_excel_preview(
                patch, {name: kind for name, kind, _ in inventory},
                codes, {name: sheet.Name for name, sheet in sheet_bindings.items()}, pid,
            )
            if preview.failed_count:
                return ExcelPatchResult(
                    preview.preview_text, preview=preview, outcome="rejected",
                )

            # 固定本次实际涉及的窗体属性；不枚举任意属性或控件。
            form_properties = {}
            for plan in preview.plans:
                if not plan.properties or plan.add:
                    continue
                properties = components[plan.component].Properties
                originals = []
                for field, _ in plan.properties:
                    prop = properties.Item(field)
                    originals.append((field, prop, prop.Value))
                form_properties[plan.component] = tuple(originals)
            guard()
            if not execute:
                return ExcelPatchResult(preview.preview_text, preview=preview)
            stage = "执行确认"
            if confirm(preview) is not True:
                return ExcelPatchResult(
                    preview.preview_text, preview=preview, outcome="cancelled",
                )
            guard()
            stage = "修改前SaveCopyAs"
            if report is not None:
                report("保存修改前整本副本")
            backup = save_workbook_copy(workbook, target)
            guard()

            for number, plan in enumerate(preview.plans, 1):
                check_cancel()
                current = plan.component
                if report is not None:
                    report(
                        f"组件单元 {number}/{len(preview.plans)}：{current}；"
                        + "；".join(op["id"] for op in plan.operations)
                    )
                component = None if plan.add else components[plan.component]
                if plan.original_code is not None:
                    stage = "本组件原代码复核"
                    guard()
                    verify_code(plan.original_code, _read_code(component))
                if plan.properties and not plan.add:
                    stage = "本窗体原属性复核"
                    for field, prop, original in form_properties[plan.component]:
                        if prop.Value != original:
                            raise ValueError("窗体属性偏离预演：" + field)

                if plan.add:
                    component = mutation("新增组件", lambda: project.VBComponents.Add(plan.kind))
                    identifier = session._identity(component)
                    actual = vba_component_inventory(project, session._identity)
                    created = tuple(member for member in actual if member[2] == identifier)
                    if (
                        len(created) != 1 or created[0][1] != plan.kind
                        or tuple(member for member in actual if member[2] != identifier)
                        != expected_inventory
                    ):
                        raise OSError("新增结果未保持此前组件；保留现场")
                    expected_inventory = actual
                    mutation("设置新组件名称", lambda: setattr(component, "Name", plan.component))
                    expected_inventory = tuple(
                        (plan.component if member_id == identifier else name, kind, member_id)
                        for name, kind, member_id in expected_inventory
                    )
                    guard()

                # 名称、设计属性先完成；若它们联动原代码，不用旧成果覆盖。
                if plan.new_name is not None:
                    identifier = session._identity(component)
                    mutation("组件代码名修改", lambda: setattr(component, "Name", plan.new_name))
                    expected_inventory = tuple(
                        (plan.new_name if member_id == identifier else name, kind, member_id)
                        for name, kind, member_id in expected_inventory
                    )
                    if plan.component in sheet_bindings:
                        sheet_id = session._identity(sheet_bindings[plan.component])
                        expected_sheets = tuple(
                            (member_id, name, plan.new_name if member_id == sheet_id else code_name)
                            for member_id, name, code_name in expected_sheets
                        )
                    guard()
                if plan.sheet_name is not None:
                    sheet = sheet_bindings[plan.component]
                    sheet_id = session._identity(sheet)
                    mutation("工作表标签修改", lambda: setattr(sheet, "Name", plan.sheet_name))
                    expected_sheets = tuple(
                        (member_id, plan.sheet_name if member_id == sheet_id else name, code_name)
                        for member_id, name, code_name in expected_sheets
                    )
                    guard()

                if plan.properties:
                    properties = component.Properties
                    for field, desired in plan.properties:
                        prop = properties.Item(field)
                        mutation(
                            "窗体属性：" + field,
                            lambda prop=prop, desired=desired: setattr(prop, "Value", desired),
                        )
                        stage = "窗体属性回读：" + field
                        if not _property_matches(field, prop.Value, desired):
                            raise OSError("窗体属性回读不符：" + field)

                if plan.final_code is not None:
                    stage = "正文改变前复核"
                    guard()
                    if plan.original_code is not None and (
                        plan.new_name is not None or plan.properties
                    ):
                        verify_code(plan.original_code, _read_code(component))
                    module = component.CodeModule
                    count = module.CountOfLines
                    if type(count) is not int or count < 0:
                        raise ValueError("写入前代码行数非法")
                    if count:
                        mutation("删除原可见代码", lambda: module.DeleteLines(1, count))
                    if plan.final_code:
                        mutation("插入完整代码", lambda: module.InsertLines(1, plan.final_code))
                    stage = "最终代码完整回读"
                    actual_code = _read_code(component)
                    verify_code(plan.final_code, actual_code, final=True)
                    # 回读是本组件成果核验，不在后续每个OP中重复全文读取。
                    if report is not None:
                        report("完整代码核验完成：" + current)

                if plan.delete:
                    identifier = session._identity(component)
                    mutation("删除独立组件", lambda: project.VBComponents.Remove(component))
                    expected_inventory = tuple(
                        member for member in expected_inventory if member[2] != identifier
                    )
                    components.pop(plan.component, None)
                    component = None
                    guard()
                completed.append("；".join(op["id"] for op in plan.operations))
                stage = "共同组件单元结束"
                guard()
            stage = "整任务结束检查"
            guard()
            execution_text = format_excel_execution(preview, tuple(completed), backup)
            execution_text += (
                "\n【代码比较结果】\n"
                + "\n".join(
                    code_verifications or ("本包没有代码正文比较。",)
                )
                + "\n"
            )
        return ExcelPatchResult(
            preview.preview_text + "\n" + execution_text,
            backup, True, preview, execution_text, "completed",
        )
    except (session.com_error, OSError, ValueError) as error:
        raise ExcelPatchExecutionError(
            failure_text(error), preview=preview, backup_path=backup, stage=stage,
        ) from error
    finally:
        primary_error = sys.exception()
        if primary_error is not None:
            primary_error.add_note(
                "Excel修改实际现场：工作簿=" + str(target)
                + "；组件=" + (current or "尚未开始")
                + "；阶段=" + stage
                + "；已确认副本=" + (backup or "未取得")
                + "。\n相关OP："
                + "；".join(op["id"] for op in patch.operations)
                + "。\n此附注只记录现有现场，不新增完成或重试资格。"
            )


def run_excel_patch(text, *, execute, confirm, check_cancel, report):
    if type(execute) is not bool:
        raise TypeError("execute必须是布尔值")
    for callback in (confirm, check_cancel):
        if not callable(callback):
            raise TypeError("Excel修改缺少明确协调能力")
    if report is not None and not callable(report):
        raise TypeError("Excel修改进度回调必须可调用或为None")
    try:
        patch = parse_excel_patch(text)
    except ValueError as error:
        raise ExcelPatchExecutionError(
            format_excel_preparation_failure(None, error, "修改包解析"),
            stage="修改包解析",
        ) from error
    check_cancel()
    session = ExcelNativeSession()
    try:
        return _run(session, patch, execute, confirm, check_cancel, report)
    finally:
        clear_excel_exception_frames(sys.exception())
        session.close()
