# -*- coding: utf-8 -*-

"""Excel固定检查和结果数据；纯报告不访问COM或Tk。"""

from dataclasses import dataclass

from core.excel_patch import ExcelPatch, build_excel_plan, code_lines
from core.result_text import render_result_lines
from services.patch_models import PatchOpCheckResult


OP_LABELS = (
    ("add_component", "新增组件"),
    ("replace_code", "完整代码替换／清空"),
    ("replace_exact", "精确替换"),
    ("replace_between", "锚点区间替换"),
    ("rename_component", "组件代码名改名"),
    ("delete_component", "删除组件"),
    ("rename_sheet", "工作表标签改名"),
    ("set_form_properties", "窗体常用属性"),
)
KIND_LABELS = {
    1: "标准模块", 2: "类模块", 3: "用户窗体",
    100: "工作簿／工作表代码",
}


@dataclass(frozen=True)
class ExcelPatchPreview:
    patch: ExcelPatch
    plans: tuple
    check_results: tuple
    global_checks: tuple
    process_id: int

    @property
    def failed_count(self):
        return sum(not check.ok for check in (
            *self.check_results, *self.global_checks,
        ))

    @property
    def preview_text(self):
        return format_excel_preview(self)

    @property
    def summary(self):
        return operation_summary(self)


def prepare_excel_preview(patch, inventory, codes, sheets, pid):
    """单项定位只执行一次，整包组合消费同一快照和定位结果。"""
    checks = []
    locations = {}
    for op in patch.operations:
        try:
            build_excel_plan(
                ExcelPatch(patch.workbook, patch.boundary, (op,)),
                inventory, codes, sheets, locations=locations,
            )
        except ValueError as error:
            checks.append(PatchOpCheckResult(
                op["id"], op["op"], op["component"], False,
                str(error), 'id="' + op["id"] + '"',
            ))
        else:
            checks.append(PatchOpCheckResult(
                op["id"], op["op"], op["component"], True,
                "单项参数及定位通过", 'id="' + op["id"] + '"',
            ))
    plans = ()
    global_checks = []
    if all(check.ok for check in checks):
        try:
            plans = build_excel_plan(
                patch, inventory, codes, sheets, locations=locations,
            )
        except ValueError as error:
            global_checks.append(PatchOpCheckResult(
                "；".join(op["id"] for op in patch.operations),
                "global_contract", patch.workbook, False, str(error), "",
            ))

    return ExcelPatchPreview(
        patch, plans, tuple(checks), tuple(global_checks), pid,
    )


def operation_summary(preview):
    patch = preview.patch
    paths = {key: [] for key, _ in OP_LABELS}
    counts = {key: 0 for key, _ in OP_LABELS}
    for op in patch.operations:
        key = op["op"]
        counts[key] += 1
        record = patch.workbook + " :: " + op["component"]
        if "new_name" in op:
            record += " -> " + op["new_name"]
        if record not in paths[key]:
            paths[key].append(record)
    components = {op["component"].casefold() for op in patch.operations}
    additions = {
        op["component"].casefold()
        for op in patch.operations if op["op"] == "add_component"
    }
    return {
        "groups": OP_LABELS, "paths": paths, "counts": counts,
        "record_label": "组件",
        "replacements": sum(
            op["count"] for op in patch.operations if op["op"] == "replace_exact"
        ),
        "existing": {key for key, _ in OP_LABELS if key != "add_component"},
        "headings": (
            f"总 OP：{len(patch.operations)} 个。",
            f"涉及工作簿：1 个；组件：{len(components)} 个。",
            f"其中尚不存在的新增组件目标：{len(additions)} 个。",
            "组件按本包原名称归组；改名前后不重复计数。",
            "新增目标不表示对应组件已经创建。",
        ),
    }


def format_excel_preview(preview):
    patch = preview.patch
    failed = preview.failed_count
    lines = [
        "【Dry Run 预演结果】",
        "协议版本：ZIPATCH_EXCEL_V1 动态 boundary 原文块协议",
        "工作簿：" + patch.workbook,
        f"Excel PID：{preview.process_id}",
        "boundary：" + patch.boundary,
        f"操作总数：{len(patch.operations)}",
        f"单项校验通过：{sum(check.ok for check in preview.check_results)}",
        f"单项校验失败：{sum(not check.ok for check in preview.check_results)}",
        "全局校验：" + ("不通过" if preview.global_checks else "通过"),
        "全局校验范围：组件组合、名称冲突及当前执行能力。",
        f"最终可执行 OP：{0 if failed else len(patch.operations)}",
        "备份状态：尚未启动；执行确认后保存当前内存整本副本。",
        "备份位置：原工作簿同一文件夹；原名_14位本地时间戳，保留扩展名。",
        "",
    ]
    for title, ok in (("单项校验通过", True), ("单项校验失败", False)):
        lines.extend(("=" * 60, "【" + title + "】", "=" * 60))
        selected = tuple(check for check in preview.check_results if check.ok == ok)
        if not selected:
            lines.append("无")
        for check in selected:
            lines.append(
                f'[{"通过" if ok else "失败"}] id="{check.op_id}" '
                f'{check.op_type} workbook="{patch.workbook}" '
                f'component="{check.path}"'
            )
            if not ok:
                lines.extend((
                    "", "失败原因：", check.message, "",
                    "修改包定位：", "请在修改包中搜索：", check.locator,
                ))
        lines.append("")
    lines.extend(("=" * 60, "【整包检查与准备】", "=" * 60))
    if preview.global_checks:
        for check in preview.global_checks:
            lines.extend((
                "不通过；相关 OP：" + check.op_id,
                "对象：" + check.path, "原因：" + check.message,
            ))
            if check.locator:
                lines.extend(("请在修改包中搜索：", check.locator))
    elif failed:
        lines.append("单项失败，未取得整包执行资格。")
    else:
        lines.append("通过：全部共同组件成果已组合，当前执行能力检查通过。")
    lines.extend(("", "【组件级共同成员】"))
    for plan in preview.plans:
        lines.append(
            "- " + patch.workbook + " :: " + plan.component + "；"
            + KIND_LABELS[plan.kind] + "："
            + "；".join(
                f'id="{op["id"]}" {op["op"]}' for op in plan.operations
            )
        )
        if plan.final_code is not None:
            lines.append(f"  最终代码物理行：{len(code_lines(plan.final_code))}")
        if plan.new_name:
            lines.append("  新组件代码名：" + plan.new_name)
        if plan.sheet_name:
            lines.append("  新工作表标签：" + plan.sheet_name)
        if plan.properties:
            import json
            lines.append(
                "  窗体属性：" + json.dumps(
                    dict(plan.properties), ensure_ascii=False, allow_nan=False,
                )
            )
        if plan.delete:
            lines.append(
                "  删除整个组件及窗体设计／控件。"
                if plan.kind == 3 else "  删除整个独立代码组件。"
            )
    lines.extend(("", "【本次结论】"))
    if failed:
        lines.extend((
            "预演未通过，整包禁止执行；单项通过不表示可执行子集。",
            "未启动备份或组件修改；请修正后建立新任务。",
        ))
    else:
        lines.extend((
            "预演通过，可以核对工作簿、组件及分类清单并确认执行。",
            "同组件局部修改共用固定原代码和首次定位，一次组合、一次全文写入。",
            "执行前仍复核原对象和代码，不接受同名替代对象。",
            "代码原文按CRLF写入；回读接受ASCII标识符大小写、token间水平空白及安全首尾空白行差异。",
            "内部物理行、续行结构、字符串、注释、字面量和符号保持严格比较；表示差异不等于编译通过。",
            "不自动保存、关闭、重开，不运行宏或主动编译。",
            "失败停止，可能保留部分修改；没有自动回滚或续执行。",
            "普通交互限制不是事务锁；请停止其他自动化、刷新及共同编辑。",
            "改名不自动重构引用；清空文档模块代码不删除宿主。",
            "独立预演结束后不保留执行资格；执行入口重新准备并确认。",
        ))
    return render_result_lines(lines)


def format_excel_execution(preview, completed, backup):
    completed_ids = {
        identifier for group in completed for identifier in group.split("；")
    }
    lines = [
        "【开始执行修改包】",
        "协议版本：ZIPATCH_EXCEL_V1",
        "工作簿：" + preview.patch.workbook,
        "本次备份路径：" + backup,
    ]
    for plan in preview.plans:
        if all(op["id"] in completed_ids for op in plan.operations):
            lines.append(
                "[完成] " + "；".join(
                    f'id="{op["id"]}" {op["op"]}' for op in plan.operations
                ) + " workbook=" + preview.patch.workbook
                + " component=" + plan.component
                + (" -> " + plan.new_name if plan.new_name else "")
            )
    lines.extend((
        "",
        "全部共同组件单元及任务结束检查完成。",
        "修改已在当前工作簿内存中完成，尚未由程序保存。",
        "请在Excel中检查后自行决定是否保存。",
        "副本未独立重开验证；未运行宏或主动编译。",
    ))
    return render_result_lines(lines)

def format_excel_preparation_failure(patch, error, stage):
    """准备失败不伪造单项校验；明确目标、相关OP和未开始的步骤。"""
    lines = [
        "【Dry Run 预演未完整结束】",
        "协议版本：ZIPATCH_EXCEL_V1 动态 boundary 原文块协议",
        "失败阶段：" + stage,
    ]
    if patch is not None:
        lines.extend((
            "工作簿：" + patch.workbook,
            "boundary：" + patch.boundary,
            f"操作总数：{len(patch.operations)}",
        ))
    else:
        lines.append("尚未取得完整解析的修改包，不能提供已校验操作清单。")
    lines.extend((
        "单项校验：未完整完成，不登记通过或失败数量。",
        "全局校验：未取得执行资格。",
        "最终可执行 OP：0",
        "备份状态：尚未启动。",
        "",
        "=" * 60,
        "【失败原因与排错信息】",
        "=" * 60,
        "错误类型：" + type(error).__name__,
        str(error),
    ))
    if patch is not None:
        lines.extend((
            "",
            "=" * 60,
            "【相关修改包操作：尚未执行】",
            "=" * 60,
        ))
        for op in patch.operations:
            lines.extend((
                f'[未执行] id="{op["id"]}" {op["op"]} '
                f'component="{op["component"]}" kind="{op["kind"]}"',
                '修改包定位：搜索 id="' + op["id"] + '"',
            ))
    lines.extend((
        "",
        "【本次结论】",
        "准备未完成，整包禁止执行，不执行通过子集。",
        "本次没有启动SaveCopyAs、组件修改、工作簿关闭或文件替换。",
        "请先处理上述目标定位或包内参数问题，再重新预演。",
        "程序调用堆栈属于开发诊断，另存运行日志，不作为主要修改包排错说明。",
    ))
    return render_result_lines(lines)