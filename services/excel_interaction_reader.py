# -*- coding: utf-8 -*-

"""工作表交互对象的原始清单、集合覆盖和分类功能读取。

集合或成员入口COM失败保留覆盖缺项及已取得记录；
原生身份获取失败、取消和程序缺陷继续自然传播。
标题、直接列表、来源引用、绑定和当前状态分别记录。
不重试、不访问Designer、OLE实体或绑定目标正文。
"""

import math

from core.excel_sheet_export import strict_json
from core.excel_read_values import read_quantity, represent_read_value


MSO_GROUP = 6
MSO_FORM_CONTROL = 8
MSO_COMMENT = 4
MSO_OLE_CONTROL = 12
SHAPE_FIELDS = ("Name", "Type", "Left", "Top", "Width", "Height", "Visible")
INTERACTION_SHAPE_TYPES = frozenset((1, 2, 5, 6, 8, 17))
# 表单标题另按FormControlType判断，不以Shape.Type=8统一读取文字。
TEXT_SHAPE_TYPES = frozenset((1, 2, 5, 17))
FORM_CAPTION_TYPES = frozenset((0, 1, 3, 4, 5, 7))
EXCEL_SINGLE_SELECTION = -4142

DISPATCH_METHOD = 1
DISPATCH_PROPERTYGET = 2
LIST_DISPID = 861
INCREMENT_DISPIDS = {"SmallChange": 844, "LargeChange": 845}

FORM_FIELDS = {
    0: ("Enabled",),
    1: ("Enabled", "LinkedCell", "Value"),
    2: (
        "Enabled", "LinkedCell", "ListFillRange",
        "ListCount", "ListIndex", "Value", "DropDownLines",
    ),
    # 单选专属字段在MultiSelect取得后追加，不先调用再解释失败。
    6: ("Enabled", "ListFillRange", "ListCount", "MultiSelect"),
    7: ("Enabled", "LinkedCell", "Value"),
    8: (
        "Enabled", "LinkedCell", "Value", "Min", "Max",
        "SmallChange", "LargeChange",
    ),
    9: ("Enabled", "LinkedCell", "Value", "Min", "Max", "SmallChange"),
}
FORM_LABELS = {
    0: "按钮", 1: "复选框", 2: "下拉框",
    6: "列表框", 7: "单选按钮", 8: "滚动条", 9: "微调按钮",
}


def _quantity(raw, description):
    """只派生循环数量；业务字段仍保存原生类型和值。"""
    if type(raw) is int and raw >= 0:
        return raw
    if (
        type(raw) is float and math.isfinite(raw)
        and raw >= 0 and raw.is_integer()
    ):
        return int(raw)
    raise ValueError(description + "不是明确有限非负整数值")


def collection_count(collection):
    return _quantity(collection.Count, "交互对象集合数量")



def read_sheet_interaction(
    reader, sheet, choice, check_cancel, *, obtained, coverage,
):
    """原生形状关系与功能字段；集合覆盖不伪装成形状对象。"""
    # 延迟导入避免上下文采集与形状入口的模块循环。
    from core.excel_read_values import is_native_read_object
    from services.excel_context_reader import ContextCapture, snapshot_issues

    capture = ContextCapture(reader, check_cancel)
    records = obtained
    identities = []

    def field(record, label, action, target, key):
        if getattr(reader, "report", None) is not None:
            reader._progress("交互字段：" + record["id"] + "/" + label)
        raw = capture.call(action)
        represented = represent_read_value(raw)
        target[key] = represented
        status = (
            represented.get("status")
            if type(represented) is dict else None
        )
        record["FieldStatus"][label] = (
            dict(represented)
            if status in ("读取失败", "读取不完整", "暂不支持", "未输出") else
            {"status": "已读取"}
        )
        return raw

    def unread(record, label, reason):
        record["FieldStatus"][label] = {
            "status": "未读取", "reason": reason,
        }

    def visit(action, parent=None):
        collection = capture.call(action)
        collection_record = {
            "Owner": parent,
            "Collection": "Worksheet.Shapes" if parent is None else "GroupItems",
            "Items": [],
        }
        coverage.append(collection_record)
        if not is_native_read_object(collection):
            collection_record.update(
                status="读取不完整",
                Access=represent_read_value(collection),
                reason="集合入口未取得可使用对象；不能确认对象不存在",
            )
            return
        raw_count = capture.get(collection, "Count")
        collection_record["Count"] = represent_read_value(raw_count)
        count = read_quantity(raw_count)
        if count is None:
            collection_record.update(
                status="读取不完整",
                reason="原数量未能用于索引枚举；原返回保留，未猜数量",
            )
            return
        for number in range(1, count + 1):
            check_cancel()
            native = capture.call(lambda number=number: collection.Item(number))
            membership = {"Index": number}
            collection_record["Items"].append(membership)
            if not is_native_read_object(native):
                membership.update(
                    status="读取不完整", Access=represent_read_value(native),
                    reason="成员入口未取得可使用对象；其他成员继续",
                )
                continue
            identifier = reader._identity(native)
            previous = next(
                (index for index, known in enumerate(identities) if identifier == known),
                None,
            )
            if previous is not None:
                record = records[previous]
                membership["Object"] = record["id"]
                record.setdefault("AdditionalMemberships", []).append({
                    "Parent": parent,
                    "Collection": collection_record["Collection"],
                    "Index": number,
                    "Evidence": "native_collection_member_and_session_IUnknown",
                })
                continue
            identities.append(identifier)
            record = {
                "id": "I" + str(len(records) + 1),
                "parent": parent,
                "membership": collection_record["Collection"],
                "properties": {},
                "FieldStatus": {},
                "details_status": "暂不支持",
                "details_reason": "本类型未确定或未覆盖；不读取实体或未知功能",
            }
            records.append(record)
            membership["Object"] = record["id"]
            for name in SHAPE_FIELDS:
                field(
                    record, name, lambda name=name: capture.get(native, name),
                    record["properties"], name,
                )
            kind = record["properties"].get("Type")
            if type(kind) is not int:
                unread(record, "FunctionConfiguration", "原Shape.Type未能用于接口分派")
                continue
            if kind == MSO_COMMENT:
                record["details_status"] = "已读取外层；正文归备注章节"
                record["details_reason"] = "备注形状不是宏入口；备注正文及位置由独立备注采集"
                continue
            if kind == MSO_OLE_CONTROL:
                for anchor in ("TopLeftCell", "BottomRightCell"):
                    field(
                        record, anchor,
                        lambda anchor=anchor: capture.range_expression(
                            choice, lambda: capture.get(native, anchor),
                        ),
                        record["properties"], anchor,
                    )
                name = record["properties"].get("Name")
                if type(name) is str and name:
                    outer = capture.call(lambda: sheet.OLEObjects(name))
                    if is_native_read_object(outer):
                        record["OLEOuter"] = capture.fields(outer, (
                            "progID", "OLEType", "LinkedCell", "ListFillRange",
                            "PrintObject", "Placement",
                        ))
                    else:
                        record["OLEOuter"] = {
                            "status": "读取不完整",
                            "Return": represent_read_value(outer),
                            "reason": "外层入口未取得；不请求Object或未知默认成员",
                        }
                else:
                    record["OLEOuter"] = {
                        "status": "未读取",
                        "reason": "形状名称未取得；不猜OLE对象索引",
                    }
                record["details_status"] = "已读取外层；实体未读取"
                record["details_reason"] = "不请求OLEObject.Object，不激活控件实体"
                record["FieldStatus"]["OLEOuter"] = {
                    "status": "读取不完整" if any(
                        issue["status"] in (
                            "读取失败", "读取不完整", "未输出", "暂不支持",
                        )
                        for issue in snapshot_issues(record["OLEOuter"])
                    ) else "已读取",
                    "Meaning": "仅外层配置；子字段原值和缺项见OLEOuter",
                }
                unread(record, "OLEEntity", "不加载ActiveX实体")
                continue
            if kind not in INTERACTION_SHAPE_TYPES:
                continue
            record["details_status"] = "已读取支持范围"
            record.pop("details_reason")
            form_kind = None
            if kind == MSO_FORM_CONTROL:
                raw_type = field(
                    record, "FormControlType",
                    lambda: capture.get(native, "FormControlType"),
                    record, "FormControlType",
                )
                if type(raw_type) is int:
                    form_kind = raw_type
            field(
                record, "OnAction", lambda: capture.get(native, "OnAction"),
                record["properties"], "OnAction",
            )
            for anchor in ("TopLeftCell", "BottomRightCell"):
                field(
                    record, anchor,
                    lambda anchor=anchor: capture.range_expression(
                        choice, lambda: capture.get(native, anchor),
                    ),
                    record["properties"], anchor,
                )
            if (
                kind in TEXT_SHAPE_TYPES
                or kind == MSO_FORM_CONTROL and form_kind in FORM_CAPTION_TYPES
            ):
                field(
                    record, "Text",
                    lambda: native.TextFrame.Characters().Text,
                    record["properties"], "Text",
                )
            elif kind == MSO_FORM_CONTROL:
                unread(record, "Text", "本表单类型不统一请求标题；未读不等于没有文字")
            if kind == MSO_FORM_CONTROL:
                if form_kind not in FORM_FIELDS:
                    record["details_status"] = "暂不支持"
                    record["details_reason"] = "原表单子类型未确定或功能未覆盖，已有字段保留"
                else:
                    record["FormControlLabel"] = FORM_LABELS[form_kind]
                    control = capture.get(native, "ControlFormat")
                    if not is_native_read_object(control):
                        represented = represent_read_value(control)
                        record["ControlFormatReturn"] = represented
                        record["FieldStatus"]["ControlFormat"] = (
                            dict(represented)
                            if type(represented) is dict
                            and represented.get("status") in (
                                "读取失败", "暂不支持", "未输出",
                            ) else {
                                "status": "已读取",
                                "Meaning": "入口成功返回；原值保留，但不是可使用的功能接口",
                            }
                        )
                        unread(record, "ControlFormat.Fields", "未取得可使用的ControlFormat")
                    else:
                        record["FieldStatus"]["ControlFormat"] = {
                            "status": "已读取",
                            "Meaning": "已取得功能接口，不表示其全部子属性均已读取",
                        }
                        fields = {}
                        record["ControlFormat"] = fields

                        def control_field(name):
                            return field(
                                record, "ControlFormat." + name,
                                lambda: control._oleobj_.Invoke(
                                    INCREMENT_DISPIDS[name], 0,
                                    DISPATCH_PROPERTYGET, True,
                                ) if name in INCREMENT_DISPIDS else capture.get(control, name),
                                fields, name,
                            )

                        for name in FORM_FIELDS[form_kind]:
                            control_field(name)
                        if form_kind == 6:
                            mode = fields.get("MultiSelect")
                            for name in ("LinkedCell", "ListIndex", "Value"):
                                if type(mode) in (int, float) and mode == EXCEL_SINGLE_SELECTION:
                                    control_field(name)
                                else:
                                    unread(record, "ControlFormat." + name, "未确认单选模式；不猜Value语义")
                        if form_kind in (2, 6):
                            count_before = fields.get("ListCount")
                            size = read_quantity(count_before)
                            if size is None:
                                unread(record, "ControlFormat.List", "数量未能用于索引；不猜数量或调用List")
                            elif size == 0:
                                fields["List"] = ()
                                record["FieldStatus"]["ControlFormat.List"] = {
                                    "status": "确认不存在",
                                    "reason": "原生ListCount明确为0",
                                }
                            elif type(fields.get("ListFillRange")) is str and fields["ListFillRange"]:
                                unread(record, "ControlFormat.List", "非空来源表达式已保留；不重复读取区域填充正文")
                            else:
                                items = []
                                for index in range(1, size + 1):
                                    raw = capture.call(lambda index=index: control._oleobj_.Invoke(
                                        LIST_DISPID, 0, DISPATCH_PROPERTYGET, True, index,
                                    ))
                                    if type(raw) is dict and raw.get("status") == "读取失败":
                                        record["FieldStatus"]["ControlFormat.List"] = {
                                            **raw,
                                            "obtained_count": len(items),
                                            "failed_index": index,
                                            "expected_count": size,
                                            "reason": "列表调用中止；已取得前缀保留，后续项未读取",
                                        }
                                        break
                                    items.append(represent_read_value(raw))
                                else:
                                    record["FieldStatus"]["ControlFormat.List"] = {"status": "已读取"}
                                if items:
                                    fields["List"] = tuple(items)
                            if form_kind == 6:
                                if size is None:
                                    unread(
                                        record, "ControlFormat.Selected",
                                        "列表数量未能用于索引；不猜选择范围",
                                    )
                                elif size == 0:
                                    fields["Selected"] = ()
                                    record["FieldStatus"]["ControlFormat.Selected"] = {
                                        "status": "确认不存在",
                                        "reason": "ListCount明确为0；没有可选项目",
                                    }
                                else:
                                    name = record["properties"].get("Name")
                                    if type(name) is not str or not name:
                                        unread(
                                            record, "ControlFormat.Selected",
                                            "未取得列表框名称；不猜外层对象索引",
                                        )
                                    else:
                                        outer = capture.call(
                                            lambda: sheet.ListBoxes().Item(name)
                                        )
                                        if not is_native_read_object(outer):
                                            field(
                                                record, "ControlFormat.Selected",
                                                lambda: {
                                                    "status": "读取不完整",
                                                    "Return": represent_read_value(outer),
                                                    "reason": "列表框外层未取得；未读取逐项选择",
                                                },
                                                fields, "SelectionCoverage",
                                            )
                                        else:
                                            dispatch_id = capture.call(
                                                lambda: outer._oleobj_.GetIDsOfNames(
                                                    "Selected"
                                                )
                                            )
                                            if type(dispatch_id) is not int:
                                                field(
                                                    record, "ControlFormat.Selected",
                                                    lambda: {
                                                        "status": "读取不完整",
                                                        "Return": represent_read_value(dispatch_id),
                                                        "reason": "Selected成员编号未取得；未请求项目",
                                                    },
                                                    fields, "SelectionCoverage",
                                                )
                                            else:
                                                selections = []
                                                fields["Selected"] = selections
                                                for index in range(1, size + 1):
                                                    item = {"Index": index}
                                                    selections.append(item)
                                                    field(
                                                        record,
                                                        "ControlFormat.Selected."
                                                        + str(index),
                                                        lambda index=index: outer._oleobj_.Invoke(
                                                            dispatch_id, 0,
                                                            DISPATCH_PROPERTYGET,
                                                            True, index,
                                                        ),
                                                        item, "Value",
                                                    )
                                                selection_incomplete = any(
                                                    issue["status"] in (
                                                        "读取失败", "读取不完整",
                                                        "未输出", "暂不支持",
                                                    )
                                                    for issue in snapshot_issues(selections)
                                                )
                                                field(
                                                    record, "ControlFormat.Selected",
                                                    lambda: {
                                                        "status": (
                                                            "读取不完整"
                                                            if selection_incomplete
                                                            else "已读取"
                                                        ),
                                                        "IndexBase": 1,
                                                        "ExpectedItems": size,
                                                        "Source": "Worksheet.ListBoxes.Selected",
                                                        "Meaning": (
                                                            "原生逐项选择状态；每项一次，"
                                                            "不改变选择，不用ListIndex代替多选结果"
                                                        ),
                                                    },
                                                    fields, "SelectionCoverage",
                                                )
                            if size is not None:
                                ending = control_field("ListCount")
                                fields["ListCountEnd"] = fields["ListCount"]
                                fields["ListCount"] = count_before
                                # 本次结束调用与开始调用分别记录，不覆盖开始事实。
                                record["FieldStatus"]["ControlFormat.ListCount.end"] = (
                                    record["FieldStatus"].pop("ControlFormat.ListCount")
                                )
                                record["FieldStatus"]["ControlFormat.ListCount"] = {"status": "已读取"}
                                if read_quantity(ending) != size:
                                    record["FieldStatus"]["ControlFormat.ListCoverage"] = {
                                        "status": "读取不完整",
                                        "reason": "结束数量不能确认初始索引范围；原值及已有内容保留",
                                    }
            if kind == MSO_GROUP:
                visit(lambda: capture.get(native, "GroupItems"), record["id"])
            if any(
                issue["status"] in ("读取失败", "读取不完整", "未输出")
                for issue in snapshot_issues({
                    "FieldStatus": record["FieldStatus"],
                    "Properties": record["properties"],
                    "ControlFormat": record.get("ControlFormat", {}),
                })
            ):
                record["details_status"] = "部分读取；存在字段、表达或覆盖缺项"
        raw_end = capture.get(collection, "Count")
        collection_record["CountEnd"] = represent_read_value(raw_end)
        if read_quantity(raw_end) != count:
            collection_record.update(
                status="读取不完整",
                reason="结束数量不能确认初始索引范围；已取得成员保留，不补读",
            )
        elif any(
            issue["status"] in ("读取失败", "读取不完整", "未输出")
            for issue in snapshot_issues(collection_record["Items"])
        ):
            collection_record["status"] = "读取不完整"
        else:
            collection_record["status"] = "确认不存在" if count == 0 else "已读取"
            collection_record["EnumerationMeaning"] = (
                "初始固定索引范围已枚举；端点数量一致不证明期间内容绝无变化"
            )

    visit(lambda: capture.get(sheet, "Shapes"))
    check_cancel()
    return tuple(records)
