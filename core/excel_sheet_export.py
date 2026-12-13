# -*- coding: utf-8 -*-

"""工作表阅读模型和文本构建；不持有COM对象或发布文件。"""


import json
from dataclasses import dataclass

from core.excel_sheet_text import (
    SheetScope, group_sheet_properties,
    iter_cell_sections, iter_property_section, parse_sheet_scope,
)


# 选项表按常规阅读频率及关联性排序；UI分组引用这些稳定字段。
SHEET_OPTIONS = (
    ("sheet_values", "值（非公式）"),
    ("sheet_formulas", "公式"),
    ("sheet_formula_results", "公式计算结果"),
    ("sheet_tables", "表格结构"),
    ("sheet_merges", "合并单元格"),
    ("sheet_layout", "行列布局"),
    ("sheet_interaction", "交互对象"),
    ("sheet_annotations", "备注批注"),
    ("sheet_links", "单元格超链接"),
    ("sheet_number_formats", "数字格式"),
    ("sheet_styles", "字体／对齐／保护"),
    ("sheet_fills", "基础填充"),
    ("sheet_borders", "基础边框"),
    ("sheet_conditions", "条件格式规则"),
    ("sheet_validation", "数据验证"),
    ("sheet_display_formats", "当前显示格式"),
    ("sheet_structure", "运行结构"),
    ("sheet_filters", "筛选排序"),
    ("sheet_sources", "查询输出摘要"),
)

# 工作簿字段与工作表字段共用偏好契约，不改变各自读取范围。
EXCEL_READ_OPTIONS = (
    *SHEET_OPTIONS[:3],
    ("sheet_tables", "表格结构"),
    ("workbook_names", "定义名称"),
    *SHEET_OPTIONS[4:16],
    ("workbook_environment", "工作簿环境"),
    ("sheet_structure", "运行结构"),
    ("vba_references", "VBA工程与引用"),
    *SHEET_OPTIONS[17:],
    ("workbook_dependencies", "外部依赖摘要"),
)


@dataclass(frozen=True)
class SheetChoice:
    index: int
    workbook_index: int
    name: str
    code_name: str
    visible: int
    sheet_type: int
    row_count: int
    column_count: int


@dataclass(frozen=True)
class SheetWorkbook:
    index: int
    instance_index: int
    path: str
    sheets: tuple


@dataclass(frozen=True)
class SheetCatalog:
    workbooks: tuple
    choices: tuple
    notices: tuple = ()


@dataclass(frozen=True)
class SheetRead:
    choice: SheetChoice
    scope: SheetScope
    cells: tuple
    number_formats: tuple = ()
    # 每项为({单一格式类别: 完整定义}, SheetScope)，类别分区相互独立。
    styles: tuple = ()
    conditions: tuple = ()
    merges: tuple = ()
    row_layout: tuple = ()
    column_layout: tuple = ()
    rich_text: tuple = ()
    tables: tuple = ()
    # None=未采集；()=没有已取得形状记录，是否空集合由覆盖记录确认。
    interaction: tuple | None = None
    # 溢出关联与计算结果独立；结果不冒充普通常量或公式正文。
    spills: tuple = ()
    formula_results: tuple = ()
    borders: tuple = ()
    validation: tuple = ()
    display_formats: tuple = ()
    # 独立于字体三层；每格原生采集后才允许纯内存归组。
    fills: tuple = ()
    context_sections: tuple = ()
    section_failures: tuple = ()
    interaction_coverage: tuple = ()


@dataclass(frozen=True)
class WorkbookNamesRead:
    workbook_index: int
    names: tuple
    coverage: dict


def iter_workbook_names_text(read):
    if not isinstance(read, WorkbookNamesRead):
        raise TypeError("名称输出必须消费WorkbookNamesRead")
    yield "【定义名称】\n"
    yield "集合覆盖: " + strict_json(read.coverage) + "\n"
    if not read.names:
        yield (
            "确认不存在：名称集合完整枚举为空。\n"
            if read.coverage.get("status") == "确认不存在" else
            "没有已取得成员；集合覆盖未确认，不能判断名称不存在。\n"
        )
        return
    for number, definition in enumerate(read.names, 1):
        yield f"D{number}: " + strict_json(definition) + "\n"


def strict_json(value):
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"),
        sort_keys=True, allow_nan=False,
    )


def validate_sheet_options(options, *, allow_empty=False):
    """完整偏好结构共用一个契约；仅代码选择允许全部内容开关关闭。"""
    keys = {field for field, _ in EXCEL_READ_OPTIONS}
    if (
        type(options) is not dict or set(options) != keys
        or any(type(value) is not bool for value in options.values())
    ):
        raise ValueError("Excel导出选项必须准确覆盖全部布尔设置")
    if not allow_empty and not any(options.values()):
        raise ValueError("请至少选择一项工作表内容或定义名称")
    return dict(options)


STYLE_LAYERS = (
    ("字体", "F", "Font"),
    ("对齐", "A", "Alignment"),
    ("保护", "P", "Protection"),
)


def style_layer_records(records, field):
    """直接消费独立完整层，不拆组合样式或再次访问Excel。"""
    known = {member[2] for member in STYLE_LAYERS}
    for definition, scope in records:
        if (
            type(definition) is not dict or len(definition) != 1
            or not set(definition).issubset(known)
        ):
            raise ValueError("基础样式记录必须只含一个已知完整层")
        if field in definition:
            properties = definition[field]
            if type(properties) is not dict:
                raise TypeError("基础样式层定义必须是普通字典")
            yield properties, scope


def _range_list(choice, expression):
    """消费快照已有坐标表达，形成规范不重叠的范围数组。"""
    if type(expression) is not str or not expression:
        raise ValueError("格式记录必须具有明确非空范围")
    scope = parse_sheet_scope(
        expression, row_count=choice.row_count,
        column_count=choice.column_count,
    )
    return [
        rectangle.address(choice.row_count, choice.column_count)
        for rectangle in scope.rectangles
    ]


def _ordered_json(value):
    """记录外层按阅读语义保持字段顺序，完整标量仍严格JSON编码。"""
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    )


def compact_format_definition(definition):
    """只压缩已生成的格式说明；不改原生值、错误、状态或失败原因。

    采集快照及结论判断仍消费完整记录。
    输出副本删除固定说明和颜色解释依据，不修改原快照；
    不递归筛除任意原生Return中的同名字段。
    """
    if type(definition) is not dict:
        return definition
    result = dict(definition)
    for field in (
        "Meaning", "FormulaMeaning", "ConfigurationMeaning",
        "RecordMeaning", "GeometryMeaning", "FieldCompletenessMeaning",
    ):
        result.pop(field, None)

    mode = result.get("ColorMode")
    if type(mode) is dict:
        result["ColorMode"] = mode["mode"]

    for field in ("Font", "SingleCellReturns", "Interior"):
        if type(result.get(field)) is dict:
            result[field] = compact_format_definition(result[field])

    borders = result.get("Borders")
    if type(borders) is dict:
        result["Borders"] = {
            field: compact_format_definition(member)
            if field in (
                "左", "上", "下", "右", "左上至右下", "左下至右上",
            ) else member
            for field, member in borders.items()
        }

    presence = result.get("Presence")
    if type(presence) is dict:
        result["Presence"] = {
            field: member for field, member in presence.items()
            if field != "Basis"
        }

    for field in ("Coverage", "ExistenceCoverage"):
        coverage = result.get(field)
        if type(coverage) is dict:
            result[field] = {
                name: member for name, member in coverage.items()
                if name != "Meaning"
            }

    characters = result.get("CharactersFont")
    if type(characters) is dict:
        result["CharactersFont"] = compact_format_definition(characters)

    runs = result.get("runs")
    if type(runs) in (tuple, list):
        result["runs"] = [
            {
                **run,
                "Font": compact_format_definition(run["Font"]),
            }
            for run in runs
        ]
    return result


def iter_format_records(title, prefix, records, choice, *, incomplete=False):
    """规则、合并和字符段各行自包含；不按外观合并独立规则。"""
    yield "【" + title + "】\n"
    records = tuple(records)
    coverage_records = ()
    if prefix == "C":
        coverage_records = tuple(
            record for record in records
            if "CollectionCoverage" in record
        )
        records = tuple(
            record for record in records
            if "CollectionCoverage" not in record
        )
        for record in coverage_records:
            yield "集合覆盖: " + strict_json(record) + "\n"
    if incomplete:
        yield "部分结果；只列已取得记录，其他范围未确认，见本表章节缺项。\n"
    if not records:
        if prefix == "C":
            if incomplete:
                yield "没有已取得规则记录；未读规则不能判断为不存在。\n"
            elif any(
                record["CollectionCoverage"].get("status") == "确认不存在"
                for record in coverage_records
            ):
                yield "确认不存在：条件格式集合完整枚举为空。\n"
            elif coverage_records and all(
                record["CollectionCoverage"].get("status") == "已读取"
                for record in coverage_records
            ):
                yield "没有保留的选区内规则记录；原集合数量及枚举情况见集合覆盖。\n"
            else:
                yield "没有已取得规则记录；集合覆盖未确认，不能判断不存在。\n"
        elif not incomplete:
            yield "无\n"
        return
    for number, record in enumerate(records, 1):
        if prefix == "C":
            value = {
                "规则": {
                    name: member for name, member in record.items()
                    if name not in ("AppliesTo", "Selected")
                },
                "原范围": (
                    _range_list(choice, record["AppliesTo"])
                    if type(record.get("AppliesTo")) is str and record["AppliesTo"]
                    else record.get("AppliesTo", {"status": "未读取"})
                ),
                "导出范围": (
                    _range_list(choice, record["Selected"])
                    if type(record.get("Selected")) is str and record["Selected"]
                    else record.get("Selected", {"status": "未读取"})
                ),
            }
        elif prefix == "M":
            value = {
                "合并范围": record["range"],
                "导出范围": _range_list(choice, record["selected"]),
            }
        elif prefix == "T":
            record = compact_format_definition(record)
            value = {
                "字符段": [
                    {
                        "字体": run["Font"],
                        "起点": run["start"],
                        "长度": run["length"],
                    }
                    for run in record["runs"]
                ],
                "索引": record["index"],
                "范围": _range_list(choice, record["cell"]),
                "获取信息": {
                    field: member for field, member in record.items()
                    if field not in ("runs", "index", "cell")
                },
            }
        else:
            raise ValueError("格式记录编号类别非法")
        yield f"{prefix}{number}: " + _ordered_json(value) + "\n"


def build_sheet_read_text(
    catalog, reads, options, *, include_header=True, include_workbook_heads=True,
    workbook_numbers=None,
):
    if not isinstance(catalog, SheetCatalog):
        raise TypeError("工作表文本必须消费SheetCatalog")
    options = validate_sheet_options(options)
    reads = tuple(reads)
    if not reads:
        raise ValueError("没有选择工作表")
    seen = set()
    workbooks = {workbook.index: workbook for workbook in catalog.workbooks}
    for read in reads:
        if (
            not isinstance(read, SheetRead)
            or read.choice not in catalog.choices
            or read.choice.index in seen
        ):
            raise ValueError("工作表读取结果重复或不属于本次扫描")
        seen.add(read.choice.index)

    if include_header:
        yield "ZIPATCH_SHEET_READ\n"
        yield (
            "用途：AI阅读，不是工作簿备份或无损恢复格式。\n"
            "值与公式分节，行号后以列名定位。"
            "单元格行采用JSON风格并增加无引号Excel Error字面量，不是标准JSON。"
            "字符串使用JSON转义，数值为底层数值，布尔值不加引号。"
            "例如#N/A为已确认Error值，\"#N/A\"为字符串；Error值不是读取失败。"
            "公式正文与公式当前计算结果独立选择、分节输出；结果不保证最新。\n"
            "未列内容可能对应空白、关闭的内容选项或获取缺项；"
            "存在获取观察或覆盖限制时，不能据此判断对应坐标为空白。格式独立。\n"
            "样式按字体、对齐及保护独立分层；基础填充独立选择并逐格读取。"
            "基础边框、数据验证与当前显示格式独立选择；不采集渐变明细或像素资源。"
            "颜色分类见ColorMode，原生ThemeColor及错误码独立保留。"
            "无填充由Pattern表示，不以当前颜色字段追溯历史设色操作。"
            "每条属性记录自包含完整定义与范围数组，编号只在本表本章节有效。"
            "条件格式保留独立规则及原范围，字符字体保留Excel字符索引。"
            "交互对象覆盖所选整张工作表，不按单元格选区裁剪；"
            "未取得图片、图表实体、打印设置或窗体设计资源。\n"
            "本次未保存、关闭、主动重算工作簿或运行宏。\n"
        )
        yield "导出项目：" + "、".join(
            label for field, label in SHEET_OPTIONS if options[field]
        ) + "\n"
    indices = tuple(dict.fromkeys(
        read.choice.workbook_index for read in reads
    ))
    numbers = (
        {index: number for number, index in enumerate(indices, 1)}
        if workbook_numbers is None else workbook_numbers
    )
    for workbook_index in indices:
        sheet_number = 0
        workbook = workbooks[workbook_index]
        if include_workbook_heads:
            yield f"\n【工作簿 {numbers[workbook_index]}】{workbook.path}\n"
        for read in reads:
            if read.choice.workbook_index != workbook_index:
                continue
            choice = read.choice
            sheet_number += 1
            yield (
                f"\n【工作表 {numbers[workbook_index]}.{sheet_number}】"
                + strict_json(choice.name) + "\n"
            )
            yield strict_json({
                "CodeName": choice.code_name,
                "Visible": choice.visible,
                "Type": choice.sheet_type,
                "范围": read.scope.expression,
            }) + "\n"
            for title, records in read.context_sections:
                yield "【" + title + "】\n"
                for number, record in enumerate(records, 1):
                    yield f"X{number}: " + strict_json(record) + "\n"
            failed_sections = {
                failure["Section"] for failure in read.section_failures
            }
            if read.section_failures:
                yield "【本表章节缺项】\n"
                for failure in read.section_failures:
                    yield strict_json(failure) + "\n"
                yield (
                    "失败章节保留已经取得的字段及记录。"
                    "失败不表示内容不存在；以下空记录或未列坐标"
                    "不能用于判断失败章节的未读范围为空。\n"
                )
            if options["sheet_values"] or options["sheet_formulas"]:
                yield from iter_cell_sections(
                    read.cells, read.scope,
                    include_values=options["sheet_values"],
                    include_formulas=options["sheet_formulas"],
                    incomplete="单元格常量与公式" in failed_sections,
                )
            if options["sheet_formula_results"]:
                yield (
                    "计算结果说明：读取Excel当前已有Value2，不主动重算或刷新；"
                    "空字符串与Null仍保留，动态数组成员结果不登记为常量。\n"
                )
                yield from iter_cell_sections(
                    read.formula_results, read.scope,
                    include_values=True, include_formulas=False,
                    incomplete="单元格常量与公式" in failed_sections,
                    value_title="公式计算结果（当前值）",
                    include_empty_values=True,
                )
            if options["sheet_formulas"] or options["sheet_formula_results"]:
                yield "【动态数组溢出关联】\n"
                if "单元格常量与公式" in failed_sections:
                    yield "部分结果；未读范围见章节缺项，不能确认没有其他溢出关联。\n"
                elif not read.spills:
                    yield "无\n"
                for number, record in enumerate(read.spills, 1):
                    yield f"S{number}: " + strict_json(record) + "\n"
            sections = []
            if options["sheet_number_formats"]:
                sections.append(("数字格式", "N", read.number_formats))
            if options["sheet_fills"]:
                sections.append(("基础填充", "B", read.fills))
            if options["sheet_borders"]:
                sections.append(("基础边框", "E", read.borders))
            if options["sheet_validation"]:
                sections.append(("数据验证", "D", read.validation))
            if options["sheet_display_formats"]:
                sections.append(("当前显示格式", "V", read.display_formats))
            if options["sheet_styles"]:
                sections.extend(
                    (
                        title, prefix,
                        style_layer_records(read.styles, field),
                    )
                    for title, prefix, field in STYLE_LAYERS
                )
            if options["sheet_layout"]:
                sections.extend((
                    ("行布局", "R", read.row_layout),
                    ("列布局", "L", read.column_layout),
                ))
            failure_titles = {
                "基础填充": "单格格式",
                "基础边框": "单格格式",
                "数据验证": "数据验证",
                "当前显示格式": "单格格式",
                "字体": "单元格样式与字符字体",
                "对齐": "单元格样式与字符字体",
                "保护": "单元格样式与字符字体",
            }
            for title, prefix, records in sections:
                incomplete = failure_titles.get(title, title) in failed_sections
                groups = group_sheet_properties(
                    (
                        (compact_format_definition(definition), selected)
                        for definition, selected in records
                    ),
                    prefix=prefix,
                    row_count=choice.row_count,
                    column_count=choice.column_count,
                )
                yield from iter_property_section(title, groups, incomplete=incomplete)
            if options["sheet_interaction"]:
                yield "【工作表交互对象】\n"
                if "工作表交互对象" in failed_sections:
                    yield "部分结果；见本表章节缺项，不能据此判断未读对象不存在。\n"
                elif read.interaction is None:
                    yield "未采集；不能据此判断对象不存在。\n"
                elif not read.interaction:
                    empty_confirmed = any(
                        record.get("Owner") is None
                        and record.get("status") == "确认不存在"
                        for record in read.interaction_coverage
                    )
                    yield (
                        "确认不存在：Worksheet.Shapes完整枚举为空。\n"
                        if empty_confirmed else
                        "没有已取得形状记录；集合覆盖未确认，不能判断不存在。\n"
                    )
                for record in read.interaction_coverage:
                    yield "集合覆盖: " + strict_json(record) + "\n"
                for record in read.interaction or ():
                    yield record["id"] + ": " + strict_json(record) + "\n"
            if options["sheet_tables"]:
                yield "【Excel表格结构】\n"
                table_coverage = tuple(
                    record for record in read.tables
                    if "CollectionCoverage" in record
                )
                table_records = tuple(
                    record for record in read.tables
                    if "CollectionCoverage" not in record
                )
                for record in table_coverage:
                    yield "集合覆盖: " + strict_json(record) + "\n"
                if "Excel表格结构" in failed_sections:
                    yield "部分结果；缺失字段及未读成员不能判断为不存在，见本表章节缺项。\n"
                elif not table_records:
                    if any(
                        record["CollectionCoverage"].get("status") == "确认不存在"
                        for record in table_coverage
                    ):
                        yield "确认不存在：表格集合完整枚举为空。\n"
                    elif table_coverage and all(
                        record["CollectionCoverage"].get("status") == "已读取"
                        for record in table_coverage
                    ):
                        yield "没有保留的选区内表格记录；原集合数量及枚举情况见集合覆盖。\n"
                    else:
                        yield "没有已取得表格记录；集合覆盖未确认，不能判断不存在。\n"
                for number, record in enumerate(table_records, 1):
                    yield f"Q{number}: " + strict_json(record) + "\n"
            for field, title, records, prefix, failure_title in (
                ("sheet_conditions", "条件格式", read.conditions, "C", "条件格式规则"),
                ("sheet_merges", "合并单元格", read.merges, "M", "合并单元格"),
                ("sheet_styles", "字符字体", read.rich_text, "T", "单元格样式与字符字体"),
            ):
                if options[field]:
                    yield from iter_format_records(
                        title, prefix, records, choice,
                        incomplete=failure_title in failed_sections,
                    )
