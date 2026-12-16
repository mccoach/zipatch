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


# 只折叠ASCII标识符字母；不使用Unicode casefold扩张等价范围。
_VBA_ASCII_LOWER = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz",
)
_VBA_NUMBER = re.compile(
    r"(?:&[Hh][0-9A-Fa-f]+[&%]?|&[Oo][0-7]+[&%]?|"
    r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[EeDd][+-]?[0-9]+)?[%&!#@]?)"
)
_VBA_TYPE_SUFFIXES = "$%&!#@"
_VBA_DOUBLE_SYMBOLS = frozenset(("<=", ">=", "<>", ":="))


@dataclass(frozen=True)
class VbaCodeComparison:
    """纯比较结果，不持有COM，不改变预期或回读正文。"""

    matches: bool
    description: str


def _vba_identifier_start(character):
    return character == "_" or character.isalpha()


def _vba_identifier_part(character):
    return character == "_" or character.isalnum()


def _vba_line_tokens(line):
    """有限词法比较，不校验编译或证明业务等价。

    水平空白只在已经识别的token之间忽略。
    字符串、注释、字面量、类型后缀和复合符号保持原文。
    不明确的行严格比较，不尝试修复或猜测语法。
    """
    tokens = []
    index = 0
    statement_start = True

    def accept(kind, value, column):
        tokens.append((kind, value, column + 1))

    while index < len(line):
        character = line[index]
        if character in " \t":
            index += 1
            continue
        start = index

        if character == "'":
            accept("注释", line[index:], start)
            break

        if character == '"':
            index += 1
            while index < len(line):
                if line[index] != '"':
                    index += 1
                elif index + 1 < len(line) and line[index + 1] == '"':
                    index += 2
                else:
                    index += 1
                    break
            else:
                return (("严格原文", line, 1),)
            accept("字符串", line[start:index], start)
            statement_start = False
            continue

        if character == "[":
            end = line.find("]", index + 1)
            if end < 0:
                return (("严格原文", line, 1),)
            # 括号名称可能包含特殊字符；保守保持完整原文。
            index = end + 1
            accept("括号名称", line[start:index], start)
            statement_start = False
            continue

        if character == "#":
            # 条件编译指令的#不是日期；只在后续以数字开始时识别日期。
            following = index + 1
            while following < len(line) and line[following] in " \t":
                following += 1
            if following < len(line) and line[following] in "0123456789":
                end = line.find("#", following)
                if end < 0:
                    return (("严格原文", line, 1),)
                index = end + 1
                accept("日期字面量", line[start:index], start)
                statement_start = False
                continue

        number = _VBA_NUMBER.match(line, index)
        if number is not None:
            index = number.end()
            accept("数字字面量", line[start:index], start)
            statement_start = False
            continue

        if _vba_identifier_start(character):
            index += 1
            while index < len(line) and _vba_identifier_part(line[index]):
                index += 1
            spelling = line[start:index]
            lowered = spelling.translate(_VBA_ASCII_LOWER)

            if (
                statement_start and lowered == "rem"
                and (index == len(line) or line[index] in " \t")
            ):
                # Rem关键字大小写可变，后面的注释正文逐字符保留。
                accept("标识符", lowered, start)
                accept("注释", line[index:], index)
                break

            if spelling == "_" and not line[index:].strip(" \t"):
                if start == 0 or line[start - 1] not in " \t" or not tokens:
                    return (("严格原文", line, 1),)
                accept("显式续行", "_", start)
                break

            if index < len(line) and line[index] in _VBA_TYPE_SUFFIXES:
                # 紧邻名称的后缀与分离符号不能互换。
                lowered += line[index]
                index += 1
            accept("标识符", lowered, start)
            statement_start = lowered in ("then", "else")
            continue

        pair = line[index:index + 2]
        if pair in _VBA_DOUBLE_SYMBOLS:
            index += 2
            accept("符号", pair, start)
            statement_start = False
            continue

        if character in "():,.+-*/\\^=&<>;!#":
            index += 1
            accept("符号", character, start)
            statement_start = character == ":"
            continue

        # 未覆盖字符、控制字符及不明确语法不获得空白容错资格。
        return (("严格原文", line, 1),)

    return tuple(tokens)


def _vba_comparison_rows(lines):
    """只忽略模块首尾纯空白行，内部物理行及位置保持。

    末尾空行若紧接显式续行，不裁掉它，避免掩盖续行结构改变。
    """
    first = 0
    last = len(lines)
    while first < last and not lines[first].strip(" \t"):
        first += 1
    while last > first and not lines[last - 1].strip(" \t"):
        last -= 1
    if last > first and lines[last - 1].rstrip(" \t").endswith("_"):
        last = len(lines)
    return tuple(
        (number + 1, _vba_line_tokens(lines[number]))
        for number in range(first, last)
    )


def _vba_token_signature(tokens):
    return tuple((kind, value) for kind, value, _ in tokens)


def _vba_difference_description(expected_lines, actual_lines, expected_rows, actual_rows):
    """只截短诊断片段，完整预期和实际正文不参与裁剪。"""
    heading = (
        f"原始物理行：预期={len(expected_lines)}，实际={len(actual_lines)}；"
        f"去除允许首尾排版后：预期={len(expected_rows)}，实际={len(actual_rows)}。"
    )
    for row_index in range(max(len(expected_rows), len(actual_rows))):
        expected = expected_rows[row_index] if row_index < len(expected_rows) else None
        actual = actual_rows[row_index] if row_index < len(actual_rows) else None
        if expected is None or actual is None:
            return (
                heading + "\n内部物理行或正文数量不同；"
                f"首个差异比较行={row_index + 1}；"
                f"预期原行={expected[0] if expected else '正文结束'}；"
                f"实际原行={actual[0] if actual else '正文结束'}。"
            )
        if _vba_token_signature(expected[1]) == _vba_token_signature(actual[1]):
            continue

        expected_tokens, actual_tokens = expected[1], actual[1]
        for token_index in range(max(len(expected_tokens), len(actual_tokens))):
            left = expected_tokens[token_index] if token_index < len(expected_tokens) else None
            right = actual_tokens[token_index] if token_index < len(actual_tokens) else None
            if left is not None and right is not None and left[:2] == right[:2]:
                continue

            def detail(token, row):
                if token is None:
                    return f"原行{row}：行结束"
                kind, value, column = token
                snippet = repr(value[:160])
                if len(value) > 160:
                    snippet += "（仅诊断片段截短）"
                return f"原行{row}、列{column}，{kind}={snippet}"

            return (
                heading + "\n首个非容错差异："
                f"比较行{row_index + 1}、token {token_index + 1}。"
                + "\n预期：" + detail(left, expected[0])
                + "\n实际：" + detail(right, actual[0])
            )
    raise RuntimeError("不一致代码没有定位到差异")


def compare_vba_code(expected, actual):
    """唯一代码接受规则；不执行VBA，不改变输入或定位原文。

    允许ASCII标识符大小写、token间水平空白及安全首尾空白行。
    内部换行、续行、字符串、注释、字面量及其他符号严格比较。
    """
    expected_lines = code_lines(expected)
    actual_lines = code_lines(actual)
    if expected_lines == actual_lines:
        return VbaCodeComparison(
            True,
            f"逐行原文一致；预期/实际物理行={len(expected_lines)}。"
            "仅统一换行表示及一个结束换行。",
        )

    expected_rows = _vba_comparison_rows(expected_lines)
    actual_rows = _vba_comparison_rows(actual_lines)
    matches = (
        len(expected_rows) == len(actual_rows)
        and all(
            _vba_token_signature(left[1]) == _vba_token_signature(right[1])
            for left, right in zip(expected_rows, actual_rows)
        )
    )
    if matches:
        return VbaCodeComparison(
            True,
            "允许的表示差异已接受：ASCII标识符大小写、token间水平空白"
            "或模块首尾纯空白行。"
            f"原始物理行：预期={len(expected_lines)}，实际={len(actual_lines)}；"
            f"保留内部结构的比较行={len(expected_rows)}。"
            "未证明差异全部由宿主产生；未进行编译或业务验证。",
        )
    return VbaCodeComparison(
        False,
        _vba_difference_description(
            expected_lines, actual_lines, expected_rows, actual_rows,
        ),
    )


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
