# -*- coding: utf-8 -*-

"""统一Excel阅读目录和叶子选择；总控及父节点状态均从叶子派生。"""

from dataclasses import dataclass

from core.excel_sheet_export import (
    SheetCatalog, validate_sheet_options,
)
from core.excel_sheet_text import parse_sheet_scope
from core.vba_text import COMPONENT_LABELS, VbaScanCatalog, component_label


@dataclass(frozen=True)
class ExcelReadCatalog:
    sheets: SheetCatalog
    vba: VbaScanCatalog


@dataclass(frozen=True)
class ExcelReadDecision:
    components: tuple
    sheets: tuple
    options: dict


@dataclass(frozen=True)
class ExcelReadNode:
    label: str
    parent: int | None
    leaf: tuple | None = None


def validate_excel_read_decision(catalog, decision):
    """校验固定目录中的决定；不构建展示节点或持有原生对象。

    UI草稿接受与工作线程入场属于不同边界，分别调用同一契约。
    输出按固定目录顺序排列，保留原服务的规范化顺序。
    """
    if not isinstance(catalog, ExcelReadCatalog):
        raise TypeError("决定校验必须消费ExcelReadCatalog")
    if not isinstance(decision, ExcelReadDecision):
        raise TypeError("统一选择必须返回ExcelReadDecision")
    if (
        type(decision.components) is not tuple
        or type(decision.sheets) is not tuple
        or any(
            type(number) is not int
            or not 0 <= number < len(catalog.vba.choices)
            for number in decision.components
        )
        or len(set(decision.components)) != len(decision.components)
    ):
        raise ValueError("所选组件编号重复或非法")
    sheet_choices = {
        choice.index: choice for choice in catalog.sheets.choices
    }
    ranges = {}
    for member in decision.sheets:
        if (
            type(member) is not tuple or len(member) != 2
            or type(member[0]) is not int
            or member[0] not in sheet_choices or member[0] in ranges
            or type(member[1]) is not str
        ):
            raise ValueError("所选工作表编号或范围非法")
        ranges[member[0]] = member[1]
    if not decision.components and not ranges:
        raise ValueError("请至少选择一个模块或工作表")

    options = validate_sheet_options(
        decision.options, allow_empty=not ranges,
    )
    for number, expression in ranges.items():
        choice = sheet_choices[number]
        try:
            parse_sheet_scope(
                expression, row_count=choice.row_count,
                column_count=choice.column_count,
            )
        except ValueError as error:
            raise ValueError(
                f"工作表“{choice.name}”的范围填写不正确。\n"
                f"当前输入：{expression!r}\n\n{error}\n\n"
                "请关闭此提示，修改该工作表右侧的范围输入框，"
                "再点击“读取并导出”；本次尚未开始正文读取。"
            ) from error
    selected_components = frozenset(decision.components)
    return ExcelReadDecision(
        tuple(
            number for number in range(len(catalog.vba.choices))
            if number in selected_components
        ),
        tuple(
            (choice.index, ranges[choice.index])
            for choice in catalog.sheets.choices
            if choice.index in ranges
        ),
        options,
    )


class ExcelReadSelection:
    def __init__(self, catalog):
        if not isinstance(catalog, ExcelReadCatalog):
            raise TypeError("统一选择必须消费ExcelReadCatalog")
        self.catalog = catalog
        nodes = []
        vba_workbooks = {
            workbook.index: workbook for workbook in catalog.vba.workbooks
        }
        component_numbers = {
            choice: number for number, choice in enumerate(catalog.vba.choices)
        }
        if len(component_numbers) != len(catalog.vba.choices):
            raise ValueError("组件目录重复")

        for instance in catalog.vba.instances:
            root = len(nodes)
            nodes.append(ExcelReadNode(
                f"Excel 实例 {instance.index + 1} · PID {instance.process_id}",
                None,
            ))
            for workbook in catalog.sheets.workbooks:
                if workbook.instance_index != instance.index:
                    continue
                parent = len(nodes)
                nodes.append(ExcelReadNode(workbook.path, root))
                vba = vba_workbooks[workbook.index]
                code_parent = len(nodes)
                nodes.append(ExcelReadNode("VBA代码", parent))
                for kind, label in COMPONENT_LABELS.items():
                    choices = tuple(
                        choice for choice in vba.components if choice.kind == kind
                    )
                    if not choices:
                        continue
                    category = len(nodes)
                    nodes.append(ExcelReadNode(label, code_parent))
                    for choice in choices:
                        nodes.append(ExcelReadNode(
                            (
                                f"{choice.name} · {component_label(choice)}"
                                if choice.kind == 100 else choice.name
                            ) + f" · {choice.line_count} 行",
                            category, ("vba", component_numbers[choice]),
                        ))
                sheet_parent = len(nodes)
                nodes.append(ExcelReadNode("工作表", parent))
                for choice in workbook.sheets:
                    # 只消费扫描目录已有状态，不访问Excel或改变工作表可见性。
                    label = choice.name + {
                        0: "【隐藏】",
                        2: "【深度隐藏】",
                    }.get(choice.visible, "")
                    nodes.append(ExcelReadNode(
                        label, sheet_parent, ("sheet", choice.index),
                    ))

        self.nodes = tuple(nodes)
        descendants = [set() for _ in nodes]
        leaves = set()
        for number, node in enumerate(nodes):
            if node.leaf is None:
                continue
            if node.leaf in leaves:
                raise ValueError("同一导出对象出现在多个节点")
            leaves.add(node.leaf)
            current = number
            while current is not None:
                descendants[current].add(node.leaf)
                current = nodes[current].parent
        expected = {
            *(("vba", number) for number in range(len(catalog.vba.choices))),
            *(("sheet", choice.index) for choice in catalog.sheets.choices),
        }
        if leaves != expected:
            raise ValueError("统一树没有准确覆盖全部导出对象")
        self.descendants = tuple(frozenset(values) for values in descendants)
        self.available = frozenset(leaves)
        self.selected = self.available

    def state(self, number):
        members = self.descendants[number]
        if not members:
            return "unavailable"
        retained = members & self.selected
        if not retained:
            return "unchecked"
        return "checked" if retained == members else "partial"

    def toggle(self, number):
        members = self.descendants[number]
        if self.state(number) == "checked":
            self.selected -= members
        else:
            self.selected |= members

    def preset(self, value):
        if value not in ("all", "vba", "sheet", "none"):
            raise ValueError("未知大类选择")
        self.selected = frozenset(
            leaf for leaf in self.available
            if value == "all" or leaf[0] == value
        )

    @property
    def preset_state(self):
        if self.selected == self.available:
            return "all"
        for kind in ("vba", "sheet"):
            members = frozenset(
                leaf for leaf in self.available if leaf[0] == kind
            )
            if members and self.selected == members:
                return kind
        return "custom"

    def decision(self, ranges, options):
        if not self.selected:
            raise ValueError("请至少选择一个模块或工作表")
        components = tuple(
            number for number in range(len(self.catalog.vba.choices))
            if ("vba", number) in self.selected
        )
        sheets = tuple(
            (choice.index, ranges[choice.index])
            for choice in self.catalog.sheets.choices
            if ("sheet", choice.index) in self.selected
        )
        return validate_excel_read_decision(
            self.catalog, ExcelReadDecision(components, sheets, options),
        )
