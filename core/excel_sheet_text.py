# -*- coding: utf-8 -*-

"""工作表范围并集、稀疏内容表示及完整属性分组。

只消费普通领域数据，不持有COM对象、不读取Excel、不发布文件。
公式和值分节；JSON负责字符串及标量表达，不依靠显示文字猜类型。
"""

import json
import math
import re
from dataclasses import dataclass


DEFAULT_ROW_COUNT = 1_048_576
DEFAULT_COLUMN_COUNT = 16_384
CONTENT_LINE_CHARACTERS = 160


def column_number(label):
    if type(label) is not str or re.fullmatch(r"[A-Za-z]+", label) is None:
        raise ValueError("列名必须是英文字母")
    number = 0
    for character in label.upper():
        number = number * 26 + ord(character) - ord("A") + 1
    return number


def column_label(number):
    if type(number) is not int or number < 1:
        raise ValueError("列编号必须是正整数")
    characters = []
    while number:
        number, remainder = divmod(number - 1, 26)
        characters.append(chr(ord("A") + remainder))
    return "".join(reversed(characters))


@dataclass(frozen=True, order=True)
class SheetRectangle:
    first_row: int
    first_column: int
    last_row: int
    last_column: int

    def __post_init__(self):
        values = (
            self.first_row, self.first_column,
            self.last_row, self.last_column,
        )
        if any(type(value) is not int or value < 1 for value in values):
            raise ValueError("区域坐标必须是正整数")
        if self.first_row > self.last_row or self.first_column > self.last_column:
            raise ValueError(
                "区域起点必须位于终点之前：行号和列号都应从小到大。\n"
                "【范围填写办法】\n"
                "例如10:1应改为1:10，F:A应改为A:F，"
                "F10:A1应改为A1:F10。"
                "留白则使用Excel UsedRange。"
            )

    @property
    def cell_count(self):
        return (
            (self.last_row - self.first_row + 1)
            * (self.last_column - self.first_column + 1)
        )

    def address(self, row_count, column_count):
        if self.first_column == 1 and self.last_column == column_count:
            return f"{self.first_row}:{self.last_row}"
        if self.first_row == 1 and self.last_row == row_count:
            return (
                f"{column_label(self.first_column)}:"
                f"{column_label(self.last_column)}"
            )
        first = f"{column_label(self.first_column)}{self.first_row}"
        last = f"{column_label(self.last_column)}{self.last_row}"
        return first if first == last else first + ":" + last


def _validate_dimensions(row_count, column_count):
    if (
        type(row_count) is not int or row_count < 1
        or type(column_count) is not int or column_count < 1
    ):
        raise ValueError("工作表行列数量必须是正整数")


def union_rectangles(rectangles):
    """按行边界分带求并集，不枚举区域内的单元格。

    输出矩形互不重叠；相邻行带具有相同列段时合并。
    并集唯一，不保留输入顺序作为第二套覆盖政策。
    """
    rectangles = tuple(rectangles)
    if any(not isinstance(member, SheetRectangle) for member in rectangles):
        raise TypeError("区域并集必须消费SheetRectangle")
    if not rectangles:
        return ()

    events = {}
    for number, member in enumerate(rectangles):
        events.setdefault(member.first_row, []).append((number, member))
        events.setdefault(member.last_row + 1, []).append((number, None))
    boundaries = sorted(events)
    active = {}
    opened = {}
    completed = []

    for index, first_row in enumerate(boundaries[:-1]):
        for number, member in events[first_row]:
            if member is None:
                del active[number]
            else:
                active[number] = member
        last_row = boundaries[index + 1] - 1
        intervals = sorted(
            (member.first_column, member.last_column)
            for member in active.values()
        )
        merged = []
        for first, last in intervals:
            if merged and first <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], last))
            else:
                merged.append((first, last))
        current = set(merged)
        for interval in tuple(opened):
            if interval not in current:
                completed.append(opened.pop(interval))
        for first, last in merged:
            interval = (first, last)
            previous = opened.get(interval)
            if previous is not None and previous.last_row + 1 == first_row:
                opened[interval] = SheetRectangle(
                    previous.first_row, first, last_row, last,
                )
            else:
                if previous is not None:
                    completed.append(previous)
                opened[interval] = SheetRectangle(
                    first_row, first, last_row, last,
                )
    completed.extend(opened.values())
    return tuple(sorted(completed))


_CELL = re.compile(r"\$?([A-Za-z]+)\$?([1-9][0-9]*)")
_ROWS = re.compile(r"\$?([1-9][0-9]*):\$?([1-9][0-9]*)")
_COLUMNS = re.compile(r"\$?([A-Za-z]+):\$?([A-Za-z]+)")


@dataclass(frozen=True)
class SheetScope:
    rectangles: tuple
    row_count: int
    column_count: int

    def __post_init__(self):
        _validate_dimensions(self.row_count, self.column_count)
        if type(self.rectangles) is not tuple:
            raise TypeError("固定区域必须是矩形元组")
        if any(
            not isinstance(member, SheetRectangle)
            or member.last_row > self.row_count
            or member.last_column > self.column_count
            for member in self.rectangles
        ):
            raise ValueError("区域越出工作表行列范围")
        if union_rectangles(self.rectangles) != self.rectangles:
            raise ValueError("固定区域必须是规范化的不重叠并集")

    @property
    def cell_count(self):
        return sum(member.cell_count for member in self.rectangles)

    def contains(self, row, column):
        if type(row) is not int or type(column) is not int:
            raise TypeError("单元格坐标必须是整数")
        return any(
            member.first_row <= row <= member.last_row
            and member.first_column <= column <= member.last_column
            for member in self.rectangles
        )

    @property
    def expression(self):
        return ",".join(
            member.address(self.row_count, self.column_count)
            for member in self.rectangles
        )


def parse_sheet_scope(
    expression, *, row_count=DEFAULT_ROW_COUNT,
    column_count=DEFAULT_COLUMN_COUNT,
):
    """留白为整表；逗号及半角空格分隔区域，冒号两侧可有空格。

    只接受本工作表A1坐标，不执行名称、公式、跨表或外部引用。
    实际行列上限由原生读取层提供，兼容旧xls尺寸而非猜新表尺寸。
    """
    if type(expression) is not str:
        raise TypeError("导出范围必须是字符串")
    _validate_dimensions(row_count, column_count)
    if any(
        character.isspace() and character != " "
        for character in expression
    ):
        raise ValueError(
            "范围中不能使用Tab、换行或全角空格。\n"
            "【范围填写办法】\n"
            "多个范围用半角逗号或普通空格分隔，"
            "例如A1:F10,H1:H10或A1:F10 H1:H10；"
            "不要每个范围另起一行。留白使用UsedRange。"
        )
    cleaned = expression.strip(" ")
    if not cleaned:
        return SheetScope(
            (SheetRectangle(1, 1, row_count, column_count),),
            row_count, column_count,
        )

    cleaned = re.sub(r" *: *", ":", cleaned)
    groups = cleaned.split(",")
    if any(not group.strip(" ") for group in groups):
        raise ValueError(
            "逗号前后缺少范围，不能连续使用逗号或以逗号开头、结尾。\n"
            "【范围填写办法】\n"
            "例如A1:F10,,H1:H10应改为A1:F10,H1:H10；"
            "只读一个范围可填A1:F10，留白使用UsedRange。"
        )
    tokens = tuple(
        token for group in groups for token in group.split(" ") if token
    )
    rectangles = []
    for token in tokens:
        matched = _ROWS.fullmatch(token)
        if matched is not None:
            first, last = map(int, matched.groups())
            rectangle = SheetRectangle(first, 1, last, column_count)
        else:
            matched = _COLUMNS.fullmatch(token)
            if matched is not None:
                first, last = map(column_number, matched.groups())
                rectangle = SheetRectangle(1, first, row_count, last)
            else:
                endpoints = token.split(":")
                if len(endpoints) not in (1, 2):
                    raise ValueError(
                        f"范围写法不正确：{token!r}\n"
                        "【范围填写办法】\n"
                        "单格A1；矩形A1:F10；整行1:10；整列A:F；"
                        "多个范围A1:F10,H1:H10。\n"
                        "使用半角冒号，不用短横线、中文冒号、"
                        "工作表名称、公式或通配符；行号从1开始。"
                        "留白使用UsedRange。"
                    )
                cells = tuple(_CELL.fullmatch(value) for value in endpoints)
                if any(value is None for value in cells):
                    raise ValueError(
                        f"范围写法不正确：{token!r}\n"
                        "【范围填写办法】\n"
                        "单格A1；矩形A1:F10；整行1:10；整列A:F；"
                        "多个范围A1:F10,H1:H10。\n"
                        "使用半角冒号，不用短横线、中文冒号、"
                        "工作表名称、公式或通配符；行号从1开始。"
                        "留白使用UsedRange。"
                    )
                first = cells[0]
                last = cells[-1]
                rectangle = SheetRectangle(
                    int(first.group(2)), column_number(first.group(1)),
                    int(last.group(2)), column_number(last.group(1)),
                )
        if rectangle.last_row > row_count or rectangle.last_column > column_count:
            raise ValueError(
                f"范围越出当前工作表：{token!r}。\n"
                f"本表最多{row_count}行，最后一列为"
                f"{column_label(column_count)}（第{column_count}列）。\n"
                "【范围填写办法】\n"
                "将终点缩小到本表上限以内；"
                "例如A1或1:1均为合法写法。"
                "实际导出还须与UsedRange相交，留白使用UsedRange。"
            )
        rectangles.append(rectangle)
    return SheetScope(
        union_rectangles(rectangles), row_count, column_count,
    )


def intersect_scopes(left, right):
    if not isinstance(left, SheetScope) or not isinstance(right, SheetScope):
        raise TypeError("范围交集必须消费SheetScope")
    if (left.row_count, left.column_count) != (
        right.row_count, right.column_count,
    ):
        raise ValueError("不同工作表尺寸的范围不能直接求交集")
    rectangles = []
    for first in left.rectangles:
        for second in right.rectangles:
            top = max(first.first_row, second.first_row)
            bottom = min(first.last_row, second.last_row)
            start = max(first.first_column, second.first_column)
            end = min(first.last_column, second.last_column)
            if top <= bottom and start <= end:
                rectangles.append(SheetRectangle(top, start, bottom, end))
    return SheetScope(
        union_rectangles(rectangles), left.row_count, left.column_count,
    )


def _json(value):
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"),
        sort_keys=True, allow_nan=False,
    )


@dataclass(frozen=True)
class SheetCell:
    row: int
    column: int
    value: object = None
    formula: str | None = None
    error: str | None = None
    # 无法转换为普通内容记录时保留调用事实；不是伪造的单元格值。
    observation: dict | None = None

    def __post_init__(self):
        if (
            type(self.row) is not int or self.row < 1
            or type(self.column) is not int or self.column < 1
        ):
            raise ValueError("单元格坐标必须是正整数")
        if self.observation is not None:
            if (
                type(self.observation) is not dict
                or self.value is not None or self.formula is not None
                or self.error is not None
            ):
                raise ValueError("内容获取观察必须独立于普通值、公式及Error记录")
            _json(self.observation)
            return
        if self.formula is not None:
            if (
                type(self.formula) is not str
                or not self.formula.startswith("=")
                or len(self.formula) == 1
                or self.value is not None or self.error is not None
            ):
                raise ValueError("公式记录只保存完整公式，不携带计算结果")
        elif self.error is not None:
            if (
                type(self.error) is not str or not self.error.startswith("#")
                or self.value is not None
            ):
                raise ValueError("错误记录必须是明确Excel错误，不携带普通值")
        elif type(self.value) not in (type(None), str, int, float, bool):
            raise TypeError("单元格值必须是普通JSON标量")
        if type(self.value) is float and not math.isfinite(self.value):
            raise ValueError("单元格数值不得为非有限浮点数")

    @property
    def effective(self):
        return self.observation is None and (
            self.formula is not None or self.error is not None
            or self.value is not None and self.value != ""
        )


def iter_cell_sections(
    cells, scope, *, include_values=True, include_formulas=True, incomplete=False,
    value_title="值", include_empty_values=False,
):
    """值和公式分节；已确认Error值使用无引号Excel错误字面量。

    单元格行采用JSON风格，不是标准JSON：
    字符串、数字及布尔值沿用JSON表达，Error值独立保留类型区别。
    Error值不是采集失败，不建立独立错误章节。
    长行仅在完整单元格之间分段，不截断文本或公式。
    """
    if not isinstance(scope, SheetScope):
        raise TypeError("内容输出必须消费固定SheetScope")
    accepted = {}
    for cell in cells:
        if not isinstance(cell, SheetCell):
            raise TypeError("内容输出必须消费SheetCell")
        if not scope.contains(cell.row, cell.column):
            raise ValueError("内容记录越出固定导出范围")
        key = (cell.row, cell.column)
        previous = accepted.setdefault(key, cell)
        if previous != cell:
            raise ValueError("同一单元格具有矛盾的读取结果")

    ordered = tuple(sorted(
        accepted.values(), key=lambda cell: (cell.row, cell.column),
    ))
    # 获取观察表示至少部分内容未能归入普通记录；
    # 即使没有章节级COM异常，也不能据空的普通记录宣称“无”。
    incomplete = incomplete or any(
        cell.observation is not None for cell in ordered
    )
    if type(include_values) is not bool or type(include_formulas) is not bool:
        raise TypeError("单元格章节选择必须是布尔值")
    for title, category, selected in (
        (value_title, "value", include_values),
        ("公式", "formula", include_formulas),
    ):
        if not selected:
            continue
        yield "【" + title + "】\n"
        if incomplete:
            yield "部分结果；未列坐标不表示空白，未读范围见本表章节缺项。\n"
        records = []
        for cell in ordered:
            if cell.observation is not None:
                continue
            if not cell.effective and not (
                include_empty_values and cell.formula is None
            ):
                continue
            actual = "formula" if cell.formula is not None else "value"
            if actual != category:
                continue
            if cell.formula is not None:
                encoded = _json(cell.formula)
            elif cell.error is not None:
                # 类型资格来自原单格IsError，不从文字前缀猜来源类型。
                # 显示文字可能受列宽影响；只有明确单行标记可以原位输出。
                # 该检查属于输出结构约束，不判工作簿业务内容有错。
                if any(
                    character.isspace() or character in '"{},'
                    for character in cell.error
                ):
                    raise ValueError("Excel错误显示文字无法作为单行错误字面量输出")
                encoded = cell.error
            else:
                encoded = _json(cell.value)
            records.append((
                cell.row, column_label(cell.column), encoded,
            ))
        if not records:
            if not incomplete:
                yield "无\n"
            continue
        row = None
        fields = []
        for current_row, label, encoded in records:
            field = _json(label) + ":" + encoded
            candidate = (
                f"{current_row}: " + "{" + ",".join((*fields, field)) + "}"
            )
            if fields and (
                current_row != row or len(candidate) > CONTENT_LINE_CHARACTERS
            ):
                yield f"{row}: " + "{" + ",".join(fields) + "}\n"
                fields = []
            row = current_row
            fields.append(field)
        if fields:
            yield f"{row}: " + "{" + ",".join(fields) + "}\n"


    observations = tuple(cell for cell in ordered if cell.observation is not None)
    if observations:
        yield "【内容获取观察与限制】\n"
        yield "这些记录保存原始返回或调用失败，不作为普通值、公式或有效内容数量。\n"
        for number, cell in enumerate(observations, 1):
            yield f"V{number}: " + _json({
                "起点": f"{column_label(cell.column)}{cell.row}",
                **cell.observation,
            }) + "\n"


@dataclass(frozen=True)
class SheetPropertyGroup:
    identifier: str
    definition_json: str
    scope: SheetScope


def group_sheet_properties(records, *, prefix, row_count, column_count):
    """完整属性相同才归并；不连续区域保留为同一定义的范围并集。

    records为(属性定义, SheetScope)序列。定义必须是可严格JSON编码
    的普通对象，不能提交COM对象或将未知属性替换为默认值。
    条件格式规则含优先级与作用基准，不使用本函数随意合并规则。
    """
    _validate_dimensions(row_count, column_count)
    if type(prefix) is not str or re.fullmatch(r"[A-Z]+", prefix) is None:
        raise ValueError("属性编号前缀必须是大写英文字母")
    grouped = {}
    for definition, scope in records:
        if type(definition) is not dict:
            raise TypeError("属性定义必须是普通字典")
        if not isinstance(scope, SheetScope):
            raise TypeError("属性应用范围必须是SheetScope")
        if (scope.row_count, scope.column_count) != (row_count, column_count):
            raise ValueError("属性范围与当前工作表尺寸不符")
        if not scope.rectangles:
            continue
        encoded = _json(definition)
        grouped.setdefault(encoded, []).extend(scope.rectangles)
    return tuple(
        SheetPropertyGroup(
            f"{prefix}{number}", definition,
            SheetScope(
                union_rectangles(rectangles), row_count, column_count,
            ),
        )
        for number, (definition, rectangles) in enumerate(grouped.items(), 1)
    )


def iter_property_section(title, groups, *, incomplete=False):
    """每行自包含完整属性和全部范围，不建立独立应用表。

    definition_json由正式分组过程编码，直接消费，不重新解析。
    字段顺序固定为属性在前、范围在后；JSON内部控制字符转义，
    长记录不截断，编辑器可自行视觉折行。
    """
    if type(title) is not str or not title or "\n" in title or "\r" in title:
        raise ValueError("属性标题必须是有效单行字符串")
    groups = tuple(groups)
    if any(not isinstance(group, SheetPropertyGroup) for group in groups):
        raise TypeError("属性输出必须消费SheetPropertyGroup")
    if len({group.identifier for group in groups}) != len(groups):
        raise ValueError("属性定义编号重复")
    yield "【" + title + "】\n"
    if title == "数据验证":
        yield (
            "验证位置集中查询，保留取得的全部位置，不按单元格选区裁剪；"
            "只列配置，不执行验证。相对公式以各自单元格为基准。\n"
            "位置查询覆盖成功时，未在匹配名单中的格子没有验证；"
            "覆盖未确认时不能据未列位置判断无规则。\n"
        )
    if title == "当前显示格式":
        # 限制仅说明数字格式；每表本章节一次，不逐格重复，
        # 不隐藏或改写已取得的原生字段，也不影响其他显示属性。
        yield (
            "数字格式保留基础格式返回，不能可靠反映条件格式后的实际显示；"
            "其他显示属性不受此限制。\n"
        )
    if incomplete:
        yield "部分结果；属性记录范围仅代表已取得覆盖，其他范围未确认。\n"
    if not groups:
        if not incomplete:
            yield "无\n"
        return
    for group in groups:
        ranges = [
            rectangle.address(group.scope.row_count, group.scope.column_count)
            for rectangle in group.scope.rectangles
        ]
        yield (
            group.identifier + ': {"属性":' + group.definition_json
            + ',"范围":' + _json(ranges) + "}\n"
        )
