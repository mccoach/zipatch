# -*- coding: utf-8 -*-

"""VBA普通阅读模型及完整源码文本表达；不读取Excel或发布文件。"""

import secrets
from dataclasses import dataclass


EXCEL_EXTENSIONS = frozenset((".xlsx", ".xlsm", ".xls", ".xlsb"))
COMPONENT_LABELS = {
    1: "标准模块",
    2: "类模块",
    3: "用户窗体",
    100: "工作簿 / 工作表代码",
}


@dataclass(frozen=True)
class VbaComponentChoice:
    workbook_index: int
    name: str
    kind: int
    line_count: int
    sheet_name: str | None = None


def component_label(choice):
    if not isinstance(choice, VbaComponentChoice):
        raise TypeError("代码类别必须消费VbaComponentChoice")
    if choice.kind == 100:
        return (
            "工作簿代码" if choice.sheet_name is None else
            "工作表代码（" + choice.sheet_name + "）"
        )
    return COMPONENT_LABELS[choice.kind]


@dataclass(frozen=True)
class VbaWorkbookScan:
    index: int
    instance_index: int
    path: str
    name: str
    components: tuple
    unsupported_components: tuple


@dataclass(frozen=True)
class VbaInstanceScan:
    index: int
    process_id: int
    workbook_indices: tuple


@dataclass(frozen=True)
class VbaScanCatalog:
    instances: tuple
    workbooks: tuple
    choices: tuple
    notices: tuple = ()


@dataclass(frozen=True)
class VbaComponentText:
    choice: VbaComponentChoice
    code: str
    # None表示没有采集设计；字典保留已取得设计及原位缺项。
    design: dict | None = None


def validate_excel_filename(path):
    from pathlib import Path

    selected = Path(path)
    if selected.name.startswith("~$"):
        raise ValueError(f"Excel 锁定文件不能作为工作簿：{path}")
    if selected.suffix.casefold() not in EXCEL_EXTENSIONS:
        raise ValueError(
            f"只支持 .xlsx、.xlsm、.xls、.xlsb 工作簿：{path}"
        )
    return selected





def build_vba_read_text(
    catalog, components, *, include_header=True, include_workbook_heads=True,
    workbook_numbers=None,
):
    """只输出所选工作簿和组件；不是工作簿备份或 VBA 修改包。"""
    if not isinstance(catalog, VbaScanCatalog):
        raise TypeError("VBA 文本必须消费本次扫描目录")
    components = tuple(components)
    if not components:
        raise ValueError("没有选择 VBA 组件，不生成空成果")
    selected = {}
    for member in components:
        if not isinstance(member, VbaComponentText):
            raise TypeError("VBA 正文必须是正式组件读取结果")
        choice = member.choice
        if choice not in catalog.choices:
            raise ValueError("组件不属于本次固定扫描")
        key = (choice.workbook_index, choice.name)
        if key in selected:
            raise ValueError("所选组件重复")
        selected[key] = member

    workbooks = {
        workbook.index: workbook for workbook in catalog.workbooks
    }
    parts = [
        "ZIPATCH_VBA_READ",
        "",
        "用途：供 AI 阅读、理解与静态分析；不是完整工作簿备份或可执行修改包。",
        "来源：本次选定的已打开 Excel 工作簿内存；没有打开磁盘副本。",
        "本次未保存工作簿、运行宏或进行编译验证。",
        "包含所选标准模块、类模块、UserForm、工作簿及工作表的完整可见代码，每个组件输出一次。",
        "工作簿及工作表代码按原生文档模块归属表达；本代码章节不重复输出单元格。",
        "UserForm设计信息随所选窗体输出，缺项原位保留；类模块隐藏属性及二进制资源未提取，不能无损重建组件。",
        "窗体设计读取允许加载Designer并记录Saved端点；不运行窗体，不将标记相同解释为内容未变。",
        "",
    ] if include_header else []
    indices = tuple(dict.fromkeys(
        member.choice.workbook_index for member in components
    ))
    numbers = (
        {index: number for number, index in enumerate(indices, 1)}
        if workbook_numbers is None else workbook_numbers
    )
    for index in indices:
        component_number = 0
        workbook = workbooks[index]
        if include_workbook_heads:
            parts.extend((
                f"【工作簿 {numbers[index]}】{workbook.path}",
                "",
            ))
        for member in components:
            choice = member.choice
            if choice.workbook_index != index:
                continue
            component_number += 1
            parts.append(
                f"【代码 {numbers[index]}.{component_number}】{workbook.path} :: "
                f"{component_label(choice)} :: {choice.name}"
            )
            if member.design is not None:
                from core.excel_sheet_export import strict_json

                parts.extend((
                    "【UserForm设计与控件】",
                    strict_json({
                        field: value for field, value in member.design.items()
                        if field not in ("Objects", "Collections")
                    }),
                ))
                for record in member.design["Objects"]:
                    parts.append(record["id"] + ": " + strict_json(record))
                for record in member.design["Collections"]:
                    parts.append("集合: " + strict_json(record))
            parts.extend((
                "【完整可见代码】",
                ("code", member.code),
                "",
            ))

    searchable = "\n".join(
        part[1] if isinstance(part, tuple) else part for part in parts
    )
    boundary = "ZIPATCH_VBA_TEXT_" + secrets.token_hex(16)
    while boundary in searchable:
        boundary = "ZIPATCH_VBA_TEXT_" + secrets.token_hex(16)
    result = []
    for part in parts:
        if isinstance(part, tuple):
            kind, body = part
            result.extend((
                f"<<{kind}:{boundary}>>\n",
                body,
                f"\n<</{kind}:{boundary}>>\n",
            ))
        else:
            result.append(part + "\n")
    return "".join(result)
