# -*- coding: utf-8 -*-

"""已打开Excel的一次受控采集、内存快照输出及唯一成果发布。"""

from dataclasses import dataclass

from core.excel_read_selection import validate_excel_read_decision
from core.excel_sheet_export import (
    EXCEL_READ_OPTIONS, SHEET_OPTIONS, WorkbookNamesRead,
    build_sheet_read_text, iter_workbook_names_text, strict_json,
)
from core.vba_text import COMPONENT_LABELS, build_vba_read_text
from core.time_utils import current_timestamp_text
from core.content_publication import (
    ContentPublicationError, cleanup_content_artifact,
    prepare_stream_content_artifact, publish_content,
)
from core.directory_creation import (
    DirectoryCreationState, fixed_directory_observations,
)
from services.stream_output import StreamOutputError, StreamOutputResult
from services.excel_read_diagnostics import diagnostic_step
from services.excel_failure import clear_excel_exception_frames
from services.excel_context_reader import (
    ContextCapture, native_failure, read_application_context,
    read_workbook_context, snapshot_issues,
)


@dataclass(frozen=True)
class ExcelReadResult:
    output_file: str
    workbook_count: int
    component_count: int
    sheet_count: int
    cell_count: int
    output_result: object
    issues: tuple = ()
    assessment: dict | None = None


CONCLUSION_CATEGORIES = (
    "正常反馈", "读取异常", "待确认", "按策略未采集", "功能限制",
)


def classify_read_issue(issue):
    """原始状态与最终判断分开；未知原因不伪装成已定位的程序缺陷。"""
    if "ConclusionCategory" in issue:
        return dict(issue)
    status = issue["status"]
    location = issue.get("Location", "")
    field = issue.get("Field", "")
    theme_query = (
        location.rsplit("/", 1)[-1] in ("ThemeColor", "PatternThemeColor")
        or field in ("ThemeColor", "PatternThemeColor")
    )
    if status == "读取失败" and (
        theme_query
        or issue.get("Section") == "数据验证"
        and location.rsplit("/", 1)[-1] == "Type"
    ):
        category = "待确认"
        conclusion = (
            "主题关联未确定；现有证据不足以判断此反馈正常还是异常，"
            "不认定程序故障，也不确认没有主题色。"
            if theme_query else
            "数据验证存在性未确定；Type查询失败不能确认没有规则，"
            "此格验证识别尚未完成。"
        )
    elif status == "读取失败":
        category = "读取异常"
        conclusion = (
            "该字段调用未取得所需信息，读取存在缺项；"
            "是否为接口条件、来源状态或程序原因尚未定位，"
            "不影响其他已取得字段的有效性。"
        )
    elif status in ("未输出", "解读未确定", "读取不完整"):
        category = "待确认"
        conclusion = {
            "未输出": "信息未完整表达，不能按完整读取验收；不等同于COM调用失败。",
            "解读未确定": "原始信息保留，但语义判断尚未完成；不认定来源读取故障。",
            "读取不完整": "覆盖或对象配置未完整确认，不能按完整读取验收；已取得信息保留。",
        }[status]
    elif status == "暂不支持":
        category = "功能限制"
        conclusion = "当前功能未覆盖此项；不是已确认的程序失效，不能声称完整采集。"
    elif status in (
        "未读取", "已读取；目标隐藏", "已读取；目标正文隐藏",
    ):
        category = "按策略未采集"
        conclusion = (
            "按既定读取或敏感保护策略未采集／未公开此项；"
            "不是读取故障，不表示内容不存在。"
        )
    else:
        category = "待确认"
        conclusion = (
            "当前状态没有充分依据归入正常、读取异常或策略省略；"
            "原始信息保留，需要核对该状态的来源和覆盖。"
        )
    return {
        **issue,
        "ConclusionCategory": category,
        "Conclusion": conclusion,
        "ConclusionBasis": issue.get("reason") or "原位状态：" + status,
    }


def build_read_assessment(issues):
    """一次生成判定计数、定位分组及页面说明，消费者不重新裁决。"""
    counts = {category: 0 for category in CONCLUSION_CATEGORIES}
    workbook_counts = {}
    groups = {}
    raw_errors = 0
    for issue in issues:
        category = issue["ConclusionCategory"]
        counts[category] += 1
        index = issue["workbook_index"]
        current = workbook_counts.setdefault(
            index, {name: 0 for name in CONCLUSION_CATEGORIES},
        )
        current[category] += 1
        raw_errors += (
            issue["status"] == "读取失败"
            and issue.get("error_type") == "com_error"
        )
        field = (
            issue.get("ConclusionRootField")
            or issue.get("Field")
            or issue.get("Location", "").rsplit("/", 1)[-1]
        )
        key = (
            index, issue.get("Section"), category, issue["Conclusion"],
            issue["ConclusionBasis"], field,
        )
        group = groups.setdefault(key, {
            "workbook_index": index,
            "Section": issue.get("Section"),
            "Category": category,
            "Conclusion": issue["Conclusion"],
            "Basis": issue["ConclusionBasis"],
            "Field": field,
            "Count": 0,
            "PrerequisiteBlocked": 0,
            "Locations": [],
        })
        group["Count"] += 1
        group["PrerequisiteBlocked"] += (
            issue.get("ConclusionDependency") is not None
        )
        position = {
            name: issue[name]
            for name in (
                "Worksheet", "CodeName", "Component", "Object", "Name",
                "Range", "Row", "Column", "TableRecord", "Location",
                "ConclusionDependency", "ConclusionRootLocation",
                "ConclusionDependencyRole",
            )
            if name in issue
        }
        group["Locations"].append(position)
    title = (
        "Excel阅读成果已发布，存在读取异常或待确认项"
        if counts["读取异常"] or counts["待确认"] else
        "Excel阅读导出完成"
    )
    message = (
        f"正常反馈：{counts['正常反馈']} 条（不是程序故障）\n"
        f"读取异常：{counts['读取异常']} 条\n"
        f"待确认：{counts['待确认']} 条\n"
        f"按策略未采集：{counts['按策略未采集']} 条\n"
        f"功能限制：{counts['功能限制']} 条\n"
        f"原始COM错误状态记录：{raw_errors} 条"
        "（含正常反馈，不等于程序故障数）\n"
        "计数为状态记录数，不是独立对象数或实际COM调用总数。\n"
        "前置问题及关联未读／未确定状态合并展示；两条状态不表示两个独立故障。\n"
        "问题及合并范围见成果末尾【本次导出汇总】；原始错误见正文。"
    )
    return {
        "counts": counts,
        "workbooks": workbook_counts,
        "groups": tuple(groups.values()),
        "raw_com_error_records": raw_errors,
        "title": title,
        "message": message,
    }


def link_read_dependencies(issues):
    """只关联同一快照定位的前置状态，不改写原位状态或原始字段。

    工作簿、对象、章节和范围共同约束关联，不按工作表名称特判。
    缺少对应前置状态时保留依赖说明，不补造一次失败调用。
    """
    scope_fields = (
        "workbook_index", "Worksheet", "Component", "Object",
        "Section", "Range", "Row", "Column", "TableRecord",
    )

    def key(issue, location):
        return (
            *(strict_json(issue.get(field)) for field in scope_fields),
            location,
        )

    positions = {
        key(issue, issue.get("Location", "")): issue
        for issue in issues
    }
    linked = []
    for issue in issues:
        dependency = issue.get("ConclusionDependency")
        if dependency is None:
            linked.append(issue)
            continue
        root = positions.get(key(issue, dependency))
        seen = {issue.get("Location", "")}
        while root is not None and root.get("ConclusionDependency") is not None:
            location = root.get("Location", "")
            if location in seen:
                raise ValueError("读取结论依赖形成循环")
            seen.add(location)
            dependency = root["ConclusionDependency"]
            root = positions.get(key(issue, dependency))
        if root is None:
            linked.append({
                **issue,
                "ConclusionRootLocation": dependency,
                "ConclusionRootField": dependency.rsplit("/", 1)[-1],
                "ConclusionDependencyRole": "前置未取得导致后续未读；前置原值见正文",
            })
        else:
            linked.append({
                **issue,
                "ConclusionCategory": root["ConclusionCategory"],
                "Conclusion": root["Conclusion"],
                "ConclusionBasis": root["ConclusionBasis"],
                "ConclusionRootLocation": root.get("Location", dependency),
                "ConclusionRootField": (
                    root.get("Field")
                    or root.get("Location", dependency).rsplit("/", 1)[-1]
                ),
                "ConclusionDependencyRole": (
                    "同一前置问题关联的未读或未确定状态，不是独立调用失败"
                ),
            })
    return tuple(linked)


def excel_snapshot_issues(catalog, sheets, contexts, capture_failures, codes, names):
    """缺项原位记录是事实源；总览、汇总和页面消费同一清单。"""
    issues = []
    for read in names:
        issues.extend(
            {
                "workbook_index": read.workbook_index,
                "Section": "定义名称", **issue,
            }
            for issue in snapshot_issues(
                {"Coverage": read.coverage, "Items": read.names}, "定义名称",
            )
        )
    for code in codes:
        if code.design is not None:
            issues.extend(
                {
                    "workbook_index": code.choice.workbook_index,
                    "Section": "UserForm设计与控件",
                    "Component": code.choice.name,
                    **issue,
                }
                for issue in snapshot_issues(code.design, "UserForm")
            )
    for context in contexts:
        index = context["workbook_index"]
        for title, records in context["sections"]:
            issues.extend(
                {"workbook_index": index, "Section": title, **issue}
                for issue in snapshot_issues(records, title)
            )
    for failure in capture_failures:
        issues.append(dict(failure))
    for sheet in sheets:
        index = sheet.choice.workbook_index
        common = {
            "workbook_index": index,
            "Worksheet": sheet.choice.name,
            "CodeName": sheet.choice.code_name,
        }
        for failure in sheet.section_failures:
            issues.append({**common, **failure})
        for title, cells in (
            ("内容获取观察", sheet.cells),
            ("公式计算结果", sheet.formula_results),
        ):
            for cell in cells:
                if cell.observation is not None:
                    issues.extend(
                        {
                            **common, "Section": title,
                            "Row": cell.row, "Column": cell.column, **issue,
                        }
                        for issue in snapshot_issues(cell.observation, title)
                    )
        issues.extend(
            {**common, "Section": "形状集合覆盖", **issue}
            for issue in snapshot_issues(sheet.interaction_coverage, "形状集合")
        )
        for title, records in sheet.context_sections:
            issues.extend(
                {**common, "Section": title, **issue}
                for issue in snapshot_issues(records, title)
            )
        for title, records in (
            ("数字格式", sheet.number_formats),
            ("基础样式", sheet.styles),
            ("基础填充", sheet.fills),
            ("基础边框", sheet.borders),
            ("数据验证", sheet.validation),
            ("当前显示格式", sheet.display_formats),
            ("条件格式", sheet.conditions),
            ("行布局", sheet.row_layout),
            ("列布局", sheet.column_layout),
            ("字符字体", sheet.rich_text),
        ):
            for number, record in enumerate(records, 1):
                if title in (
                    "数字格式", "基础样式", "基础填充", "行布局", "列布局",
                    "基础边框", "数据验证", "当前显示格式",
                ):
                    definition, scope = record
                    location = f"{title}/{number}"
                    issues.extend(
                        {
                            **common, "Section": title,
                            "Range": scope.expression, **issue,
                        }
                        for issue in snapshot_issues(definition, location)
                    )
                else:
                    issues.extend(
                        {
                            **common, "Section": title,
                            **(
                                {"Range": record["cell"]}
                                if title == "字符字体" and "cell" in record else {}
                            ),
                            **issue,
                        }
                        for issue in snapshot_issues(
                            record, f"{title}/{number}",
                        )
                    )
        for number, table in enumerate(sheet.tables, 1):
            issues.extend(
                {
                    **common, "Section": "Excel表格结构",
                    "TableRecord": number, **issue,
                }
                for issue in snapshot_issues(table, f"表格/{number}")
            )
        for record in sheet.interaction or ():
            for field, status in record["FieldStatus"].items():
                if status["status"] != "已读取":
                    if status["status"] == "确认不存在":
                        continue
                    issues.append({
                        **common, "Section": "工作表交互对象",
                        "Object": record["id"],
                        "Name": record["properties"].get("Name"),
                        "Field": field, **status,
                    })
            if "OLEOuter" in record:
                issues.extend(
                    {
                        **common, "Section": "工作表交互对象",
                        "Object": record["id"],
                        "Name": record["properties"].get("Name"),
                        **issue,
                    }
                    for issue in snapshot_issues(record["OLEOuter"], "OLEOuter")
                )
            # FieldStatus已承担字段调用事实；这里只补其值内部的表达限制，
            # 例如成功列表中的特殊成员，不重复统计字段状态。
            for issue in snapshot_issues(
                {
                    "Properties": record["properties"],
                    "ControlFormat": record.get("ControlFormat", {}),
                },
                record["id"],
            ):
                if issue["status"] == "未输出":
                    field_status = record["FieldStatus"]
                    represented_field = issue["Location"].rsplit("/", 1)[-1]
                    label = (
                        "ControlFormat." + represented_field
                        if "/ControlFormat/" in issue["Location"]
                        else represented_field
                    )
                    if (
                        label in field_status
                        and field_status[label]["status"] == "未输出"
                    ):
                        continue
                    issues.append({
                        **common, "Section": "工作表交互对象",
                        "Object": record["id"], **issue,
                    })
            if record["details_status"] == "暂不支持":
                issues.append({
                    **common, "Section": "工作表交互对象",
                    "Object": record["id"],
                    "Name": record["properties"].get("Name"),
                    "status": "暂不支持",
                    "reason": record.get("details_reason", ""),
                })
    return link_read_dependencies(tuple(
        classify_read_issue(issue) for issue in issues
    ))


def human_issue_locations(group, sheets):
    """将同类问题的实际地址合并；不输出采集序号或逐项重复解释。

    工作表、组件、对象及字段关系分别保留。
    仅已有明确地址参与纯几何合并，不扩展范围或读取Excel；
    没有地址的记录仍保留其定位，不靠数量猜覆盖。
    """
    from core.excel_sheet_text import parse_sheet_scope, union_rectangles

    choices = {
        (read.choice.workbook_index, read.choice.name): read.choice
        for read in sheets
    }
    locations = {}

    def field_path(location):
        # 格式问题路径前两段是章节和采集记录序号，
        # 不是正文归组后的N/V/F编号；后续字段及字符段索引保留。
        parts = location.split("/")
        if len(parts) > 2 and parts[1].isdigit():
            return "/".join(parts[2:])
        return location

    for position in group["Locations"]:
        field = field_path(position.get("Location", ""))
        dependency = position.get("ConclusionDependency")
        root = position.get("ConclusionRootLocation")
        relation = (
            field_path(dependency) if dependency is not None else ""
        )
        if root is not None and field_path(root) != relation:
            relation += (" → " if relation else "") + field_path(root)
        owner = tuple(
            (name, position[name])
            for name in (
                "Worksheet", "Component", "Object", "Name",
            )
            if name in position and position[name] is not None
        )
        key = owner, field, relation
        member = locations.setdefault(key, {
            "owner": owner,
            "field": field,
            "relation": relation,
            "rectangles": [],
            "other": [],
        })
        expression = position.get("Range")
        choice = choices.get((
            group["workbook_index"], position.get("Worksheet"),
        ))
        if type(expression) is str and expression and choice is not None:
            scope = parse_sheet_scope(
                expression, row_count=choice.row_count,
                column_count=choice.column_count,
            )
            member["rectangles"].extend(scope.rectangles)
        else:
            remaining = {
                name: position[name]
                for name in ("Range", "Row", "Column", "TableRecord")
                if name in position
            }
            if not remaining and position.get("Location"):
                remaining["定位"] = position["Location"]
            if remaining and remaining not in member["other"]:
                member["other"].append(remaining)

    for member in locations.values():
        owner = "｜".join(str(value) for _, value in member["owner"])
        label = "｜".join(
            value for value in (owner, member["field"]) if value
        ) or group["Field"]
        if member["relation"]:
            label += "（关联 " + member["relation"] + "）"
        ranges = member["rectangles"]
        addresses = []
        if ranges:
            worksheet = dict(member["owner"]).get("Worksheet")
            choice = choices[group["workbook_index"], worksheet]
            addresses = [
                rectangle.address(choice.row_count, choice.column_count)
                for rectangle in union_rectangles(ranges)
            ]
        detail = "、".join(addresses)
        if member["other"]:
            detail += ("；" if detail else "") + "；".join(
                strict_json(value) for value in member["other"]
            )
        yield "  - " + label + ("：" + detail if detail else "") + "\n"


def excel_read_chunks(
    catalog, codes, sheets, options, *, names=(),
    contexts=(), capture_failures=(), issues=None, assessment=None,
):
    """编号、分类、统计及缺项只消费同一份普通快照。"""
    codes, sheets, names = tuple(codes), tuple(sheets), tuple(names)
    contexts, capture_failures = tuple(contexts), tuple(capture_failures)
    contexts_by_workbook = {}
    for context in contexts:
        index = context["workbook_index"]
        if (
            index in contexts_by_workbook
            or index not in {book.index for book in catalog.sheets.workbooks}
        ):
            raise ValueError("工作簿环境快照重复或不属于本次目录")
        contexts_by_workbook[index] = context
    if issues is None:
        issues = excel_snapshot_issues(
            catalog, sheets, contexts, capture_failures, codes, names,
        )
    if assessment is None:
        assessment = build_read_assessment(issues)
    names_by_workbook = {}
    valid_workbooks = {workbook.index for workbook in catalog.sheets.workbooks}
    for read in names:
        if (
            not isinstance(read, WorkbookNamesRead)
            or read.workbook_index not in valid_workbooks
            or read.workbook_index in names_by_workbook
        ):
            raise ValueError("定义名称快照重复或不属于本次工作簿")
        names_by_workbook[read.workbook_index] = read
    code_groups, sheet_groups = {}, {}
    for code in codes:
        code_groups.setdefault(code.choice.workbook_index, []).append(code)
    for sheet in sheets:
        sheet_groups.setdefault(sheet.choice.workbook_index, []).append(sheet)
    workbooks = tuple(
        workbook for workbook in catalog.sheets.workbooks
        if (
            workbook.index in code_groups or workbook.index in sheet_groups
            or workbook.index in names_by_workbook
            or workbook.index in contexts_by_workbook
            or any(
                failure["workbook_index"] == workbook.index
                for failure in capture_failures
            )
        )
    )
    numbers = {
        workbook.index: number for number, workbook in enumerate(workbooks, 1)
    }
    constants = formulas = errors = 0
    for sheet in sheets:
        for cell in sheet.cells:
            if not cell.effective:
                continue
            if cell.formula is not None:
                formulas += 1
            elif cell.error is not None:
                errors += 1
            else:
                constants += 1
    code_counts = {
        kind: sum(code.choice.kind == kind for code in codes)
        for kind in COMPONENT_LABELS
    }

    yield "ZIPATCH_EXCEL_READ\n"
    yield "生成时间：" + current_timestamp_text() + "\n\n"
    yield (
        "用途：供AI阅读当前Excel内存；不是备份或可执行修改包。\n"
        "字符串带引号，数字保留底层值；#N/A是错误值，\"#N/A\"是文字。"
        "值与公式分节，公式当前结果不保证最新。"
        "原生值、错误及缺项保留；ColorMode是补充分类，不是原生属性。\n"
        "仅采集所选内容；名称及绑定不求值，敏感正文按既定策略处理。"
        "不保存、关闭、主动重算、刷新或运行宏；"
        "普通快照不保证瞬时原子一致性。\n"
    )
    if sheets or names:
        yield "Excel导出项目：" + "、".join(
            label for field, label in EXCEL_READ_OPTIONS if options[field]
        ) + "\n"

    yield "\n【现状总览】\n"
    yield "目录与选择如下；实际缺项及使用影响见末尾【本次导出汇总】。\n"
    for workbook in workbooks:
        yield strict_json({
            "工作簿编号": numbers[workbook.index],
            "路径": workbook.path,
            "代码组件数": len(code_groups.get(workbook.index, ())),
            "UserForm设计": [
                {
                    "组件": code.choice.name,
                    "状态": code.design["status"],
                    "对象记录数": len(code.design["Objects"]),
                    "含窗体根及Page": True,
                    "SavedBeforeDesigner": code.design["SavedBeforeDesigner"],
                    "SavedAfterDesigner": code.design["SavedAfterDesigner"],
                    "SavedAfterDesignRead": code.design["SavedAfterDesignRead"],
                }
                for code in code_groups.get(workbook.index, ())
                if code.design is not None
            ],
            "工作表快照数": len(sheet_groups.get(workbook.index, ())),
            "定义名称": (
                names_by_workbook[workbook.index].coverage["status"]
                if workbook.index in names_by_workbook else
                "读取失败" if any(
                    failure["workbook_index"] == workbook.index
                    and failure["Section"] == "定义名称"
                    for failure in capture_failures
                ) else "未选择"
            ),
            "扩展章节": [
                title for title, _ in contexts_by_workbook.get(
                    workbook.index, {"sections": ()},
                )["sections"]
            ],
            "读取结论记录数": assessment["workbooks"].get(
                workbook.index,
                {category: 0 for category in CONCLUSION_CATEGORIES},
            ),
            "计数说明": (
                "正常反馈不计为读取异常；待确认不认定程序故障。"
                "各项为状态记录数，不是独立对象数。"
            ),
        }) + "\n"
        for number, sheet in enumerate(sheet_groups.get(workbook.index, ()), 1):
            selected = options["sheet_interaction"]
            interaction_failed = any(
                failure["Section"] == "工作表交互对象"
                for failure in sheet.section_failures
            )
            status = (
                "未选择" if not selected else
                "部分结果；见本表章节缺项" if interaction_failed else
                "未采集" if sheet.interaction is None else
                (
                    "确认不存在" if any(
                        member.get("Owner") is None
                        and member.get("status") == "确认不存在"
                        for member in sheet.interaction_coverage
                    ) else "集合覆盖未确认"
                ) if not sheet.interaction else
                "部分读取；集合覆盖未确认" if any(
                    member.get("status") == "读取不完整"
                    for member in sheet.interaction_coverage
                ) else
                "部分读取；存在字段、表达或覆盖缺项" if any(
                    issue["workbook_index"] == workbook.index
                    and issue.get("Worksheet") == sheet.choice.name
                    and issue["Section"] in (
                        "工作表交互对象", "形状集合覆盖",
                    )
                    and issue["status"] in (
                        "读取失败", "读取不完整", "未输出",
                    )
                    for issue in issues
                ) else "已读取支持范围；未读项另列"
            )
            yield strict_json({
                "工作表编号": f"{numbers[workbook.index]}.{number}",
                "名称": sheet.choice.name,
                "单元格范围表达": sheet.scope.expression,
                "交互对象范围": "整张所选工作表",
                "交互对象状态": status,
                "形状记录数": (
                    None if not selected or sheet.interaction is None
                    else len(sheet.interaction)
                ),
                "计数含组成员": True,
                "交互功能字段失败数": (
                    None if not selected or sheet.interaction is None else
                    sum(
                        status["status"] == "读取失败"
                        for record in sheet.interaction
                        for status in record["FieldStatus"].values()
                    )
                ),
            }) + "\n"

    yield "\n【对象原始信息】\n"
    for workbook in workbooks:
        yield f"\n【工作簿 {numbers[workbook.index]}】{workbook.path}\n"
        for title, records in contexts_by_workbook.get(
            workbook.index, {"sections": ()},
        )["sections"]:
            yield "【" + title + "】\n"
            for number, record in enumerate(records, 1):
                yield f"X{number}: " + strict_json(record) + "\n"
        for failure in capture_failures:
            if failure["workbook_index"] == workbook.index:
                yield "【读取缺项】\n" + strict_json(failure) + "\n"
        if workbook.index in names_by_workbook:
            yield from iter_workbook_names_text(names_by_workbook[workbook.index])
        current_codes = tuple(code_groups.get(workbook.index, ()))
        current_sheets = tuple(sheet_groups.get(workbook.index, ()))
        if current_codes:
            yield build_vba_read_text(
                catalog.vba, current_codes,
                include_header=False, include_workbook_heads=False,
                workbook_numbers=numbers,
            )
        if current_sheets:
            yield from build_sheet_read_text(
                catalog.sheets, current_sheets, options,
                include_header=False, include_workbook_heads=False,
                workbook_numbers=numbers,
            )

    yield "\n【明确关联索引】\n"
    yield (
        "仅列同一快照的原生明确关系；宏和绑定目标是原表达式，"
        "未求值、未解析为过程或目标区域。对象编号仅在本次阅读有效。\n"
    )
    relation_count = 0
    for workbook in workbooks:
        for number, code in enumerate(code_groups.get(workbook.index, ()), 1):
            if code.design is None:
                continue
            prefix = f"代码{numbers[workbook.index]}.{number}/"
            for record in code.design["Objects"]:
                owner = prefix + record["id"]
                for membership in record.get("DesignMemberships", ()):
                    yield strict_json({
                        "来源": owner,
                        "关系": "设计集合成员",
                        "目标对象": prefix + membership["Owner"],
                        "集合": membership["Member"],
                        "原生索引": membership["Index"],
                        "证据": membership["Evidence"],
                        "说明": membership["Meaning"],
                    }) + "\n"
                    relation_count += 1
                parent = record.get("Parent")
                if (
                    type(parent) is dict
                    and parent.get("status") == "已读取"
                    and "ObservationId" in parent
                ):
                    relation = {
                        "来源": owner,
                        "关系": "原生Parent",
                        "目标观察对象": prefix + parent["ObservationId"],
                        "目标原始类型": parent["RawType"],
                        "目标原始名称": parent["Name"],
                        "证据": parent["Evidence"],
                        "说明": (
                            "观察对象与设计对象编号分别表达；"
                            "未匹配设计对象不表示Parent读取失败"
                        ),
                    }
                    if "DesignObjectReference" in parent:
                        relation["对应设计对象"] = (
                            prefix + parent["DesignObjectReference"]
                        )
                        relation["对应依据"] = (
                            parent["DesignObjectReferenceEvidence"]
                        )
                    yield strict_json(relation) + "\n"
                    relation_count += 1
                for field in ("ControlSource", "RowSource"):
                    expression = record["Properties"].get(field)
                    if type(expression) is str and expression:
                        yield strict_json({
                            "来源": owner, "关系": field,
                            "目标表达式": expression,
                            "证据": "native_design_binding_expression",
                        }) + "\n"
                        relation_count += 1
    if options["sheet_interaction"]:
        for workbook in workbooks:
            for number, sheet in enumerate(sheet_groups.get(workbook.index, ()), 1):
                prefix = f"{numbers[workbook.index]}.{number}/"
                if sheet.interaction is None:
                    continue
                for record in sheet.interaction:
                    owner = prefix + record["id"]
                    parent = record["parent"]
                    if parent is not None:
                        yield strict_json({
                            "来源": owner, "关系": "组成员",
                            "目标对象": prefix + parent,
                            "证据": "native_GroupItems_membership",
                        }) + "\n"
                        relation_count += 1
                    for membership in record.get("AdditionalMemberships", ()):
                        yield strict_json({
                            "来源": owner, "关系": "附加原生成员关系",
                            "集合": membership["Collection"],
                            "集合索引": membership["Index"],
                            "目标对象": (
                                prefix + membership["Parent"]
                                if membership["Parent"] is not None else
                                "本工作表Shapes"
                            ),
                            "证据": membership["Evidence"],
                        }) + "\n"
                        relation_count += 1
                    action = record["properties"].get("OnAction", "")
                    if type(action) is str and action:
                        yield strict_json({
                            "来源": owner, "关系": "宏绑定",
                            "目标表达式": action,
                            "证据": "native_OnAction",
                        }) + "\n"
                        relation_count += 1
                    detail = record.get("ControlFormat", {})
                    for field in ("LinkedCell", "ListFillRange"):
                        expression = detail.get(field, "")
                        if type(expression) is str and expression:
                            yield strict_json({
                                "来源": owner, "关系": field,
                                "目标表达式": expression,
                                "证据": "native_binding_expression",
                            }) + "\n"
                            relation_count += 1
    for workbook in workbooks:
        for number, sheet in enumerate(
            sheet_groups.get(workbook.index, ()), 1,
        ):
            prefix = f"{numbers[workbook.index]}.{number}"
            for title, records in sheet.context_sections:
                if title != "工作表查询输出摘要":
                    continue
                for collection in records:
                    for item in collection["Items"]:
                        connection = item.get("WorkbookConnection")
                        if (
                            type(connection) is dict
                            and type(connection.get("Name")) is str
                            and connection["Name"]
                        ):
                            yield strict_json({
                                "关系": "查询输出连接",
                                "来源": prefix + "/QueryTable/" + str(item["Index"]),
                                "查询名称": item.get("Name"),
                                "连接名称": connection["Name"],
                                "证据": "native_WorkbookConnection",
                                "说明": "名称来自原生对象；未据此猜测Power Query对应关系",
                            }) + "\n"
                            relation_count += 1
    if not relation_count:
        yield "本次没有已取得的非空支持关联；不代表其他类别没有关联。\n"

    yield "\n【本次导出汇总】\n"
    yield (
        f"已输出：{len(workbooks)}个工作簿，"
        f"{len(codes)}个代码组件，{len(sheets)}张工作表，"
        f"{sum(len(read.names) for read in names)}条定义名称。\n"
    )
    if codes:
        yield (
            f"代码类别：标准模块{code_counts[1]}，类模块{code_counts[2]}，"
            f"UserForm{code_counts[3]}，文档模块{code_counts[100]}。\n"
        )
    if sheets:
        yield (
            f"选区：{sum(sheet.scope.cell_count for sheet in sheets)}格；"
            f"有效内容：{constants}个普通值，{errors}个错误值，"
            f"{formulas}条公式。\n"
        )
        if options["sheet_formula_results"]:
            result_records = sum(len(sheet.formula_results) for sheet in sheets)
            result_observations = sum(
                cell.observation is not None
                for sheet in sheets for cell in sheet.formula_results
            )
            yield (
                f"公式当前结果：{result_records}条记录"
                f"（其中获取观察{result_observations}条；含空结果，不保证最新）。\n"
            )
        yield "工作表范围：\n"
        for workbook in workbooks:
            for number, sheet in enumerate(
                sheet_groups.get(workbook.index, ()), 1,
            ):
                yield (
                    f"- {numbers[workbook.index]}.{number} {sheet.choice.name}"
                    f"：{sheet.scope.expression}\n"
                )

    counts = assessment["counts"]
    yield (
        "\n读取情况（状态记录数，不是独立故障数）："
        f"异常{counts['读取异常']}，待确认{counts['待确认']}，"
        f"功能限制{counts['功能限制']}，策略未采集{counts['按策略未采集']}，"
        f"正常反馈{counts['正常反馈']}。\n"
    )
    if counts["读取异常"] or counts["待确认"]:
        yield "已有内容可阅读，但下列范围存在缺项；未读不表示不存在。\n"
    elif counts["功能限制"] or counts["按策略未采集"]:
        yield "本次已取得内容可阅读；未覆盖或按策略未采集的内容如下。\n"
    else:
        yield "本次没有记录到读取缺项；不代表采集了所有Excel属性。\n"

    for category, heading in (
        ("读取异常", "未取得的信息"),
        ("待确认", "尚未确定的信息"),
        ("功能限制", "功能未覆盖"),
        ("按策略未采集", "按策略未采集"),
        ("正常反馈", "正常反馈（不是故障）"),
    ):
        selected_groups = tuple(
            group for group in assessment["groups"]
            if group["Category"] == category
        )
        if not selected_groups:
            continue
        yield "\n" + heading + "：\n"
        for group in selected_groups:
            conclusion = group["Conclusion"]
            if category == "正常反馈":
                conclusion = (
                    "自动颜色，无主题编号。"
                    if "自动颜色" in conclusion else
                    "非主题颜色，无主题编号。"
                )
            elif category == "读取异常":
                conclusion = "字段读取失败；原始错误见对应正文。"
            elif category == "待确认":
                if group["Section"] == "数据验证" and group["Field"] == "Type":
                    conclusion = "验证识别未完成，不能判断无规则。"
                elif group["Field"] in ("CharactersFont", "Characters"):
                    conclusion = "当前显示字符字体未完整取得。"
                elif group["Field"] in ("ThemeColor", "PatternThemeColor"):
                    conclusion = "主题关联未确定。"
                else:
                    conclusion = (
                        "信息表达、配置或覆盖尚未完整确认；具体原因见正文。"
                    )
            yield (
                f"- 工作簿{numbers[group['workbook_index']]}｜"
                f"{group['Section']}｜{group['Field']}：{conclusion}"
                f" 状态记录{group['Count']}条"
                + (
                    f"（其中关联前置缺失{group['PrerequisiteBlocked']}条）"
                    if group["PrerequisiteBlocked"] else ""
                )
                + "\n"
            )
            yield from human_issue_locations(group, sheets)

    if options["sheet_display_formats"] and sheets:
        yield (
            "\n显示数字格式已知限制：原生返回可能仍是基础格式，"
            "不能据此判断条件格式后的实际数字显示；其他显示属性分别判断。\n"
        )
    yield (
        "说明：相关字段共享前置问题时合并范围展示，不重复计算独立故障。"
        "原始返回、状态和错误保留在正文；本次未保存或关闭工作簿。\n"
    )


def _capture_excel_snapshot(reader, output, select_objects, check_cancel, report):
    """保护从目录扫描前持续到快照完成；退出后才交付普通数据。"""
    with diagnostic_step(report, "扫描、选择与采集的普通交互保护"):
        with reader.scan_protection(check_cancel):
            return _read_excel_snapshot(
                reader, output, select_objects, check_cancel, report,
            )


def _read_excel_snapshot(reader, output, select_objects, check_cancel, report):
    """固定目录和正文共用保护窗口；COM局部引用不进入输出阶段。"""
    try:
        with diagnostic_step(report, "扫描已打开工作簿、工作表及VBA目录"):
            catalog = reader.scan(output, check_cancel)
        check_cancel()
        with diagnostic_step(report, "等待用户选择导出对象和范围"):
            decision = select_objects(catalog)
        check_cancel()
        if decision is None:
            from services.excel_read_diagnostics import ExcelReadCancelled

            raise ExcelReadCancelled(
                "Excel阅读选择已取消，未读取正文或发布成果"
            )
        fixed = validate_excel_read_decision(catalog, decision)
        sheet_choices = {
            choice.index: choice for choice in catalog.sheets.choices
        }
        if report is not None:
            report(
                f"选择固定：代码{len(fixed.components)}个；"
                f"工作表{len(fixed.sheets)}张；开始一次采集。"
                "采集期间不得有外部自动化、后台刷新或共同编辑干扰。"
            )
        codes, sheets, names = [], [], []
        contexts, capture_failures = [], []
        applications = {}
        selected_workbooks = {
            *(catalog.vba.choices[number].workbook_index for number in fixed.components),
            *(sheet_choices[number].workbook_index for number, _ in fixed.sheets),
        }
        with diagnostic_step(report, "采集保护与一次内存快照获取"):
            with reader.capture(fixed, check_cancel):
                catalog = reader._read_catalog
                sheet_choices = {
                    choice.index: choice for choice in catalog.sheets.choices
                }
                for workbook in catalog.sheets.workbooks:
                    if workbook.index not in selected_workbooks:
                        continue
                    check_cancel()
                    if fixed.options["workbook_environment"]:
                        instance = workbook.instance_index
                        if instance not in applications:
                            applications[instance] = read_application_context(
                                ContextCapture(reader, check_cancel),
                                reader._bindings[workbook.index]["application"],
                            )
                    context = read_workbook_context(
                        reader, workbook.index, fixed.options, check_cancel,
                        applications.get(workbook.instance_index),
                    )
                    contexts.append(context)
                    if fixed.options["workbook_names"]:
                        try:
                            with diagnostic_step(
                                report, "首次读取定义名称：" + workbook.path,
                            ):
                                names.append(reader.read_names(workbook.index, check_cancel))
                        except reader.com_error as error:
                            capture_failures.append({
                                "workbook_index": workbook.index,
                                "Section": "定义名称",
                                **native_failure(error),
                            })
                            check_cancel()
                for number in fixed.components:
                    check_cancel()
                    choice = catalog.vba.choices[number]
                    try:
                        with diagnostic_step(report, "首次读取代码：" + choice.name):
                            codes.append(reader.read_code(choice, check_cancel))
                    except reader.com_error as error:
                        capture_failures.append({
                            "workbook_index": choice.workbook_index,
                            "Section": "完整可见代码", "Component": choice.name,
                            **native_failure(error),
                        })
                        check_cancel()

                sheet_content_enabled = any(
                    fixed.options[field] for field, _ in SHEET_OPTIONS
                )
                for number, expression in fixed.sheets:
                    if not sheet_content_enabled:
                        continue
                    check_cancel()
                    choice = sheet_choices[number]
                    with diagnostic_step(report, "首次读取工作表：" + choice.name):
                        sheets.append(reader.read_sheet(
                            choice, expression, fixed.options, check_cancel,
                        ))
        return (
            catalog, tuple(codes), tuple(sheets), tuple(names), fixed,
            tuple(contexts), tuple(capture_failures),
        )
    except reader.com_error as error:
        from traceback import format_exc
        raise OSError(
            "Excel扫描或一次采集失败，未发布通过子集。\n"
            f"原生错误：{error!r}\n\n【调用位置】\n" + format_exc()
        ) from error


def export_open_excel(
    output, *, select_objects, check_cancel, report=None,
    connection_recovery=None, lifecycle_report=None,
    interactive_recovery=None,
):
    from sys import exception
    from services.excel_read_reader import ExcelReadReader

    if not callable(select_objects) or not callable(check_cancel):
        raise TypeError("统一导出需要选择和取消能力")
    if report is not None and not callable(report):
        raise TypeError("诊断反馈必须可调用")
    if lifecycle_report is not None and not callable(lifecycle_report):
        raise TypeError("范围及资源退出反馈必须可调用")
    if interactive_recovery is not None and not callable(interactive_recovery):
        raise TypeError("原有交互锁的用户决定必须可调用")
    with diagnostic_step(report, "初始化原生Excel会话"):
        reader = ExcelReadReader()
    reader.report = report
    reader.lifecycle_report = lifecycle_report
    reader.connection_recovery = connection_recovery
    reader.interactive_recovery = interactive_recovery
    try:
        try:
            catalog, codes, sheets, names, fixed, contexts, capture_failures = _capture_excel_snapshot(
                reader, output, select_objects, check_cancel, report,
            )
        finally:
            # 读取调用已经退出，先释放异常帧中的原生局部引用，
            # 再清空读取器持有的绑定并结束本次STA初始化责任。
            clear_excel_exception_frames(exception())
            with diagnostic_step(report, "释放本线程Excel引用及STA会话"):
                reader.close()
            if lifecycle_report is not None:
                lifecycle_report(
                    "本线程Excel引用及STA会话已释放；"
                    "Interactive归还结果以此前交互恢复记录为准。"
                )

        from core.excel_color import explain_sheet_colors

        explain_sheet_colors(sheets)
        issues = excel_snapshot_issues(
            catalog, sheets, contexts, capture_failures, codes, names,
        )
        assessment = build_read_assessment(issues)

        def output_chunks():
            with diagnostic_step(report, "从内存快照生成阅读文本及UTF-8暂存流"):
                for chunk in excel_read_chunks(
                    catalog, codes, sheets, fixed.options, names=names,
                    contexts=contexts, capture_failures=capture_failures,
                    issues=issues, assessment=assessment,
                ):
                    check_cancel()
                    yield chunk.encode("utf-8")

        directory_state = DirectoryCreationState()
        directory_results = []
        artifact = None
        try:
            with diagnostic_step(report, "固定必要输出目录创建"):
                check_cancel()
                try:
                    directory_state.ensure_all(
                        fixed_directory_observations(output),
                        record_step=directory_results.append,
                        stage=lambda target, phase: None,
                    )
                except (OSError, ValueError) as error:
                    raise StreamOutputError(StreamOutputResult(
                        output, tuple(directory_results), None,
                        "固定必要输出目录创建", error,
                    )) from error
            with diagnostic_step(report, "完整阅读文本暂存准备及关闭"):
                artifact = prepare_stream_content_artifact(output, output_chunks())
            check_cancel()
            directory_state.recheck_parents(output)
            with diagnostic_step(report, "完整成果正式发布及核验"):
                try:
                    publication = publish_content(artifact)
                except ContentPublicationError as error:
                    raise StreamOutputError(StreamOutputResult(
                        output, tuple(directory_results), error.result,
                        "完整成果正式发布", error,
                    )) from error
                published = StreamOutputResult(
                    output, tuple(directory_results), publication, "completed",
                )
        finally:
            cleanup_content_artifact(artifact)

        workbook_indices = {
            *(code.choice.workbook_index for code in codes),
            *(sheet.choice.workbook_index for sheet in sheets),
            *(read.workbook_index for read in names),
            *(context["workbook_index"] for context in contexts),
            *(failure["workbook_index"] for failure in capture_failures),
        }
        return ExcelReadResult(
            str(published.target), len(workbook_indices), len(codes), len(sheets),
            sum(sum(cell.effective for cell in sheet.cells) for sheet in sheets),
            published, issues, assessment,
        )
    finally:
        # 输出阶段只持有普通快照；reader不再承担第二次关闭责任。
        reader = None