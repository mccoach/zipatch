# -*- coding: utf-8 -*-

"""Excel原文块协议及完整预演；不访问COM或文件系统。"""

import json
import math
import re
import shlex
from dataclasses import dataclass
from types import MappingProxyType

from core.text_locations import (
    TextSnapshot, iter_physical_lines, locate_between, locate_exact,
)
from core.text_newlines import normalize_newlines
from services.patch_parser import validate_boundary


KINDS = {"standard": 1, "class": 2, "userform": 3, "document": 100}
CODE_OPS = frozenset(("replace_code", "replace_exact", "replace_between"))
BLOCKS = {
    "---COMPONENT": "component",
    "---NEW_NAME": "new_name",
    "---CODE": "code",
    "---OLD": "old",
    "---NEW": "new",
    "---START_MARKER": "start_marker",
    "---END_MARKER": "end_marker",
    "---PROPERTIES": "properties",
}
REQUIRED = {
    "add_component": {"component", "code"},
    "replace_code": {"component", "code"},
    "replace_exact": {"component", "old", "new"},
    "replace_between": {"component", "start_marker", "end_marker", "code"},
    "rename_component": {"component", "new_name"},
    "delete_component": {"component"},
    "rename_sheet": {"component", "new_name"},
    "set_form_properties": {"component", "properties"},
}
FORM_PROPERTY_TYPES = {
    "Caption": str,
    "Tag": str,
    "Enabled": bool,
    "ShowModal": bool,
    "StartUpPosition": int,
    "Left": float,
    "Top": float,
    "Width": float,
    "Height": float,
}


@dataclass(frozen=True)
class ExcelPatch:
    workbook: str
    boundary: str
    operations: tuple
    op_ranges: tuple = ()


@dataclass(frozen=True)
class ExcelComponentPlan:
    component: str
    kind: int
    operations: tuple
    original_code: str | None
    final_code: str | None
    new_name: str | None
    sheet_name: str | None
    add: bool
    delete: bool
    properties: tuple = ()


def code_lines(text):
    """一个尾换行作为结束符，额外尾空行保留。"""
    if type(text) is not str:
        raise TypeError("代码必须是字符串")
    if not text:
        return ()
    normalized = normalize_newlines(text, "\n")
    if normalized.endswith("\n"):
        normalized = normalized[:-1]
    return tuple(normalized.split("\n"))


def validate_component_name(name):
    if (
        type(name) is not str or not 1 <= len(name) <= 31
        or not name[0].isalpha()
        or any(not (character.isalnum() or character == "_") for character in name)
    ):
        raise ValueError("组件名以字母开头，最多31字符，只含字母、数字及下划线")


def parse_form_properties(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("窗体属性重复：" + key)
            result[key] = value
        return result

    def reject(value):
        raise ValueError("属性不接受非JSON数值：" + value)

    try:
        values = json.loads(
            text, object_pairs_hook=unique, parse_constant=reject,
        )
    except json.JSONDecodeError as error:
        raise ValueError("PROPERTIES必须是JSON对象：" + str(error)) from error
    if type(values) is not dict or not values:
        raise ValueError("PROPERTIES必须是非空JSON对象")
    for field, value in values.items():
        expected = FORM_PROPERTY_TYPES.get(field)
        if expected is None:
            raise ValueError("不支持的窗体属性：" + field)
        if expected is float:
            valid = type(value) in (int, float) and math.isfinite(value)
            if field in ("Width", "Height"):
                valid = valid and value > 0
        else:
            valid = type(value) is expected
        if not valid:
            raise ValueError("窗体属性类型或数值非法：" + field)
        if field == "StartUpPosition" and value not in (0, 1, 2, 3):
            raise ValueError("StartUpPosition只允许0、1、2、3")
    return tuple(values.items())


def parse_excel_patch(text):
    if type(text) is not str:
        raise TypeError("Excel修改包必须是字符串")
    lines = tuple(iter_physical_lines(text))
    index = 0

    def skip():
        nonlocal index
        while index < len(lines) and not lines[index][1].strip():
            index += 1

    def block(marker, boundary):
        nonlocal index
        if index >= len(lines) or lines[index][1] != marker:
            raise ValueError("缺少原文块：" + marker)
        start = lines[index][3]
        end = start
        index += 1
        while index < len(lines):
            _, line, position, _ = lines[index]
            index += 1
            if line == boundary:
                return text[start:end]
            end = position + len(line)
        raise ValueError("原文块未完整结束：" + marker)

    skip()
    if index >= len(lines):
        raise ValueError("Excel修改包为空")
    header = re.fullmatch(
        r'<<ZIPATCH_EXCEL_V1 boundary="([^"]+)">>', lines[index][1],
    )
    if header is None:
        raise ValueError("首行必须是ZIPATCH_EXCEL_V1包头")
    boundary = header.group(1)
    validate_boundary(boundary)
    index += 1
    skip()
    workbook = block("---WORKBOOK", boundary)
    if not workbook or "\n" in workbook or "\r" in workbook:
        raise ValueError("WORKBOOK必须是单行完整路径")
    operations, op_ranges = [], []
    identifiers = set()
    ended = False
    while True:
        skip()
        if index >= len(lines):
            break
        line = lines[index][1]
        if line == "<</ZIPATCH_EXCEL_V1>>":
            index += 1
            ended = True
            skip()
            if index != len(lines):
                raise ValueError("包尾之后存在非空内容")
            break
        op_start = lines[index][2]
        tokens = shlex.split(line)
        if len(tokens) < 2 or tokens[0] != "---OP" or tokens[1] not in REQUIRED:
            raise ValueError("非法Excel OP：" + line)
        op = {"op": tokens[1]}
        for token in tokens[2:]:
            if "=" not in token:
                raise ValueError("OP参数必须为key=value")
            key, value = token.split("=", 1)
            if key in op:
                raise ValueError("OP参数重复：" + key)
            op[key] = value
        allowed = {"op", "id", "kind"}
        if op["op"] == "replace_exact":
            allowed.add("count")
        if set(op) != allowed or op.get("kind") not in KINDS:
            raise ValueError("OP头字段或kind非法：" + line)
        identifier = op["id"]
        if (
            re.fullmatch(r"[A-Za-z0-9_-]+", identifier) is None
            or identifier in identifiers
        ):
            raise ValueError("OP id非法或重复")
        identifiers.add(identifier)
        if op["op"] == "replace_exact":
            if re.fullmatch(r"[1-9][0-9]*", op["count"]) is None:
                raise ValueError("count必须是规范正整数")
            op["count"] = int(op["count"])
        index += 1
        permitted = set(REQUIRED[op["op"]])
        if op["op"] == "add_component" and op["kind"] == "userform":
            permitted.add("properties")
        while True:
            skip()
            if index >= len(lines):
                raise ValueError('OP未关闭：id="' + identifier + '"')
            marker = lines[index][1]
            if marker == "---END_OP":
                op_end = lines[index][3]
                index += 1
                break
            field = BLOCKS.get(marker)
            if field is None or field not in permitted or field in op:
                raise ValueError('OP原文块非法：id="' + identifier + '"')
            op[field] = block(marker, boundary)
        if not REQUIRED[op["op"]].issubset(set(op) - allowed):
            raise ValueError('OP缺少原文块：id="' + identifier + '"')
        for field in ("component", "new_name", "old", "start_marker", "end_marker"):
            if field in op and not op[field]:
                raise ValueError(identifier + "：" + field + "不能为空")
        if "\n" in op["component"] or "\r" in op["component"]:
            raise ValueError("组件名称必须单行")
        if op["op"] in ("add_component", "delete_component") and op["kind"] == "document":
            raise ValueError("文档模块不能作为独立组件新增或删除")
        if op["op"] == "rename_sheet" and op["kind"] != "document":
            raise ValueError("rename_sheet必须使用document和原工作表CodeName")
        if "properties" in op:
            if op["kind"] != "userform":
                raise ValueError("窗体属性只允许userform")
            op["properties"] = parse_form_properties(op["properties"])
        operations.append(MappingProxyType(op))
        op_ranges.append((identifier, op_start, op_end))
    if not ended or not operations:
        raise ValueError("缺少完整包尾或没有操作")
    return ExcelPatch(workbook, boundary, tuple(operations), tuple(op_ranges))


def build_excel_plan(patch, inventory, source_codes, sheet_names, *, locations=None):
    if not isinstance(patch, ExcelPatch):
        raise TypeError("预演必须消费ExcelPatch")
    names = {name.casefold(): name for name in inventory}
    if len(names) != len(inventory):
        raise ValueError("组件目录包含大小写重名")
    groups = {}
    for op in patch.operations:
        groups.setdefault(op["component"].casefold(), []).append(op)
    added_names = {
        op["component"].casefold()
        for op in patch.operations if op["op"] == "add_component"
    }
    reserved = set(names) | added_names
    destinations = set()
    sheet_destinations = {name.casefold() for name in sheet_names.values()}
    plans = []
    for key, members in groups.items():
        members = tuple(members)
        adds = [op for op in members if op["op"] == "add_component"]
        deletes = [op for op in members if op["op"] == "delete_component"]
        if (adds or deletes) and len(members) != 1:
            raise ValueError("新增或删除不能与同组件其他操作混用")
        kind = KINDS[members[0]["kind"]]
        if any(KINDS[op["kind"]] != kind for op in members):
            raise ValueError("同组件kind不一致")
        if adds:
            component = members[0]["component"]
            validate_component_name(component)
            if key in names:
                raise ValueError("新增组件名称已存在：" + component)
        else:
            component = names.get(key)
            if component is None or inventory[component] != kind:
                raise ValueError("原组件不存在或类型不匹配：" + members[0]["component"])
        renames = [op for op in members if op["op"] == "rename_component"]
        sheet_renames = [op for op in members if op["op"] == "rename_sheet"]
        if len(renames) > 1 or len(sheet_renames) > 1:
            raise ValueError("同对象重复改名")
        new_name = renames[0]["new_name"] if renames else None
        if new_name is not None:
            validate_component_name(new_name)
            destination = new_name.casefold()
            if destination in destinations or destination != key and destination in reserved:
                raise ValueError("组件新名称冲突；不支持名称交换或先删复用")
            destinations.add(destination)
        sheet_name = sheet_renames[0]["new_name"] if sheet_renames else None
        if sheet_name is not None:
            if component not in sheet_names:
                raise ValueError("指定文档模块不属于普通工作表")
            if (
                not 1 <= len(sheet_name) <= 31
                or any(character in r"[]:*?/\\" or ord(character) < 32
                       for character in sheet_name)
                or sheet_name.startswith("'") or sheet_name.endswith("'")
            ):
                raise ValueError("工作表标签名非法")
            destination = sheet_name.casefold()
            if (
                destination != sheet_names[component].casefold()
                and destination in sheet_destinations
            ):
                raise ValueError("工作表标签名冲突")
            sheet_destinations.add(destination)
            # 标签修改可联动公式和代码。首期单独成包，避免旧原文覆盖联动。
            if any(op["op"] != "rename_sheet" for op in patch.operations):
                raise ValueError("工作表标签改名须单独成包，不与代码或组件操作混用")
        property_values = {}
        for op in members:
            for field, value in op.get("properties", ()):
                if field in property_values:
                    raise ValueError("同窗体重复设置属性：" + field)
                property_values[field] = value
        code_ops = tuple(op for op in members if op["op"] in CODE_OPS)
        original = final = None
        if adds:
            final = normalize_newlines(adds[0]["code"], "\r\n")
        elif code_ops:
            original = source_codes[component]
            entire = [op for op in code_ops if op["op"] == "replace_code"]
            if entire:
                if len(code_ops) != 1:
                    raise ValueError("全文代码替换不能与局部替换混用")
                final = entire[0]["code"]
            else:
                cache = {} if locations is None else locations
                cached = cache.get(key)
                snapshot = TextSnapshot.build(original) if cached is None else cached[0]
                if snapshot.source != original:
                    raise ValueError("定位不对应固定原代码")
                located = {} if cached is None else cached[1]
                if cached is None:
                    cache[key] = (snapshot, located)
                replacements = []
                for op in code_ops:
                    try:
                        location = located.get(op["id"])
                        if location is None:
                            location = (
                                locate_exact(snapshot, op["old"], op["count"])
                                if op["op"] == "replace_exact" else
                                locate_between(snapshot, op["start_marker"], op["end_marker"])
                            )
                            located[op["id"]] = location
                        if location.snapshot is not snapshot:
                            raise ValueError("定位没有消费同一原文")
                    except ValueError as error:
                        raise ValueError('id="' + op["id"] + '"：' + str(error)) from error
                    replacement = op["new"] if op["op"] == "replace_exact" else op["code"]
                    replacements.extend(
                        (start, end, replacement)
                        for start, end in location.original_ranges
                    )
                replacements.sort(key=lambda member: member[:2])
                pieces, previous = [], 0
                for start, end, replacement in replacements:
                    if start < previous:
                        raise ValueError("同组件原代码区间重叠")
                    pieces.extend((original[previous:start], replacement))
                    previous = end
                pieces.append(original[previous:])
                final = "".join(pieces)
            final = normalize_newlines(final, "\r\n")
        plans.append(ExcelComponentPlan(
            component, kind, members, original, final, new_name, sheet_name,
            bool(adds), bool(deletes), tuple(property_values.items()),
        ))
    return tuple(plans)
