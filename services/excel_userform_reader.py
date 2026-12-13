# -*- coding: utf-8 -*-

"""固定UserForm的设计信息；不运行窗体、不修改属性或保存工作簿。

Designer允许加载；Saved变化仅记录，不提供内容未变保证。
原生引用只在当前采集调用内持有，返回普通快照。
"""

from core.excel_read_values import (
    is_native_read_object, read_quantity, represent_read_value,
)
from core.excel_sheet_export import strict_json
from services.excel_context_reader import ContextCapture, not_read, snapshot_issues



CONTROL_TYPES = {
    "IMdcText": "TextBox",
    "IMdcCombo": "ComboBox",
    "IMdcList": "ListBox",
    "IMdcCheckBox": "CheckBox",
    "IMdcOptionButton": "OptionButton",
    "ICommandButton": "CommandButton",
    "ILabelControl": "Label",
    "IOptionFrame": "Frame",
    "IMultiPage": "MultiPage",
    "IPage": "Page",
    "Page": "Page",
    "IImage": "Image",
    "IMdcToggleButton": "ToggleButton",
    "ISpinbutton": "SpinButton",
    "IScrollbar": "ScrollBar",
    "ITabStrip": "TabStrip",
    "_UserForm": "UserForm",
}
COMMON_FIELDS = (
    "Name", "Left", "Top", "Width", "Height", "Visible", "Enabled",
    "TabIndex", "TabStop", "ControlTipText", "Tag",
)
HOST_FIELDS = (
    "Caption", "Left", "Top", "Width", "Height", "Enabled", "Tag",
    "StartUpPosition", "ShowModal", "InsideHeight", "InsideWidth",
    "Cycle", "ScrollBars", "ScrollHeight", "ScrollWidth",
)
CONTROL_FIELDS = {
    "TextBox": (
        "Locked", "MultiLine", "MaxLength", "EnterKeyBehavior",
        "ControlSource", "TextAlign",
    ),
    "ComboBox": (
        "Value", "Locked", "RowSource", "ControlSource", "BoundColumn",
        "ColumnCount", "ColumnWidths", "ListCount", "ListIndex",
        "Style", "MatchRequired", "ListRows",
    ),
    "ListBox": (
        "Locked", "RowSource", "ControlSource", "BoundColumn",
        "ColumnCount", "ColumnWidths", "ListCount", "MultiSelect",
    ),
    "CommandButton": ("Caption", "Default", "Cancel", "TakeFocusOnClick"),
    "Label": ("Caption", "WordWrap", "AutoSize"),
    "CheckBox": ("Caption", "Value", "TripleState", "ControlSource"),
    "OptionButton": ("Caption", "Value", "GroupName", "ControlSource"),
    "ToggleButton": ("Caption", "Value", "TripleState", "ControlSource"),
    "Frame": ("Caption", "ScrollBars", "ScrollHeight", "ScrollWidth"),
    "MultiPage": ("Value", "Style", "TabOrientation"),
    "Page": ("Name", "Caption", "Index", "Enabled", "Visible"),
    "SpinButton": ("Value", "Min", "Max", "SmallChange", "Orientation"),
    "ScrollBar": ("Value", "Min", "Max", "SmallChange", "LargeChange"),
    "Image": ("PictureSizeMode",),
    "TabStrip": ("Value", "Style", "TabOrientation"),
}


def read_userform_design(reader, component, choice, workbook, check_cancel):
    capture = ContextCapture(reader, check_cancel)
    report = getattr(reader, "report", None)
    result = {
        "Component": choice.name,
        "ComponentType": choice.kind,
        "Scope": "当前设计对象配置；不是运行窗体后的状态或无损恢复材料",
        "GeometryUnit": "MSForms点；控件位置相对于其实际父容器",
        "Resources": not_read("未提取图片、字体对象及其他二进制资源"),
        "Runtime": not_read("不运行窗体或宏；不生成运行时控件或代码填充列表"),
        "Objects": [],
        "Collections": [],
    }

    def scalar(native, field):
        return represent_read_value(capture.get(native, field))

    def type_name(native):
        return represent_read_value(capture.call(
            lambda: native._oleobj_.GetTypeInfo().GetDocumentation(-1)[0],
        ))

    def saved():
        return scalar(workbook, "Saved")

    before = saved()
    result["SavedBeforeDesigner"] = before
    if report is not None:
        report("UserForm设计读取：" + choice.name + "；开始访问Designer")
    designer = capture.get(component, "Designer")
    after = saved()
    result["SavedAfterDesigner"] = after
    result["SavedObservationMeaning"] = (
        "仅记录调用区间端点；标记相同不是内容未变证明，"
        "标记变化不证明Designer是唯一原因；不回写Saved"
    )
    result["Designer"] = (
        {"status": "已读取"} if is_native_read_object(designer) else
        {
            "status": "读取不完整",
            "Return": represent_read_value(designer),
            "reason": "Designer入口未交付可使用对象；原返回保留，不推断窗体不存在",
        }
    )

    properties = capture.get(component, "Properties")
    if not is_native_read_object(properties):
        result["HostProperties"] = {
            "status": "读取不完整",
            "Return": represent_read_value(properties),
            "reason": "宿主Properties未交付可使用对象；原返回保留，不统一解释为Nothing",
        }
    else:
        host = {}
        for field in HOST_FIELDS:
            prop = capture.call(lambda field=field: properties.Item(field))
            host[field] = (
                prop if type(prop) is dict else
                {"status": "读取不完整", "reason": "宿主属性返回Nothing"}
                if prop is None else scalar(prop, "Value")
            )
        result["HostProperties"] = host

    identities = []
    native_objects = []
    parents = {}
    parent_identities = []
    component_identity = reader._identity(component)
    designer_identity = (
        reader._identity(designer) if is_native_read_object(designer) else None
    )
    pending = []
    expanded = set()

    def object_number(native):
        check_cancel()
        identifier = reader._identity(native)
        for number, original in enumerate(identities):
            if identifier == original:
                return number, False
        identities.append(identifier)
        native_objects.append(native)
        return len(identities) - 1, True

    def collect_object(native, *, root=False, page=False):
        number, fresh = object_number(native)
        if not fresh:
            return "F" + str(number)
        raw_type = type_name(native)
        kind = "UserForm" if root else "Page" if page else (
            CONTROL_TYPES.get(raw_type, "未知控件")
            if type(raw_type) is str else "未知控件"
        )
        record = {
            "id": "F" + str(number),
            "RawType": raw_type,
            "ControlType": kind,
            "Properties": {},
        }
        result["Objects"].append(record)
        if root:
            record["Name"] = choice.name
            record["NameSource"] = "所选VBComponent元信息；未重复读取Designer.Name"
            record["Parent"] = not_read(
                "设计器根不读取Parent；模型无上级编号不表示原生返回Nothing",
            )
        else:
            parent = capture.get(native, "Parent")
            if type(parent) is dict:
                parents[number] = parent
            elif parent is None:
                parents[number] = {
                    "status": "已读取",
                    "Value": None,
                    "ReturnMeaning": "控件Parent调用返回Nothing；不推断对象不存在",
                }
            elif not is_native_read_object(parent):
                parents[number] = {
                    "status": "未输出",
                    "Return": represent_read_value(parent),
                    "reason": "Parent成功返回不是可比较对象；原返回保留，不猜归属",
                }
            else:
                parent_identity = reader._identity(parent)
                parents[number] = parent_identity
                parent_number = next(
                    (index for index, original in enumerate(parent_identities)
                     if original == parent_identity),
                    None,
                )
                if parent_number is None:
                    parent_number = len(parent_identities)
                    parent_identities.append(parent_identity)
                record["ParentObservation"] = {
                    "ObservationId": "P" + str(parent_number + 1),
                    "RawType": type_name(parent),
                    "Name": scalar(parent, "Name"),
                    "MatchesDesigner": parent_identity == designer_identity,
                    "MatchesVBComponent": parent_identity == component_identity,
                    "Meaning": (
                        "实际Parent返回及同次身份比较；"
                        "名称不用于推断归属，观察编号不是设计对象编号"
                    ),
                }
            fields = (
                CONTROL_FIELDS["Page"] if kind == "Page" else
                ("Name",) if kind == "未知控件" else
                tuple(dict.fromkeys((
                    *(field for field in COMMON_FIELDS
                      if kind != "Image" or field not in ("TabIndex", "TabStop")),
                    *CONTROL_FIELDS.get(kind, ()),
                )))
            )
            record["Properties"] = {
                field: scalar(native, field) for field in fields
            }
            if kind == "TextBox":
                password_char = scalar(native, "PasswordChar")
                if type(password_char) is str:
                    record["Properties"]["PasswordInput"] = bool(password_char)
                else:
                    record["Properties"]["PasswordInput"] = password_char
                record["Properties"]["Value"] = (
                    scalar(native, "Value") if password_char == "" else
                    not_read("密码输入或密码配置未确认；不读取输入值")
                )
            if kind in ("ComboBox", "ListBox"):
                configuration = record["Properties"]
                raw_count = configuration.get("ListCount")
                count = read_quantity(raw_count)
                source = configuration.get("RowSource")
                if count is None:
                    configuration["List"] = not_read(
                        "列表数量未能用于索引；原返回保留，不猜数量",
                    )
                elif count == 0:
                    configuration["List"] = ()
                    configuration["ListCoverage"] = {
                        "status": "确认不存在",
                        "reason": "ListCount明确为0；未请求List",
                    }
                elif type(source) is not str:
                    configuration["List"] = not_read(
                        "RowSource未明确取得；不扩大来源正文读取范围",
                    )
                elif source:
                    configuration["List"] = not_read(
                        "非空RowSource表达式已保留；不重复读取来源正文",
                    )
                else:
                    raw_list = capture.call(
                        lambda: native._oleobj_.Invoke(
                            native._oleobj_.GetIDsOfNames("List"), 0, 2, True,
                        ),
                    )
                    configuration["List"] = represent_read_value(raw_list)
                    complete_array = (
                        type(raw_list) in (tuple, list)
                        and len(raw_list) == count
                        and all(type(row) in (tuple, list) for row in raw_list)
                    )
                    configuration["ListCoverage"] = {
                        "status": "已读取" if complete_array else "读取不完整",
                        "ExpectedRows": count,
                        "IndexBase": 0,
                        "Meaning": (
                            "保存本次List属性的完整返回；不补默认值或重读；"
                            "ColumnCount为显示配置，不据此裁剪底层列表数组"
                        ),
                    }

                if kind == "ListBox":
                    mode = configuration.get("MultiSelect")
                    if type(mode) in (int, float) and mode == 0:
                        configuration["Value"] = scalar(native, "Value")
                        configuration["ListIndex"] = scalar(native, "ListIndex")
                    else:
                        configuration["Value"] = not_read(
                            "多选或模式未确定；不把Value解释为所选项目",
                        )
                        configuration["ListIndex"] = scalar(native, "ListIndex")
                        configuration["ListIndexMeaning"] = (
                            "多选时为键盘焦点行，不是全部选中项目"
                        )
                    if count is None:
                        configuration["Selected"] = not_read(
                            "数量未能用于索引；不猜逐项选择范围",
                        )
                    else:
                        selected = []
                        configuration["Selected"] = selected
                        for index in range(count):
                            selected.append({
                                "Index": index,
                                "Value": represent_read_value(capture.call(
                                    lambda index=index: native._oleobj_.Invoke(
                                        native._oleobj_.GetIDsOfNames("Selected"),
                                        0, 2, True, index,
                                    ),
                                )),
                            })
                        configuration["SelectionCoverage"] = {
                            "status": "读取不完整" if any(
                                issue["status"] in (
                                    "读取失败", "读取不完整",
                                    "未输出", "暂不支持",
                                )
                                for issue in snapshot_issues(selected)
                            ) else "确认不存在" if count == 0 else "已读取",
                            "IndexBase": 0,
                            "ExpectedItems": count,
                            "Meaning": "每项独立读取；失败项原位保留，其他项继续",
                        }
                if count is not None:
                    ending = scalar(native, "ListCount")
                    configuration["ListCountEnd"] = ending
                    if read_quantity(ending) != count:
                        configuration["ListEndpointCoverage"] = {
                            "status": "读取不完整",
                            "reason": "数量端点不能确认初始范围；原返回保留，不补读",
                        }
            if kind == "未知控件":
                record["Configuration"] = {
                    "status": "暂不支持",
                    "reason": "未匹配本批常用控件类型；不猜功能或递归未知接口",
                }
        if kind in ("UserForm", "Frame", "Page"):
            pending.append((number, native, "Controls", False))
        elif kind == "MultiPage":
            pending.append((number, native, "Pages", True))
        elif kind == "TabStrip":
            pending.append((number, native, "Tabs", False))
        return record["id"]

    try:
        if is_native_read_object(designer):
            collect_object(designer, root=True)
            while pending:
                check_cancel()
                owner_number, owner, field, pages = pending.pop(0)
                key = owner_number, field
                if key in expanded:
                    continue
                expanded.add(key)
                collection_record = {
                    "Owner": "F" + str(owner_number),
                    "Member": field,
                    "IndexBase": 0,
                    "Items": [],
                }
                result["Collections"].append(collection_record)
                collection = capture.get(owner, field)
                if not is_native_read_object(collection):
                    collection_record["Access"] = {
                        "status": "读取不完整",
                        "Return": represent_read_value(collection),
                        "reason": "集合入口未取得可使用对象；不推断空集合",
                    }
                    continue
                raw_count = scalar(collection, "Count")
                collection_record["Count"] = raw_count
                count = read_quantity(raw_count)
                if count is None:
                    collection_record.update(
                        status="读取不完整",
                        reason="原始数量未能用于索引枚举；原值或失败保留，不猜数量",
                    )
                    continue
                for index in range(count):
                    check_cancel()
                    if report is not None:
                        reader._progress(
                            "UserForm：" + choice.name + " / "
                            + collection_record["Owner"] + "/" + field
                            + " / " + str(index)
                        )
                    member = capture.call(lambda index=index: collection.Item(index))
                    if not is_native_read_object(member):
                        collection_record["Items"].append({
                            "Index": index,
                            "Access": {
                                "status": "读取不完整",
                                "Return": represent_read_value(member),
                                "reason": "成员未交付可使用对象；原返回保留，不推断不存在",
                            },
                        })
                        continue
                    if field == "Tabs":
                        collection_record["Items"].append({
                            "Index": index,
                            "Properties": capture.fields(member, (
                                "Name", "Caption", "Index",
                                "ControlTipText", "Tag",
                            )),
                        })
                        continue
                    member_id = collect_object(member, page=pages)
                    collection_record["Items"].append({
                        "Index": index, "Object": member_id,
                    })
                    member_record = next(
                        record for record in result["Objects"]
                        if record["id"] == member_id
                    )
                    member_record.setdefault("DesignMemberships", []).append({
                        "Owner": collection_record["Owner"],
                        "Member": field,
                        "Index": index,
                        "Evidence": "native_design_collection_membership",
                        "Meaning": "实际集合成员关系；不替代原生Parent返回",
                    })
                final_count = scalar(collection, "Count")
                collection_record["CountEnd"] = final_count
                ending = read_quantity(final_count)
                if ending is None:
                    collection_record.update(
                        status="读取不完整",
                        reason="结束数量未能用于覆盖比较；已取得成员保留",
                    )
                elif ending != count:
                    collection_record.update(
                        status="读取不完整",
                        reason="集合数量变化；已取得成员保留，不补读后来成员",
                    )
                else:
                    collection_record["Enumeration"] = {
                        "status": "已读取",
                        "reason": "固定索引枚举结束；端点数量相同不是期间内容不变证明",
                    }
                    incomplete = any(
                        issue["status"] in ("读取失败", "读取不完整")
                        for issue in snapshot_issues(collection_record["Items"])
                    )
                    collection_record["status"] = (
                        "读取不完整" if incomplete else
                        "确认不存在" if count == 0 else "已读取"
                    )

            for number, record in enumerate(result["Objects"]):
                if number == 0:
                    continue
                parent = parents[number]
                if type(parent) is dict:
                    # 这里保留真实调用失败或Nothing返回记录，
                    # 不以设计对象匹配结果替代原始Parent事实。
                    record["Parent"] = parent
                    continue
                record["Parent"] = {
                    "status": "已读取",
                    **record.pop("ParentObservation"),
                    "Evidence": "native_Parent_return_and_session_IUnknown",
                }
                parent_number = next(
                    (index for index, identifier in enumerate(identities)
                     if identifier == parent),
                    None,
                )
                if parent_number is not None:
                    record["Parent"]["DesignObjectReference"] = (
                        "F" + str(parent_number)
                    )
                    record["Parent"]["DesignObjectReferenceEvidence"] = (
                        "native_Parent_IUnknown_matches_captured_design_object"
                    )
                # 不匹配也是有效事实。原始Parent观察对象保留，
                # 不按名称合并，不推定它就是Designer或原组件。
                # 不再构建要求Parent链必须闭合到Designer的Path，
                # 也不因派生解释或关系循环停止原始信息输出。
        result["SavedAfterDesignRead"] = saved()
        result["status"] = (
            "读取不完整" if any(
                issue["status"] in (
                    "读取失败", "读取不完整", "未输出", "暂不支持",
                )
                for issue in snapshot_issues(result)
            ) else "已读取支持范围"
        )
        strict_json(result)
        check_cancel()
        return result
    finally:
        pending.clear()
        native_objects.clear()
        identities.clear()
        parents.clear()
        parent_identities.clear()