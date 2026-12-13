# -*- coding: utf-8 -*-

"""当前固定Excel对象的环境、引用、筛选及说明信息。

不建立另一会话，不运行宏或刷新，不加载Designer或OLE实体。
字段失败与集合覆盖分别表达，未知对象不转换为业务字符串。
"""

from core.excel_sheet_export import strict_json
from core.excel_sheet_text import intersect_scopes
from core.excel_read_values import (
    is_native_read_object, read_quantity, represent_read_value,
)


def native_failure(error):
    detail = getattr(error, "excepinfo", None)
    return {
        "status": "读取失败",
        "error_type": "com_error",
        "HRESULT": getattr(error, "hresult", None),
        "SCODE": (
            detail[5]
            if isinstance(detail, (tuple, list)) and len(detail) >= 6
            else None
        ),
    }


def not_read(reason):
    return {"status": "未读取", "reason": reason}


class ContextCapture:
    """只拥有本次字段调用，不缓存原生对象或跨任务结论。"""

    def __init__(self, reader, check_cancel):
        self.reader = reader
        self.check_cancel = check_cancel

    def call(self, action):
        self.check_cancel()
        try:
            value = action()
        except self.reader.com_error as error:
            value = native_failure(error)
        self.check_cancel()
        return value

    def get(self, native, field):
        if not is_native_read_object(native):
            self.check_cancel()
            return {
                "status": "未输出",
                "Return": represent_read_value(native),
                "RequestedField": field,
                "reason": (
                    "上级调用没有交付可使用的COM包装；原返回保留，"
                    "未调用该返回的属性或默认成员，不推断对象不存在"
                ),
            }
        def acquire():
            try:
                return getattr(native, field)
            except AttributeError:
                # 仅容纳明确成员的包装查找失败，不包围业务计算。
                return {
                    "status": "暂不支持",
                    "reason": "当前原生包装未提供成员：" + field,
                }
        return self.call(acquire)

    def fields(self, native, fields):
        result = {
            field: represent_read_value(self.get(native, field))
            for field in fields
        }
        strict_json(result)
        return result

    def members(self, action, collect):
        """原始数量与枚举覆盖分开；已取得成员不因解释失败丢失。"""
        collection = self.call(action)
        if type(collection) is dict:
            return {
                "status": "读取不完整", "Collection": collection, "Items": [],
            }
        if collection is None:
            return {
                "status": "读取不完整",
                "Collection": {
                    "status": "已读取",
                    "Value": None,
                    "ReturnMeaning": "集合入口返回Nothing；不据此推断空集合",
                },
                "Items": [],
                "reason": "未取得可枚举集合；没有完成空集合确认",
            }
        if not is_native_read_object(collection):
            return {
                "status": "读取不完整",
                "Collection": represent_read_value(collection),
                "Items": [],
                "reason": "成功返回不是可枚举COM包装；保留原返回，未请求成员",
            }
        raw_count = self.get(collection, "Count")
        count = read_quantity(raw_count)
        if count is None:
            return {
                "status": "读取不完整",
                "Count": represent_read_value(raw_count),
                "Items": [],
                "reason": (
                    "未取得可用于索引枚举的数量；原始返回或失败保留，"
                    "未请求成员，不将其当作数量为零"
                ),
            }
        records = []
        for index in range(1, count + 1):
            member = self.call(lambda index=index: collection.Item(index))
            if type(member) is dict:
                record = {"Member": member}
            elif member is None:
                record = {
                    "Member": {
                        "status": "已读取",
                        "Value": None,
                        "ReturnMeaning": "集合成员返回Nothing",
                    },
                    "status": "读取不完整",
                    "reason": "未取得本项对象配置；不推断本项不存在",
                }
            elif not is_native_read_object(member):
                record = {
                    "Member": represent_read_value(member),
                    "status": "读取不完整",
                    "reason": "成员成功返回不是可使用对象；原值保留，未读取对象配置",
                }
            else:
                record = represent_read_value(collect(member))
                strict_json(record)
            records.append({"Index": index, **record})
        final_count = self.get(collection, "Count")
        ending = read_quantity(final_count)
        result = {
            "Count": represent_read_value(raw_count),
            "CountEnd": represent_read_value(final_count),
            "Items": records,
        }
        if ending is None:
            result.update(
                status="读取不完整",
                reason="结束数量未能用于覆盖比较；已取得成员保留",
            )
        elif ending != count:
            result.update(
                status="读取不完整",
                reason="采集期间集合数量变化；未读取后来成员，不重建范围",
            )
        else:
            result["Enumeration"] = {
                "status": "已读取",
                "reason": (
                    "固定索引范围已枚举，结束数量与初始数量一致；"
                    "不证明期间内容绝无变化"
                ),
            }
            incomplete = any(
                issue["status"] in (
                    "读取失败", "读取不完整", "暂不支持", "未输出",
                )
                for issue in snapshot_issues(records)
            )
            if incomplete:
                result.update(
                    status="读取不完整",
                    reason="集合枚举已结束，但成员配置存在缺项或表达限制；已取得内容保留",
                )
            else:
                result["status"] = "确认不存在" if count == 0 else "已读取"
        return result

    def range_expression(self, choice, action):
        native = self.call(action)
        if type(native) is dict:
            return represent_read_value(native)
        if not is_native_read_object(native):
            return {
                "status": "未输出",
                "Return": represent_read_value(native),
                "reason": "范围入口未交付可使用对象；不将Nothing或特殊返回解释为不存在",
            }
        return self.call(
            lambda: self.reader._address_scope(choice, native).expression,
        )

    def text(self, native):
        return represent_read_value(self.call(lambda: native.Text()))


def read_application_context(capture, application):
    return capture.fields(application, (
        "Version", "OperatingSystem", "Calculation", "CalculationState",
        "EnableEvents", "DisplayAlerts",
    ))


def read_workbook_context(
    reader, workbook_index, options, check_cancel, application_context,
):
    capture = ContextCapture(reader, check_cancel)
    workbook = reader.check_workbook(workbook_index)
    sections = []
    if options["workbook_environment"]:
        sections.append(("工作簿运行环境", ({
            **capture.fields(workbook, (
                "Name", "CodeName", "FileFormat", "ReadOnly", "Date1904",
                "PrecisionAsDisplayed", "ProtectStructure", "ProtectWindows",
                "HasVBProject", "VBASigned",
            )),
            "Application": application_context,
            "ApplicationScope": "所属Excel实例；不是工作簿独立设置",
        },)))
    if options["vba_references"]:
        project = reader._code_bindings[workbook_index]["project"]
        if project is None:
            overview = not_read(
                "扫描未取得可读工程；不重新连接工程或改变访问策略",
            )
        else:
            overview = capture.fields(project, ("Name", "Protection", "Mode"))
            overview["Components"] = [
                {
                    "Name": choice.name, "Type": choice.kind,
                    "DocumentWorksheet": choice.sheet_name,
                    "DisplayedCodeLines": choice.line_count,
                }
                for choice in reader._read_catalog.vba.workbooks[
                    workbook_index
                ].components
            ]
            overview["ComponentsScope"] = (
                "本次扫描的可选组件目录；行数为展示信息，不重复读取源码"
            )
            overview["References"] = capture.members(
                lambda: capture.get(project, "References"),
                lambda reference: capture.fields(reference, (
                    "Name", "Description", "GUID", "Major", "Minor",
                    "FullPath", "IsBroken",
                )),
            )
        sections.append(("VBA工程与引用", (overview,)))
    if options["workbook_dependencies"]:
        dependencies = {}
        for kind, label in ((1, "ExcelLinks"), (2, "OLELinks")):
            value = capture.call(lambda kind=kind: workbook.LinkSources(kind))
            if type(value) is dict:
                dependencies[label] = value
            elif value is None:
                dependencies[label] = {
                    "status": "确认不存在", "Count": 0,
                }
            else:
                dependencies[label] = {
                    "status": "已读取；目标正文隐藏",
                    "PythonType": type(value).__module__ + "." + type(value).__qualname__,
                    "Count": len(value) if type(value) in (tuple, list) else None,
                    "reason": (
                        "成功返回按既定敏感保护政策整字段隐藏；"
                        "非数组不猜数量，不转换为目标文字，不访问目标"
                    ),
                }

        def connection_record(native):
            record = capture.fields(
                native, ("Name", "Type", "RefreshWithRefreshAll"),
            )
            kind = record["Type"]
            field = (
                {1: "OLEDBConnection", 2: "ODBCConnection"}.get(kind)
                if type(kind) is int else None
            )
            if field:
                detail = capture.get(native, field)
                if type(detail) is dict or detail is None:
                    record[field] = detail
                else:
                    record[field] = capture.fields(detail, (
                        "BackgroundQuery", "EnableRefresh", "RefreshOnFileOpen",
                        "Refreshing", "RefreshPeriod", "CommandType",
                    ))
                    for sensitive in ("Connection", "CommandText"):
                        record[field][sensitive] = not_read(
                            "可能含凭据；不读取或公开敏感正文",
                        )
            return record

        dependencies["Connections"] = capture.members(
            lambda: capture.get(workbook, "Connections"), connection_record,
        )
        dependencies["Queries"] = capture.members(
            lambda: capture.get(workbook, "Queries"),
            lambda native: {
                "Name": capture.get(native, "Name"),
                "Formula": not_read(
                    "查询正文可能含凭据；本阶段仅取得查询清单",
                ),
                "Description": not_read(
                    "自由文字可能含敏感配置；本阶段不采集",
                ),
            },
        )
        sections.append(("外部链接与连接查询摘要", (dependencies,)))
    return {"workbook_index": workbook_index, "sections": tuple(sections)}


def read_filter_sort(reader, native, choice, scope, check_cancel):
    capture = ContextCapture(reader, check_cancel)
    result = {}
    auto_filter = capture.get(native, "AutoFilter")
    if type(auto_filter) is dict:
        result["AutoFilter"] = auto_filter
    elif auto_filter is None:
        result["AutoFilter"] = {"status": "确认不存在"}
    else:
        filter_range = capture.get(auto_filter, "Range")
        if type(filter_range) is dict:
            result["AutoFilter"] = {"Range": filter_range}
        elif filter_range is None:
            result["AutoFilter"] = {
                "status": "读取不完整",
                "reason": "AutoFilter.Range返回Nothing",
            }
        else:
            full = capture.call(
                lambda: reader._address_scope(choice, filter_range),
            )
            if type(full) is dict:
                result["AutoFilter"] = {"Range": full}
            else:
                selected = intersect_scopes(full, scope)
                if selected.rectangles:
                    def filter_record(member):
                        record = capture.fields(member, ("On",))
                        if record["On"] is True:
                            record.update(capture.fields(
                                member, ("Operator", "Criteria1"),
                            ))
                            operator = record["Operator"]
                            if type(operator) in (int, float) and operator == 0:
                                record["Criteria2"] = not_read(
                                    "Operator=0；不请求第二条件",
                                )
                            elif type(operator) in (int, float) and operator != 0:
                                record["Criteria2"] = capture.get(
                                    member, "Criteria2",
                                )
                            else:
                                record["Criteria2"] = not_read(
                                    "未取得可解释的Operator",
                                )
                            if (
                                type(operator) not in (int, float)
                                or operator not in (0, 1, 2, 7)
                            ):
                                record["ConfigurationLimit"] = {
                                    "status": "暂不支持",
                                    "reason": (
                                        "特殊筛选仅保留已取得条件；"
                                        "颜色、图标等附加配置未采集"
                                    ),
                                }
                        return record
                    result["AutoFilter"] = {
                        "Range": full.expression,
                        "Selected": selected.expression,
                        "Filters": capture.members(
                            lambda: capture.get(auto_filter, "Filters"),
                            filter_record,
                        ),
                    }
                else:
                    result["AutoFilter"] = {
                        "status": "未选择",
                        "reason": "筛选范围与选区不相交；未读取条件正文",
                    }

    sort = capture.get(native, "Sort")
    if type(sort) is dict or sort is None:
        result["Sort"] = sort
        return result

    def sort_field(member):
        key = capture.get(member, "Key")
        if type(key) is dict:
            return {"Key": key}
        if key is None:
            return {
                "Key": None, "status": "读取不完整",
                "reason": "排序字段没有取得Key",
            }
        full = capture.call(lambda: reader._address_scope(choice, key))
        if type(full) is dict:
            return {"Key": full}
        selected = intersect_scopes(full, scope)
        if not selected.rectangles:
            return {
                "Key": full.expression, "status": "未选择",
                "reason": "排序Key与选区不相交，未读取字段配置",
            }
        record = {
            "Key": full.expression, "Selected": selected.expression,
            **capture.fields(
                member, ("SortOn", "Order", "CustomOrder", "DataOption"),
            ),
        }
        if record["SortOn"] != 0:
            record["ConfigurationLimit"] = {
                "status": "暂不支持",
                "reason": "非普通值排序；颜色或图标附加配置未采集",
            }
        return record

    fields = capture.members(
        lambda: capture.get(sort, "SortFields"), sort_field,
    )
    result["Sort"] = {"SortFields": fields}
    if type(fields.get("Count")) in (int, float) and fields["Count"] > 0:
        result["Sort"].update(capture.fields(
            sort, ("Header", "MatchCase", "Orientation", "SortMethod"),
        ))
    return result


def read_sheet_context(reader, sheet, choice, scope, options, check_cancel, *, obtained):
    capture = ContextCapture(reader, check_cancel)
    sections = obtained
    if options["sheet_structure"]:
        record = capture.fields(sheet, (
            "Index", "ProtectContents", "ProtectDrawingObjects",
            "ProtectScenarios", "ProtectionMode", "EnableSelection",
            "AutoFilterMode", "FilterMode",
        ))
        protection = capture.get(sheet, "Protection")
        record["Protection"] = (
            protection if type(protection) is dict or protection is None
            else capture.fields(protection, (
                "AllowFiltering", "AllowSorting", "AllowInsertingRows",
                "AllowDeletingRows", "AllowFormattingCells",
                "AllowUsingPivotTables",
            ))
        )
        sections.append(("工作表运行结构", (record,)))
    if options["sheet_filters"]:
        sections.append(("普通区域筛选排序", (
            read_filter_sort(reader, sheet, choice, scope, check_cancel),
        )))
    if options["sheet_annotations"]:
        for collection_name, title in (
            ("Comments", "传统备注"), ("CommentsThreaded", "线程批注"),
        ):
            def annotation(native, threaded=collection_name == "CommentsThreaded"):
                parent = capture.get(native, "Parent")
                if type(parent) is dict:
                    return {
                        "Position": parent,
                        "Text": not_read("位置未取得，不能确认属于选区"),
                    }
                if parent is None:
                    return {
                        "status": "读取不完整",
                        "reason": "批注Parent返回Nothing；正文未读取",
                    }
                full = capture.call(
                    lambda: reader._address_scope(choice, parent),
                )
                if type(full) is dict:
                    return {"Position": full}
                if not intersect_scopes(full, scope).rectangles:
                    return {"status": "未选择"}
                record = {
                    "Position": full.expression, "Text": capture.text(native),
                }
                if threaded:
                    record["Replies"] = capture.members(
                        lambda: capture.get(native, "Replies"),
                        lambda reply: {"Text": capture.text(reply)},
                    )
                return record
            records = capture.members(
                lambda collection_name=collection_name:
                capture.get(sheet, collection_name),
                annotation,
            )
            records["Items"] = [
                item for item in records["Items"]
                if item.get("status") != "未选择"
            ]
            records["Scope"] = (
                "正文仅限选区；Count为原集合数量，Items为保留项；"
                "作者及个人资料未采集"
            )
            sections.append((title, (records,)))
    if options["sheet_links"]:
        def hyperlink(native):
            kind = capture.get(native, "Type")
            if kind != 0:
                return {
                    "Type": kind,
                    **not_read(
                        "本阶段仅采集选区内单元格超链接；形状链接未接入",
                    ),
                }
            anchor = capture.get(native, "Range")
            if type(anchor) is dict:
                return {"Type": kind, "Range": anchor}
            if anchor is None:
                return {
                    "Type": kind, "status": "读取不完整",
                    "reason": "超链接Range返回Nothing",
                }
            full = capture.call(lambda: reader._address_scope(choice, anchor))
            if type(full) is dict:
                return {"Type": kind, "Range": full}
            if not intersect_scopes(full, scope).rectangles:
                return {"status": "未选择"}
            address = capture.get(native, "Address")
            if type(address) is str and address:
                address = {
                    "status": "已读取；目标隐藏",
                    "reason": "完整外部URL或路径可能含敏感信息；不访问目标",
                    "Characters": len(address),
                }
                sub_address = not_read(
                    "外部目标的SubAddress也可能敏感；本阶段不读取",
                )
            elif address == "":
                sub_address = capture.get(native, "SubAddress")
            else:
                sub_address = not_read(
                    "未确认内部链接；不读取可能敏感的SubAddress",
                )
            return {
                "Type": kind, "Range": full.expression,
                "TextToDisplay": capture.get(native, "TextToDisplay"),
                "Address": address, "SubAddress": sub_address,
            }
        links = capture.members(
            lambda: capture.get(sheet, "Hyperlinks"), hyperlink,
        )
        links["Items"] = [
            item for item in links["Items"]
            if item.get("status") != "未选择"
        ]
        links["Scope"] = (
            "单元格链接仅限选区；形状链接明确未读取；"
            "内部目标保留表达式，不求值或访问目标"
        )
        sections.append(("单元格超链接", (links,)))
    if options["sheet_sources"]:
        def query_table(native):
            record = capture.fields(native, (
                "Name", "BackgroundQuery", "EnableRefresh",
                "RefreshOnFileOpen", "Refreshing",
            ))
            for field in ("Destination", "ResultRange"):
                record[field] = capture.range_expression(
                    choice, lambda field=field: capture.get(native, field),
                )
            connection = capture.get(native, "WorkbookConnection")
            record["WorkbookConnection"] = (
                connection if type(connection) is dict or connection is None
                else capture.fields(connection, ("Name", "Type"))
            )
            for field in ("Connection", "CommandText"):
                record[field] = not_read(
                    "可能含凭据；本阶段不读取敏感正文",
                )
            return record
        sections.append(("工作表查询输出摘要", (
            capture.members(
                lambda: capture.get(sheet, "QueryTables"), query_table,
            ),
        )))
    return represent_read_value(tuple(sections))


def snapshot_issues(value, path=""):
    """仅消费快照状态，派生统一缺项清单；不读Excel或异常正文。"""
    if type(value) is dict:
        status = value.get("status")
        if status in (
            "读取失败", "读取不完整", "暂不支持", "未读取",
            "未输出", "解读未确定",
            "已读取；目标隐藏", "已读取；目标正文隐藏",
        ):
            yield {
                "Location": path,
                **{
                    key: member for key, member in value.items()
                    if type(member) not in (tuple, list, dict)
                },
            }
        for field, member in value.items():
            if type(member) in (dict, tuple, list):
                # 原始调用状态不改写；只给已确认的主题查询补独立结论。
                # 同一错误码在其他字段或未知颜色模式下不获得正常资格。
                for issue in snapshot_issues(member, path + "/" + str(field)):
                    mode = value.get("ColorMode")
                    if (
                        field == "ThemeColor"
                        and type(mode) is dict
                        and mode.get("mode") in ("非主题颜色", "自动颜色")
                        and issue.get("Location") == path + "/ThemeColor"
                        and issue.get("status") == "读取失败"
                        and issue.get("error_type") == "com_error"
                        and issue.get("HRESULT") == -2147352567
                        and issue.get("SCODE") == -2147024809
                    ):
                        issue = {
                            **issue,
                            "ConclusionCategory": "正常反馈",
                            "Conclusion": (
                                "非主题颜色，无主题编号；主题查询得到预期反馈，"
                                "不是程序读取故障。其他属性是否完整分别判断。"
                                if mode["mode"] == "非主题颜色" else
                                "自动颜色，无可用主题编号；主题查询得到预期反馈，"
                                "不是程序读取故障。其他属性是否完整分别判断。"
                            ),
                            "ConclusionBasis": mode["basis"],
                        }
                    if (
                        type(member) is dict
                        and (
                            member.get("status") == "未读取"
                            or (
                                field == "Presence"
                                and member.get("status") == "解读未确定"
                            )
                        )
                        and issue.get("Location") == path + "/" + str(field)
                    ):
                        prerequisites = {
                            "Configuration": ("Type", "LineStyle"),
                            "Presence": ("Type",),
                            "Criteria2": ("Operator",),
                            "Value": ("Type",),
                            "Text": ("Position",),
                            "List": ("ListCount", "RowSource"),
                            "Selected": ("ListCount",),
                            "SubAddress": ("Address",),
                        }.get(field, ())
                        for prerequisite in prerequisites:
                            if prerequisite not in value:
                                continue
                            returned = value[prerequisite]
                            unavailable = (
                                returned is None
                                or type(returned) is dict
                                and returned.get("status") in (
                                    "读取失败", "读取不完整", "未输出",
                                    "解读未确定", "暂不支持", "未读取",
                                )
                            )
                            if unavailable:
                                issue = {
                                    **issue,
                                    "ConclusionDependency": (
                                        path + "/" + prerequisite
                                    ),
                                    "ConclusionCategory": "待确认",
                                    "Conclusion": (
                                        "前置字段未取得，关联字段未读或判断未完成；"
                                        "不是主动策略省略，"
                                        "也不表示另一次独立调用失败。"
                                    ),
                                    "ConclusionBasis": (
                                        "同一原始记录的前置字段"
                                        + prerequisite + "未取得；"
                                        "关联字段原位状态为"
                                        + member["status"]
                                    ),
                                }
                                break
                    yield issue
    elif type(value) in (tuple, list):
        for index, member in enumerate(value, 1):
            yield from snapshot_issues(member, path + "/" + str(index))