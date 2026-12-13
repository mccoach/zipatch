# -*- coding: utf-8 -*-

"""已打开工作表的原生只读获取。

不访问VBProject；保护或信任设置不成为纯工作表读取的前置条件。
内容直接按固定选区、公式及溢出归属进行有界采集。
不依赖SpecialCells类别候选，不用其他读取通道补齐失败。
格式通过混合属性分割，统一范围可整段读取，碎片化范围可能较慢。
"""

import os
from pathlib import Path

from core.file_observation import observe_file, recheck_file
from core.excel_color import uniform_font_return

from core.vba_text import validate_excel_filename
from core.excel_sheet_text import (
    SheetCell, SheetRectangle, SheetScope,
    column_label, intersect_scopes, parse_sheet_scope, union_rectangles,
)
from core.excel_sheet_export import (
    SheetCatalog, SheetChoice, SheetRead, SheetWorkbook, WorkbookNamesRead,
    strict_json,
)
from services.excel_native_session import ExcelNativeSession
from services.excel_read_diagnostics import diagnostic_step
from services.excel_interaction_reader import read_sheet_interaction
from core.excel_read_values import (
    is_native_read_object, read_quantity, represent_read_value,
)
from services.excel_context_reader import (
    ContextCapture, native_failure, read_filter_sort, read_sheet_context,
)


EXCEL_1004 = -2146827284
# 限制一次SAFEARRAY的网格体量；不裁剪明确选区或丢弃记录。
CONTENT_BATCH_CELLS = 65_536
FONT_FIELDS = (
    "Name", "Size", "Bold", "Italic", "Underline", "Strikethrough",
    "Subscript", "Superscript", "Color", "ColorIndex", "TintAndShade", "ThemeFont",
)
ALIGNMENT_FIELDS = (
    "HorizontalAlignment", "VerticalAlignment", "WrapText", "Orientation",
    "AddIndent", "IndentLevel", "ShrinkToFit", "ReadingOrder",
)
PROTECTION_FIELDS = ("Locked", "FormulaHidden")
STYLE_PROPERTIES = {
    "Font": tuple((name,) for name in (*FONT_FIELDS, "ThemeColor")),
    "Alignment": tuple((name,) for name in ALIGNMENT_FIELDS),
    "Protection": tuple((name,) for name in PROTECTION_FIELDS),
}
CF_FONT_FIELDS = (
    "Bold", "Italic", "Underline", "Strikethrough", "Color", "ColorIndex",
)
DISPLAY_FONT_FIELDS = (
    "Name", "Size", "Bold", "Italic", "Underline", "Strikethrough",
    "Color", "ColorIndex", "TintAndShade", "ThemeColor",
)
XL_CELL_TYPE_ALL_VALIDATION = -4174


def excel_1004(error):
    details = getattr(error, "excepinfo", None)
    return (
        getattr(error, "hresult", None) == EXCEL_1004
        or isinstance(details, tuple) and len(details) >= 6
        and details[5] == EXCEL_1004
    )


def split_rectangle(rectangle):
    """固定几何分割，不以当前内容边界裁剪用户范围。"""
    height = rectangle.last_row - rectangle.first_row + 1
    width = rectangle.last_column - rectangle.first_column + 1
    if height == width == 1:
        return ()
    if height >= width:
        middle = (rectangle.first_row + rectangle.last_row) // 2
        return (
            SheetRectangle(
                rectangle.first_row, rectangle.first_column,
                middle, rectangle.last_column,
            ),
            SheetRectangle(
                middle + 1, rectangle.first_column,
                rectangle.last_row, rectangle.last_column,
            ),
        )
    middle = (rectangle.first_column + rectangle.last_column) // 2
    return (
        SheetRectangle(
            rectangle.first_row, rectangle.first_column,
            rectangle.last_row, middle,
        ),
        SheetRectangle(
            rectangle.first_row, middle + 1,
            rectangle.last_row, rectangle.last_column,
        ),
    )


class ExcelSheetReader(ExcelNativeSession):
    def __init__(self):
        super().__init__()
        self._bindings = []
        self._catalog = None
        self._sheet_bindings = []
        self._read_check_cancel = lambda: None

    def _scope(self, choice, rectangles):
        return SheetScope(
            union_rectangles(rectangles), choice.row_count, choice.column_count,
        )

    def _progress(self, message):
        report = getattr(self, "report", None)
        if report is not None:
            report(
                getattr(self, "_diagnostic_scope", "")
                + " / " + getattr(self, "_diagnostic_location", "")
                + " / " + message,
                progress=True,
            )

    def _range(self, sheet, rectangle):
        # worksheet.Range拥有明确工作表归属，不使用Application.Range或活动表。
        reporting = getattr(self, "report", None) is not None
        if reporting:
            self._progress("开始取得原生Range")
        address = (
            f"{column_label(rectangle.first_column)}{rectangle.first_row}:"
            f"{column_label(rectangle.last_column)}{rectangle.last_row}"
        )
        native = sheet.Range(address)
        if reporting:
            self._progress("原生Range已返回")
        return native

    def _rectangle(self, native_range):
        row = int(native_range.Row)
        column = int(native_range.Column)
        return SheetRectangle(
            row, column,
            row + int(native_range.Rows.Count) - 1,
            column + int(native_range.Columns.Count) - 1,
        )

    def _address_scope(self, choice, native_range):
        areas = native_range.Areas
        count = int(areas.Count)
        rectangles = tuple(
            self._rectangle(areas.Item(number))
            for number in range(1, count + 1)
        )
        return self._scope(choice, rectangles)

    def scan_open_workbooks(self, output, check_cancel, *, prepare_workbook=None):
        if self._catalog is not None:
            raise ValueError("工作表任务只能扫描一次")
        if not getattr(self, "_scan_protected", False):
            raise ValueError("目录扫描必须处于本次扫描至采集保护窗口")
        if prepare_workbook is not None and not callable(prepare_workbook):
            raise TypeError("工作簿扫描准备能力必须可调用")
        workbooks, choices, notices = [], [], []
        paths, objects = set(), set()
        for instance, (application, application_id, pid) in enumerate(self._applications):
            collection = application.Workbooks
            opened = tuple(
                collection.Item(number)
                for number in range(1, int(collection.Count) + 1)
            )
            opened_ids = tuple(self._identity(workbook) for workbook in opened)
            for workbook in opened:
                check_cancel()
                if not str(workbook.Path):
                    notices.append(f"{workbook.Name}：未保存的新工作簿未纳入。")
                    continue
                fullname = str(workbook.FullName)
                try:
                    validate_excel_filename(fullname)
                except ValueError as error:
                    notices.append(str(error))
                    continue
                path = Path(fullname)
                if not path.is_absolute():
                    notices.append(f"{fullname}：不是受支持的本地或UNC绝对路径。")
                    continue
                key = os.path.normcase(os.path.abspath(fullname))
                if key in paths:
                    raise ValueError("同一路径对应多个已打开工作簿，拒绝歧义")
                if key == os.path.normcase(os.path.abspath(str(output.path))):
                    raise ValueError("输出不能覆盖工作簿")
                disk = observe_file(path, include_mtime=True)
                if disk.kind == "file":
                    if disk.object_identity in objects:
                        raise ValueError("多个已打开路径共享工作簿磁盘对象")
                    if (
                        output.kind == "file"
                        and disk.object_identity == output.object_identity
                    ):
                        raise ValueError("输出与工作簿共享硬链接对象")
                    objects.add(disk.object_identity)
                paths.add(key)
                index = len(workbooks)
                if prepare_workbook is not None:
                    # 统一读取器先完成工程元信息准备，再固定工作表目录。
                    # 纯工作表读取器不自行访问VBProject或改变读取范围。
                    check_cancel()
                    prepare_workbook(index, workbook)
                    check_cancel()
                inventory = tuple(
                    (
                        str(sheet.Name), int(sheet.Type),
                        self._identity(sheet),
                    )
                    for sheet in workbook.Sheets
                )
                binding = {
                    "workbook": workbook,
                    "identity": self._identity(workbook),
                    "application": application,
                    "application_id": application_id,
                    "path": fullname,
                    "name": str(workbook.Name),
                    "format": int(workbook.FileFormat),
                    "disk": disk,
                    "inventory": inventory,
                }
                self._bindings.append(binding)
                current_choices = []
                for sheet in workbook.Worksheets:
                    check_cancel()
                    choice = SheetChoice(
                        len(choices), index, str(sheet.Name), str(sheet.CodeName),
                        int(sheet.Visible), int(sheet.Type),
                        int(sheet.Rows.Count), int(sheet.Columns.Count),
                    )
                    if choice.sheet_type != -4167:
                        notices.append(f"{fullname} :: {choice.name}：不是普通工作表，未纳入。")
                        continue
                    self._sheet_bindings.append(
                        (sheet, self._identity(sheet), choice),
                    )
                    choices.append(choice)
                    current_choices.append(choice)
                excluded = [
                    name for name, kind, _ in inventory if kind != -4167
                ]
                if excluded:
                    notices.append(
                        fullname + "：未纳入图表页或其他类型：" + "、".join(excluded),
                    )
                workbooks.append(SheetWorkbook(
                    index, instance, fullname, tuple(current_choices),
                ))
            current_ids = tuple(
                self._identity(collection.Item(number))
                for number in range(1, int(collection.Count) + 1)
            )
            if current_ids != opened_ids:
                raise ValueError("扫描期间工作簿集合变化")
        for workbook in workbooks:
            check_cancel()
            self.check_workbook(workbook.index)
        if not self._applications:
            notices.append("没有发现可访问Excel窗口；不证明没有打开Excel。")
        self._catalog = SheetCatalog(
            tuple(workbooks), tuple(choices), tuple(notices),
        )
        return self._catalog

    def check_workbook(self, index):
        """核对原绑定；采集使用已展示目录，不重新接受位置或结构基线。

        磁盘保存时间不作为内存正文版本依据。
        本方法不提供更新原目录的入口。
        """
        binding = self._bindings[index]
        workbook = binding["workbook"]
        application = binding["application"]
        if (
            self._identity(workbook) != binding["identity"]
            or self._identity(workbook.Application) != binding["application_id"]
        ):
            raise ValueError("所选工作簿对象或实例归属变化")
        if not any(
            self._identity(application.Workbooks.Item(number)) == binding["identity"]
            for number in range(1, int(application.Workbooks.Count) + 1)
        ):
            raise ValueError("原工作簿已关闭，不寻找替代对象")

        capture = getattr(self, "_capture_workbooks", None)
        if capture is None:
            return workbook

        current = {
            "path": str(workbook.FullName),
            "name": str(workbook.Name),
            "format": int(workbook.FileFormat),
            "inventory": tuple(
                (str(sheet.Name), int(sheet.Type), self._identity(sheet))
                for sheet in workbook.Sheets
            ),
        }
        if any(current[field] != binding[field] for field in current):
            raise ValueError("采集期间工作簿位置、格式或工作表结构变化")
        return workbook

    def check_sheet(self, choice):
        """逐项比较固定目录，失败直接报告差异，不接受新基线。

        同一检查内各字段取得一次；身份只输出比较结果，
        不将IUnknown包装转字符串或放入普通快照。
        """
        capture = getattr(self, "_capture_workbooks", None)
        if capture is None or choice.workbook_index not in capture:
            raise ValueError("工作表读取必须处于本次正式采集窗口")
        sheet, identifier, original = self._sheet_bindings[choice.index]
        if original != choice:
            raise ValueError(
                "所选工作表目录记录与原绑定不一致："
                + strict_json({
                    "Worksheet": choice.name,
                    "SelectedIndex": choice.index,
                    "BoundIndex": original.index,
                    "SelectedWorkbookIndex": choice.workbook_index,
                    "BoundWorkbookIndex": original.workbook_index,
                    "SelectedCodeName": choice.code_name,
                    "BoundCodeName": original.code_name,
                })
            )

        identity_matches = self._identity(sheet) == identifier
        expected = {
            "Name": choice.name,
            "CodeName": choice.code_name,
            "Visible": choice.visible,
            "Type": choice.sheet_type,
            "Rows.Count": choice.row_count,
            "Columns.Count": choice.column_count,
        }
        actual = {
            "Name": str(sheet.Name),
            "CodeName": str(sheet.CodeName),
            "Visible": int(sheet.Visible),
            "Type": int(sheet.Type),
            "Rows.Count": int(sheet.Rows.Count),
            "Columns.Count": int(sheet.Columns.Count),
        }
        differences = {
            field: {"Expected": expected[field], "Actual": actual[field]}
            for field in expected if actual[field] != expected[field]
        }
        if not identity_matches or differences:
            detail = {
                "Worksheet": choice.name,
                "SheetIndex": choice.index,
                "WorkbookIndex": choice.workbook_index,
                "IdentityMatches": identity_matches,
                "Differences": differences,
            }
            raise ValueError(
                "工作表固定目录复核未通过；未更新基线、未读取正文："
                + strict_json(detail)
            )
        return sheet

    def _read_scope(self, choice, sheet, expression):
        """一次取得UsedRange；明确范围只能缩小，不能扩展读取网格。

        UsedRange可能包含历史格式，不以有效数据条数替代它。
        整行、整列与矩形表达均取交集，不直接读取全网格。
        不修改工作簿来重置UsedRange。
        """
        report = getattr(self, "report", None)
        with diagnostic_step(
            report, choice.name + " / 获取读取上限 UsedRange",
        ):
            rectangle = self._rectangle(sheet.UsedRange)
            used = self._scope(choice, (rectangle,))
            selected = (
                intersect_scopes(
                    parse_sheet_scope(
                        expression, row_count=choice.row_count,
                        column_count=choice.column_count,
                    ),
                    used,
                )
                if expression.strip(" ") else used
            )

        def interval_count(intervals):
            merged = []
            for first, last in sorted(intervals):
                if merged and first <= merged[-1][1] + 1:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], last))
                else:
                    merged.append((first, last))
            return sum(last - first + 1 for first, last in merged)

        rows = interval_count(
            (member.first_row, member.last_row)
            for member in selected.rectangles
        )
        columns = interval_count(
            (member.first_column, member.last_column)
            for member in selected.rectangles
        )
        message = (
            f"读取范围：{choice.name}；"
            f"UsedRange={used.expression}；UsedRange网格={used.cell_count}；"
            f"用户范围={expression or '留白，使用UsedRange'}；"
            f"实际交集={selected.expression or '空'}；"
            f"实际网格={selected.cell_count}；"
            f"涉及行={rows}；涉及列={columns}。"
            "UsedRange可能包含历史格式；布局检查段数不是实际行列数量。"
        )
        lifecycle_report = getattr(self, "lifecycle_report", None)
        if lifecycle_report is not None:
            lifecycle_report(message)
        elif report is not None:
            report(message)
        if not selected.rectangles:
            raise ValueError(
                f"{choice.name}：指定范围与UsedRange没有交集，"
                "请调整范围或取消本表选择；未开始本表内容读取。"
            )
        return selected

    def _matrix_values(self, raw, rectangle):
        """连续区域数组严格对应固定几何；不转换标量类型。"""
        height = rectangle.last_row - rectangle.first_row + 1
        width = rectangle.last_column - rectangle.first_column + 1
        if height == width == 1:
            yield rectangle.first_row, rectangle.first_column, raw
            return
        if (
            type(raw) not in (tuple, list) or len(raw) != height
            or any(type(row) not in (tuple, list) or len(row) != width for row in raw)
        ):
            raise ValueError("Excel批量内容返回的数组形状与固定区域不符")
        for row_offset, values in enumerate(raw):
            for column_offset, value in enumerate(values):
                yield (
                    rectangle.first_row + row_offset,
                    rectangle.first_column + column_offset,
                    value,
                )

    def _formula_record(self, choice, has_formula, formula, row, column):
        if (
            has_formula is True and type(formula) is str
            and formula.startswith("=") and len(formula) > 1
        ):
            return SheetCell(row, column, formula=formula)
        return SheetCell(row, column, observation={
            "status": "未输出",
            "HasFormula": represent_read_value(has_formula),
            "Formula2": represent_read_value(formula),
            "reason": (
                "调用返回已保留；不能按完整公式文字表达，"
                "未强转、补等号或输出计算结果"
            ),
        })

    def _formula_cell(self, choice, cell, row, column):
        has_formula = cell.HasFormula
        return self._formula_record(
            choice, has_formula, cell.Formula2, row, column,
        )

    def _cells(self, choice, sheet, scope, options, check_cancel, *, obtained):
        """公式正文、常量和当前结果分别授权，消费同次原生返回。

        Value2整数使用原单格IsError判断，不从整数编码猜类型。
        结果为空仍登记；普通空常量继续稀疏输出。
        不求值、不主动计算、不用结果补失败公式。
        """
        records, spills, results = obtained
        values_enabled = options["sheet_values"]
        formulas_enabled = options["sheet_formulas"]
        results_enabled = options["sheet_formula_results"]
        if not (values_enabled or formulas_enabled or results_enabled):
            return (), (), ()
        capture = ContextCapture(self, check_cancel)
        unqueried = object()
        pending = [
            (rectangle, unqueried, unqueried)
            for rectangle in reversed(scope.rectangles)
        ]
        worksheet_functions = None

        def observe(target, rectangle, field, returned, reason, **extra):
            key = rectangle.first_row, rectangle.first_column
            record = {
                "status": "未输出",
                "Range": rectangle.address(choice.row_count, choice.column_count),
                "Field": field,
                "Return": represent_read_value(returned),
                "reason": reason,
                **extra,
            }
            previous = target.get(key)
            if previous is not None:
                if previous.observation is None:
                    raise RuntimeError("内容观察与已登记普通内容位置冲突")
                record = {
                    "status": "未输出",
                    "Range": record["Range"],
                    "Observations": (previous.observation, record),
                    "reason": "同一范围的多个获取事实独立保留",
                }
            target[key] = SheetCell(*key, observation=record)

        def accept(target, record):
            key = record.row, record.column
            if key in target:
                raise RuntimeError("同一坐标被同类内容采集重复登记")
            target[key] = record

        def matrix(target, raw, rectangle, field):
            if rectangle.cell_count == 1:
                return ((rectangle.first_row, rectangle.first_column, raw),)
            height = rectangle.last_row - rectangle.first_row + 1
            width = rectangle.last_column - rectangle.first_column + 1
            if (
                type(raw) not in (tuple, list) or len(raw) != height
                or any(
                    type(row) not in (tuple, list) or len(row) != width
                    for row in raw
                )
            ):
                observe(
                    target, rectangle, field, raw,
                    "成功返回不能对应固定二维网格；原返回及范围保留，"
                    "未猜坐标、未重读",
                )
                return ()
            return self._matrix_values(raw, rectangle)

        def read_values(target, native, rectangle, *, keep_empty):
            nonlocal worksheet_functions
            raw = capture.get(native, "Value2")
            if type(raw) is dict and raw.get("status") in (
                "读取失败", "暂不支持", "未输出",
            ):
                observe(
                    target, rectangle, "Value2", raw,
                    "本范围值未取得；保留调用状态，不推断空白",
                )
                return
            for row, column, value in matrix(target, raw, rectangle, "Value2"):
                check_cancel()
                single = SheetRectangle(row, column, row, column)
                if type(value) is int:
                    cell = native if rectangle.cell_count == 1 else capture.call(
                        lambda row=row, column=column: native.Cells.Item(
                            row - rectangle.first_row + 1,
                            column - rectangle.first_column + 1,
                        ),
                    )
                    if not is_native_read_object(cell):
                        observe(
                            target, single, "Value2/IsError.Reference", cell,
                            "整数已取得，但类型判断引用未取得", Value2=value,
                        )
                        continue
                    if worksheet_functions is None:
                        worksheet_functions = capture.call(
                            lambda: sheet.Application.WorksheetFunction,
                        )
                    is_error = capture.call(
                        lambda: worksheet_functions.IsError(cell),
                    ) if is_native_read_object(worksheet_functions) else worksheet_functions
                    if type(is_error) is not bool:
                        observe(
                            target, single, "Value2/IsError", is_error,
                            "整数已取得，但Error类型未确定；不伪装普通值或Error",
                            Value2=value,
                        )
                        continue
                    if is_error:
                        text = capture.get(cell, "Text")
                        if (
                            type(text) is str and text.startswith("#")
                            and text.strip("#")
                            and not any(
                                character.isspace() or character in '"{},'
                                for character in text
                            )
                        ):
                            accept(target, SheetCell(row, column, error=text))
                        else:
                            observe(
                                target, single, "Error.Text", text,
                                "Error类型已确认，显示文字不能作为错误字面量；"
                                "原整数及文字保留",
                                Value2=value, IsError=True,
                            )
                        continue
                represented = represent_read_value(value)
                if type(represented) in (type(None), str, int, float, bool):
                    record = SheetCell(row, column, value=represented)
                    if keep_empty or record.effective:
                        accept(target, record)
                else:
                    observe(
                        target, single, "Value2", represented,
                        "成功返回不能作为普通标量；保留已有表达，未强转",
                    )

        def read_formulas(native, rectangle):
            raw = capture.get(native, "Formula2")
            if type(raw) is dict and raw.get("status") in (
                "读取失败", "暂不支持", "未输出",
            ):
                observe(
                    records, rectangle, "Formula2", raw,
                    "公式正文未取得；不使用计算结果代替",
                )
                return
            for row, column, value in matrix(records, raw, rectangle, "Formula2"):
                check_cancel()
                accept(
                    records,
                    self._formula_record(choice, True, value, row, column),
                )

        while pending:
            check_cancel()
            rectangle, spill_state, formula_state = pending.pop()
            self._diagnostic_location = rectangle.address(
                choice.row_count, choice.column_count,
            )
            if rectangle.cell_count > CONTENT_BATCH_CELLS:
                pending.extend(
                    (part, spill_state, formula_state)
                    for part in reversed(split_rectangle(rectangle))
                )
                continue
            native = capture.call(lambda: self._range(sheet, rectangle))
            if not is_native_read_object(native):
                observe(
                    records, rectangle, "Range", native,
                    "范围入口未取得；未请求内容，不推断空白",
                )
                continue
            if spill_state is unqueried:
                spill_state = capture.get(native, "HasSpill")
            if spill_state is not None and type(spill_state) is not bool:
                observe(
                    records, rectangle, "HasSpill", spill_state,
                    "溢出归属未确定；未请求正文或值",
                )
                continue
            if spill_state is None:
                parts = split_rectangle(rectangle)
                if parts:
                    pending.extend(
                        (part, unqueried, unqueried)
                        for part in reversed(parts)
                    )
                else:
                    observe(
                        records, rectangle, "HasSpill", None,
                        "单格溢出归属未确定；成功Null保留",
                    )
                continue
            if spill_state is True:
                if not (formulas_enabled or results_enabled):
                    continue
                parts = split_rectangle(rectangle)
                if parts:
                    pending.extend(
                        (part, True, unqueried) for part in reversed(parts)
                    )
                    continue
                parent = capture.get(native, "SpillParent")
                parent_rectangle = capture.call(
                    lambda: self._rectangle(parent),
                ) if is_native_read_object(parent) else parent
                if not isinstance(parent_rectangle, SheetRectangle):
                    observe(
                        records, rectangle, "SpillParent", parent_rectangle,
                        "溢出起点位置未取得；不猜关联或读取起点外正文",
                    )
                    continue
                if (
                    parent_rectangle.cell_count != 1
                    or parent_rectangle.last_row > choice.row_count
                    or parent_rectangle.last_column > choice.column_count
                ):
                    observe(
                        records, rectangle, "SpillParent.Position",
                        {
                            "first_row": parent_rectangle.first_row,
                            "first_column": parent_rectangle.first_column,
                            "last_row": parent_rectangle.last_row,
                            "last_column": parent_rectangle.last_column,
                        },
                        "起点不能作为本表单格关联；实际坐标保留",
                    )
                    continue
                row, column = rectangle.first_row, rectangle.first_column
                is_anchor = (
                    parent_rectangle.first_row == row
                    and parent_rectangle.first_column == column
                )
                spills[row, column] = {
                    "cell": rectangle.address(choice.row_count, choice.column_count),
                    "parent": parent_rectangle.address(
                        choice.row_count, choice.column_count,
                    ),
                    "role": "anchor" if is_anchor else "member",
                    "parent_selected": scope.contains(
                        parent_rectangle.first_row, parent_rectangle.first_column,
                    ),
                }
                if is_anchor and formulas_enabled:
                    read_formulas(native, rectangle)
                if results_enabled:
                    read_values(results, native, rectangle, keep_empty=True)
                continue
            if formula_state is unqueried:
                formula_state = capture.get(native, "HasFormula")
            if formula_state is not None and type(formula_state) is not bool:
                observe(
                    records, rectangle, "HasFormula", formula_state,
                    "公式与常量归属未确定；未请求正文或值",
                )
                continue
            if formula_state is None:
                parts = split_rectangle(rectangle)
                if parts:
                    pending.extend(
                        (part, False, unqueried) for part in reversed(parts)
                    )
                else:
                    observe(
                        records, rectangle, "HasFormula", None,
                        "单格公式归属未确定；成功Null保留",
                    )
                continue
            if formula_state:
                if formulas_enabled:
                    read_formulas(native, rectangle)
                if results_enabled:
                    read_values(results, native, rectangle, keep_empty=True)
            elif values_enabled:
                read_values(records, native, rectangle, keep_empty=False)
        check_cancel()
        return (
            tuple(records[key] for key in sorted(records)),
            tuple(spills[key] for key in sorted(spills)),
            tuple(results[key] for key in sorted(results)),
        )

    def _theme(self, obj):
        """保留主题原值或明确COM失败，不从错误码猜直接颜色。

        ThemeColor是可选主题信息；失败状态只属于该字段。
        多格或多字符段失败不提供统一资格，由所属分区继续细分。
        其他属性失败及程序缺陷不进入本字段的部分阅读政策。
        """
        try:
            return obj.ThemeColor
        except self.com_error as error:
            hresult = getattr(error, "hresult", None)
            detail = getattr(error, "excepinfo", None)
            scode = (
                detail[5]
                if isinstance(detail, (tuple, list)) and len(detail) >= 6
                else None
            )
            if any(
                value is not None and type(value) is not int
                for value in (hresult, scode)
            ):
                raise TypeError("ThemeColor原生错误码没有返回整数或空值") from error
            return {
                "status": "读取失败",
                "error_type": "com_error",
                "HRESULT": hresult,
                "SCODE": scode,
            }

    def _fields(self, obj, names):
        """原属性逐字段记录；调用失败不取消其他独立字段。"""
        capture = ContextCapture(self, self._read_check_cancel)
        result = {}
        reporting = getattr(self, "report", None) is not None
        for name in names:
            if reporting:
                self._progress("开始读取属性：" + name)
            result[name] = represent_read_value(capture.get(obj, name))
            if reporting:
                self._progress("属性调用已结束：" + name)
        strict_json(result)
        return result

    def _style_value(self, native, layer, path, objects, values):
        """同节点字段获取一次；原调用失败与表达限制分别保留。"""
        key = (layer, *path)
        if key in values:
            return values[key]
        capture = ContextCapture(self, self._read_check_cancel)
        if layer == "Font":
            if layer not in objects:
                objects[layer] = capture.get(native, "Font")
            owner = objects[layer]
        elif layer in ("Alignment", "Protection"):
            owner = native
        else:
            raise ValueError("未知样式层：" + layer)
        field = path[-1]
        if not is_native_read_object(owner):
            value = {
                "status": "未读取",
                "ParentReturn": represent_read_value(owner),
                "reason": "上级接口未取得；未请求本属性，不伪造空值",
            }
        else:
            value = represent_read_value(capture.get(owner, field))
        values[key] = value
        return value

    def _style_property(self, native, rectangle, layer, path, objects, values):
        value = self._style_value(native, layer, path, objects, values)
        if rectangle.cell_count == 1:
            # Font成功Null可能是字符混合；保留原区域观察并进入字符采集。
            return value, value is not None or layer != "Font" or path[-1] == "ThemeColor"
        # 字体使用同一继承资格契约，错误形式数字不成为统一颜色。
        if layer == "Font":
            return value, uniform_font_return(value)
        return value, value is not None and type(value) in (str, bool, int, float)

    def _style_definition(self, layer, known):
        """只组成原始属性定义；颜色解释在COM释放后的内存阶段完成。"""
        required = STYLE_PROPERTIES[layer]
        if any(path not in known for path in required):
            raise RuntimeError("样式层缺少内部要求的属性：" + layer)
        result = {path[0]: known[path] for path in required}
        strict_json(result)
        return result

    def _mixed(self, definition):
        if type(definition) is dict:
            return any(self._mixed(value) for value in definition.values())
        if type(definition) in (list, tuple):
            return any(self._mixed(value) for value in definition)
        return definition is None

    def _characters(self, owner, start, length=None):
        """读取参数化Characters属性，返回对象明确包装后再读子属性。

        length=None在本内部接口表示真正省略参数，不向Excel传空值。
        全内容入口仅用于总数量；分段始终传明确位置和长度。
        不调用返回对象默认成员，不在失败后换标志或重试。
        """
        arguments = (start,) if length is None else (start, length)
        dispatch = owner._oleobj_
        returned = dispatch.Invoke(
            dispatch.GetIDsOfNames("Characters"),
            0, self.pythoncom.DISPATCH_PROPERTYGET, True, *arguments,
        )
        if isinstance(
            returned, self.pythoncom.TypeIIDs[self.pythoncom.IID_IDispatch],
        ):
            return self.client.Dispatch(returned)
        return returned

    def _rich_font(
        self, cell, choice, check_cancel, *,
        source=None, displayed=False, inherited=None,
    ):
        """按属性独立二分内容；基础和显示字体使用各自原生入口。

        整格已取得的统一事实直接传入，混合字段不重复查询全内容。
        分段Count在实测中不表示段长度，算法只消费固定总数量及
        自己传入的起点、长度，不用分段Count改写索引。
        """
        capture = ContextCapture(self, check_cancel)
        position = self._rectangle(cell).address(
            choice.row_count, choice.column_count,
        )
        owner = cell if source is None else source
        properties = (
            tuple((field,) for field in DISPLAY_FONT_FIELDS)
            if displayed else STYLE_PROPERTIES["Font"]
        )
        result = {
            "cell": position,
            "index": "Excel Characters：1起始",
            "Source": (
                "DisplayFormat.Characters.Font"
                if displayed else "Range.Characters.Font"
            ),
            "runs": [],
        }
        whole = capture.call(lambda: self._characters(owner, 1))
        if not is_native_read_object(whole):
            result.update(
                status="读取不完整",
                Characters=represent_read_value(whole),
                reason="字符入口未取得；没有确认字符字体不存在",
            )
            return result
        raw_count = capture.get(whole, "Count")
        result["Count"] = represent_read_value(raw_count)
        count = read_quantity(raw_count)
        if count is None:
            result.update(
                status="读取不完整",
                reason="全内容字符数量未取得；原返回保留，不猜字符范围",
            )
            return result

        known = {
            path: inherited[path]
            for path in properties
            if inherited is not None and path in inherited
            and uniform_font_return(inherited[path])
        }
        if not count:
            pending = []
        elif inherited is not None and count > 1 and len(known) != len(properties):
            first = count // 2
            pending = [
                (1 + first, count - first, known),
                (1, first, known),
            ]
        else:
            pending = [(1, count, known)]

        while pending:
            check_cancel()
            start, length, inherited_fields = pending.pop()
            known = dict(inherited_fields)
            if len(known) != len(properties):
                characters = capture.call(
                    lambda start=start, length=length:
                        self._characters(owner, start, length)
                )
                if not is_native_read_object(characters):
                    result["runs"].append({
                        "start": start,
                        "length": length,
                        "Font": {
                            "status": "读取不完整",
                            "Characters": represent_read_value(characters),
                            "InheritedFields": {
                                path[0]: value for path, value in known.items()
                            },
                            "reason": "本段入口未取得；已取得统一字段及其他段保留",
                        },
                    })
                    continue
                objects = {"Font": capture.get(characters, "Font")}
                values = {}
                for path in properties:
                    if path in known:
                        continue
                    value = self._style_value(
                        None, "Font", path, objects, values,
                    )
                    if length == 1 or uniform_font_return(value):
                        known[path] = value

            if len(known) != len(properties):
                first = length // 2
                pending.extend((
                    (start + first, length - first, known),
                    (start, first, known),
                ))
                continue

            definition = {path[0]: known[path] for path in properties}
            strict_json(definition)
            unresolved_returns = tuple(
                field for field, value in definition.items()
                if value is None or (
                    type(value) in (str, bool, int, float)
                    and not uniform_font_return(value)
                )
            )
            completeness = (
                {
                    "status": "读取不完整",
                    "UnresolvedReturnFields": unresolved_returns,
                    "reason": (
                        "已细分到单字符，字段仍为Null或不能作为统一字体的"
                        "特殊数值；原返回保留，不补值或用基础字体替代显示字体"
                    ),
                }
                if unresolved_returns else None
            )
            runs = result["runs"]
            if (
                runs and runs[-1]["Font"] == definition
                and runs[-1].get("Completeness") == completeness
                and runs[-1]["start"] + runs[-1]["length"] == start
            ):
                runs[-1]["length"] += length
            else:
                run = {
                    "start": start, "length": length, "Font": definition,
                }
                if completeness is not None:
                    run["Completeness"] = completeness
                runs.append(run)

        ending = capture.get(whole, "Count")
        result["CountEnd"] = represent_read_value(ending)
        covered = sum(run["length"] for run in result["runs"])
        cursor = 1
        contiguous = True
        for run in result["runs"]:
            contiguous &= run["start"] == cursor and run["length"] > 0
            cursor = run["start"] + run["length"]
        if (
            read_quantity(ending) != count
            or covered != count or not contiguous
        ):
            result["Coverage"] = {
                "status": "读取不完整",
                "ExpectedCharacters": count,
                "RecordedCharacters": covered,
                "reason": "数量端点或索引覆盖不符；已有段保留，不补读后来字符",
            }
        else:
            result["Coverage"] = {
                "status": "已读取" if count else "确认不存在",
                "ExpectedCharacters": count,
                "RecordedCharacters": covered,
                "Meaning": (
                    "固定字符索引完整覆盖；字段缺项分别保留，"
                    "数量端点相同不证明期间内容绝无变化"
                ),
            }
        result["FieldCompletenessMeaning"] = (
            "统一属性继承，混合及失败字段细分；原值和实际失败独立保留；"
            "主题预期反馈在普通快照阶段统一判断"
        )
        return result

    def _style_regions(self, choice, sheet, scope, check_cancel, *, obtained):
        """单属性独立分区；相同坐标共享定位，不捆绑层完成条件。"""
        report = getattr(self, "report", None)
        if report is not None:
            from time import perf_counter

        records, rich = obtained
        pending = [
            (rectangle, {layer: {} for layer in STYLE_PROPERTIES})
            for rectangle in reversed(scope.rectangles)
        ]
        property_queries = {}
        property_seconds = {}
        processed = 0
        while pending:
            check_cancel()
            rectangle, inherited_layers = pending.pop()
            processed += 1
            address = rectangle.address(choice.row_count, choice.column_count)
            self._diagnostic_location = (
                f"区域{address}；节点{processed}；待处理{len(pending)}个；"
                f"已接受{len(records)}条完整层记录"
            )
            native = self._range(sheet, rectangle)
            objects, values = {}, {}
            remaining = {}
            for layer, inherited in inherited_layers.items():
                known = dict(inherited)
                for path in STYLE_PROPERTIES[layer]:
                    if path in known:
                        continue
                    check_cancel()
                    if report is None:
                        value, uniform = self._style_property(
                            native, rectangle, layer, path, objects, values,
                        )
                    else:
                        key = ".".join((layer, *path))
                        started = perf_counter()
                        try:
                            value, uniform = self._style_property(
                                native, rectangle, layer, path, objects, values,
                            )
                        finally:
                            property_seconds[key] = (
                                property_seconds.get(key, 0.0)
                                + perf_counter() - started
                            )
                            property_queries[key] = property_queries.get(key, 0) + 1
                    if uniform:
                        known[path] = value
                required = STYLE_PROPERTIES[layer]
                complete = all(path in known for path in required)
                if complete:
                    records.append((
                        {layer: self._style_definition(layer, known)},
                        self._scope(choice, (rectangle,)),
                    ))
                elif rectangle.cell_count > 1:
                    remaining[layer] = known
                elif layer == "Font":
                    rich.append(self._rich_font(
                        native, choice, check_cancel, inherited=known,
                    ))
                    records.append((
                        {"Font": {
                            "Characters": "见字符字体",
                            "SingleCellReturns": {
                                **{
                                    path[0]: value for path, value in known.items()
                                },
                                **{
                                    path[0]: value
                                    for (owner, *path), value in values.items()
                                    if owner == "Font"
                                },
                            },
                        }},
                        self._scope(choice, (rectangle,)),
                    ))
                else:
                    missing = ", ".join(
                        ".".join(path) for path in required if path not in known
                    )
                    raise ValueError(
                        f"单个单元格{address}的{layer}属性无法完整读取：{missing}"
                    )
            if remaining:
                parts = split_rectangle(rectangle)
                if len(parts) != 2:
                    raise RuntimeError("混合区域没有形成两个非空子区域")
                pending.extend((part, remaining) for part in reversed(parts))

        check_cancel()
        # 纯几何核验：每层准确覆盖固定选区，面积同时拒绝重叠。
        # 不枚举逐格坐标，不重新读取Excel。
        for layer in STYLE_PROPERTIES:
            rectangles = tuple(
                rectangle
                for definition, selected in records if layer in definition
                for rectangle in selected.rectangles
            )
            if (
                union_rectangles(rectangles) != scope.rectangles
                or sum(rectangle.cell_count for rectangle in rectangles)
                != scope.cell_count
            ):
                raise ValueError("基础样式层未准确覆盖选区：" + layer)
        report = getattr(self, "report", None)
        if report is not None:
            report(
                f"独立属性样式完成：{choice.name}；区域节点{processed}；"
                f"完整层记录{len(records)}；字符字体单元格{len(rich)}。"
            )
            report(
                "以下计数为单属性区域判定次数，不是总COM调用次数；"
                "耗时包含必要字体对象获取及定义标量校验，"
                "不含Range定位、字符字体和最终覆盖核验。"
            )
            for key, count in property_queries.items():
                report(
                    f"样式属性{key}：判定{count}次；"
                    f"累计{property_seconds[key]:.3f}秒。"
                )
        return tuple(records), tuple(rich)

    def _fill_definition(self, native, capture):
        """基础及显示填充共用属性契约；不授予多格统一资格。"""
        interior = capture.get(native, "Interior")
        if not is_native_read_object(interior):
            return {
                "status": "读取不完整",
                "Interior": represent_read_value(interior),
                "reason": "填充入口未取得；未请求子属性",
            }
        pattern = capture.get(interior, "Pattern")
        definition = {"Pattern": represent_read_value(pattern)}
        ordinary_patterns = frozenset((
            -4105, -4121, -4124, -4125, -4126, -4128, -4162, -4166,
            9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
        ))
        if type(pattern) is int and pattern == -4142:
            definition["status"] = "已读取；无填充"
        elif type(pattern) is int and (
            pattern == 1 or pattern in ordinary_patterns
        ):
            definition.update(capture.fields(
                interior, ("Color", "ColorIndex", "TintAndShade", "ThemeColor"),
            ))
            if pattern != 1:
                definition.update(capture.fields(interior, (
                    "PatternColor", "PatternColorIndex",
                    "PatternTintAndShade", "PatternThemeColor",
                )))
        else:
            definition.update(
                status="暂不支持",
                reason="原Pattern保留；不读取渐变或未知图案明细",
            )
        return definition

    def _border_definition(self, native, capture):
        """明确方向逐项读取；无边框不请求颜色及粗细。"""
        borders = capture.get(native, "Borders")
        if not is_native_read_object(borders):
            return {
                "status": "读取不完整",
                "Borders": represent_read_value(borders),
                "reason": "边框集合未取得；未请求方向成员",
            }
        definition = {}
        for index, label in (
            (7, "左"), (8, "上"), (9, "下"), (10, "右"),
            (5, "左上至右下"), (6, "左下至右上"),
        ):
            border = capture.call(lambda index=index: borders.Item(index))
            if not is_native_read_object(border):
                definition[label] = {
                    "status": "读取不完整",
                    "Return": represent_read_value(border),
                    "reason": "方向成员未取得；其他方向继续",
                }
                continue
            style = capture.get(border, "LineStyle")
            record = {"LineStyle": represent_read_value(style)}
            definition[label] = record
            if type(style) in (int, float) and style == -4142:
                continue
            if type(style) not in (int, float):
                record["Configuration"] = {
                    "status": "未读取",
                    "reason": "线型未确定；不猜粗细及颜色适用性",
                }
                continue
            record.update(capture.fields(
                border, ("Weight", "Color", "ColorIndex", "TintAndShade", "ThemeColor"),
            ))
        return definition

    def _validation_presence(self, choice, sheet, capture):
        """一次查找验证位置；明确无匹配反馈和其他失败分开保存。

        只在此查询边界识别Excel的“未找到单元格”回答，
        不将任意1004、Nothing或定位失败解释为无验证。
        """
        source = "Worksheet.Cells.SpecialCells(xlCellTypeAllValidation)"
        capture.check_cancel()
        try:
            returned = sheet.Cells.SpecialCells(XL_CELL_TYPE_ALL_VALIDATION)
        except self.com_error as error:
            detail = getattr(error, "excepinfo", None)
            empty = (
                getattr(error, "hresult", None) == -2147352567
                and isinstance(detail, (tuple, list))
                and len(detail) >= 6
                and detail[1] == "Microsoft Excel"
                and detail[2] == "未找到单元格。"
                and detail[5] == EXCEL_1004
            )
            capture.check_cancel()
            if empty:
                return self._scope(choice, ()), {
                    "status": "确认不存在",
                    "Source": source,
                    "NativeFeedback": {
                        "HRESULT": error.hresult,
                        "SCODE": detail[5],
                        "Description": detail[2],
                    },
                    "Meaning": "本次验证位置查询明确没有匹配单元格",
                }
            return None, {
                "status": "读取不完整",
                "Source": source,
                "Return": native_failure(error),
                "reason": "验证位置未取得；不把通用错误码当作无规则",
            }
        capture.check_cancel()
        if not is_native_read_object(returned):
            return None, {
                "status": "读取不完整",
                "Return": represent_read_value(returned),
                "Source": source,
                "reason": "位置入口未交付可使用对象；不推断无验证",
            }
        full = capture.call(lambda: self._address_scope(choice, returned))
        if not isinstance(full, SheetScope) or not full.rectangles:
            return None, {
                "status": "读取不完整",
                "Return": (
                    full.expression if isinstance(full, SheetScope)
                    else represent_read_value(full)
                ),
                "Source": source,
                "reason": "验证位置未完整定位；不猜配置作用范围",
            }
        return full, {
            "status": "已读取",
            "Source": source,
            "MatchedRange": full.expression,
            "MatchedCells": full.cell_count,
            "Meaning": (
                "保留本次查询的全部验证位置；只读取这些位置的规则，"
                "不按单元格选区裁剪，不读取验证来源正文或执行公式"
            ),
        }

    def _validation_regions(
        self, choice, sheet, scope, check_cancel, *, obtained,
    ):
        """名单驱动的稀疏规则采集，不遍历无规则网格。

        完整配置逐个有规则格读取一次，输出层在内存按完整定义归组。
        不按连续Areas、相同Type或少量代表格推断配置相同。
        """
        capture = ContextCapture(self, check_cancel)
        matched, coverage = self._validation_presence(choice, sheet, capture)
        obtained.append(({
            "ExistenceCoverage": coverage,
            "RecordMeaning": "验证位置查询覆盖记录，不是另一条规则",
        }, scope))
        if matched is None or not matched.rectangles:
            return tuple(obtained)
        for rectangle in matched.rectangles:
            for row in range(rectangle.first_row, rectangle.last_row + 1):
                for column in range(
                    rectangle.first_column, rectangle.last_column + 1,
                ):
                    check_cancel()
                    single = SheetRectangle(row, column, row, column)
                    selected = self._scope(choice, (single,))
                    self._diagnostic_location = selected.expression
                    native = capture.call(
                        lambda single=single: self._range(sheet, single)
                    )
                    if not is_native_read_object(native):
                        definition = {
                            "status": "读取不完整",
                            "Range": represent_read_value(native),
                            "reason": "已找到验证位置，但本格规则入口未取得",
                        }
                    else:
                        definition = self._validation_definition(native, capture)
                    definition["Presence"] = {
                        "status": "已读取",
                        "Value": True,
                        "Basis": "本格位于成功取得的验证位置名单",
                    }
                    obtained.append((definition, selected))
        return tuple(obtained)

    def _validation_definition(self, native, capture):
        """读取规则配置，不执行Validation.Value或任何验证表达式。

        Type失败保留原错误，不把任意1004当作确认无验证。
        相对公式完整保留；归组只减少输出重复，不改写公式基准。
        """
        validation = capture.get(native, "Validation")
        if not is_native_read_object(validation):
            return {
                "status": "读取不完整",
                "Validation": represent_read_value(validation),
                "reason": "验证入口未取得；不能确认有无规则",
            }
        kind = capture.get(validation, "Type")
        definition = {"Type": represent_read_value(kind)}
        if type(kind) is not int or kind not in range(8):
            definition["Configuration"] = {
                "status": "暂不支持" if type(kind) is int else "未读取",
                "reason": (
                    "原生整数验证类型未覆盖；已有Type保留，不请求未知配置"
                    if type(kind) is int else
                    "验证类型未取得；不推断没有验证。"
                    "原调用结果独立保留，后续配置未读属于该前置问题"
                ),
            }
            return definition
        definition.update(capture.fields(validation, (
            "IgnoreBlank", "ShowInput", "ShowError",
            "InputTitle", "InputMessage", "ErrorTitle", "ErrorMessage",
            "AlertStyle", "IMEMode",
        )))
        if kind == 3:
            definition["InCellDropdown"] = represent_read_value(
                capture.get(validation, "InCellDropdown"),
            )
        if kind in (1, 2, 4, 5, 6):
            operator = capture.get(validation, "Operator")
            definition["Operator"] = represent_read_value(operator)
            definition["Formula1"] = represent_read_value(
                capture.get(validation, "Formula1"),
            )
            if type(operator) is int and operator in (1, 2):
                definition["Formula2"] = represent_read_value(
                    capture.get(validation, "Formula2"),
                )
        elif kind in (3, 7):
            definition["Formula1"] = represent_read_value(
                capture.get(validation, "Formula1"),
            )
        definition["FormulaMeaning"] = (
            "本格原生规则表达式；相对引用按各自单元格解释，"
            "未求值、未展开来源、未检查已有数据"
        )
        return definition

    def _cell_formats(
        self, choice, sheet, scope, options, check_cancel, *, obtained,
    ):
        """填充、边框和显示格式同格共享Range，独立保留缺项。

        数据验证由独立采集链拥有，不进入本函数输入。
        合并边框按MergeArea整体取得一次，并以选区交集标注适用范围；
        不把合并区域外边框猜成每个成员的独立四边。
        """
        capture = ContextCapture(self, check_cancel)
        border_positions = set()

        for rectangle in scope.rectangles:
            for row in range(rectangle.first_row, rectangle.last_row + 1):
                for column in range(rectangle.first_column, rectangle.last_column + 1):
                    check_cancel()
                    single = SheetRectangle(row, column, row, column)
                    selected = self._scope(choice, (single,))
                    self._diagnostic_location = selected.expression
                    native = capture.call(lambda: self._range(sheet, single))
                    if not is_native_read_object(native):
                        for field, records in obtained.items():
                            if options[field]:
                                records.append(({
                                    "status": "读取不完整",
                                    "Range": represent_read_value(native),
                                    "reason": "本格入口未取得；该项子属性未读取",
                                }, selected))
                        continue
                    if options["sheet_fills"]:
                        obtained["sheet_fills"].append((
                            self._fill_definition(native, capture), selected,
                        ))
                    if options["sheet_borders"]:
                        merged = capture.get(native, "MergeCells")
                        owner = native
                        border_scope = selected
                        merge_expression = None
                        if merged is True:
                            owner = capture.get(native, "MergeArea")
                            full = capture.call(
                                lambda: self._address_scope(choice, owner),
                            ) if is_native_read_object(owner) else owner
                            if isinstance(full, SheetScope):
                                border_scope = intersect_scopes(full, scope)
                                merge_expression = full.expression
                            else:
                                obtained["sheet_borders"].append(({
                                    "status": "读取不完整",
                                    "MergeArea": represent_read_value(full),
                                    "reason": "合并区域未定位；不猜成员独立边框",
                                }, selected))
                                owner = None
                        elif merged is not False:
                            obtained["sheet_borders"].append(({
                                "status": "读取不完整",
                                "MergeCells": represent_read_value(merged),
                                "reason": "合并归属未确定；未读取可能属于整体的边框",
                            }, selected))
                            owner = None
                        if owner is not None:
                            position = merge_expression or selected.expression
                            if position not in border_positions:
                                border_positions.add(position)
                                definition = self._border_definition(owner, capture)
                                if merge_expression is not None:
                                    definition["MergeArea"] = merge_expression
                                    definition["GeometryMeaning"] = (
                                        "合并区域整体边框；范围为选区交集，"
                                        "不表示每个成员格各自具有这些外边框"
                                    )
                                obtained["sheet_borders"].append((
                                    definition, border_scope,
                                ))

                    if options["sheet_display_formats"]:
                        displayed = capture.get(native, "DisplayFormat")
                        if not is_native_read_object(displayed):
                            definition = {
                                "status": "读取不完整",
                                "DisplayFormat": represent_read_value(displayed),
                                "reason": "显示格式入口未取得；未推导规则生效结果",
                            }
                        else:
                            font = capture.get(displayed, "Font")
                            # 保留DisplayFormat.NumberFormat的原生采集及输出。
                            # 当前验收环境已确认：条件字体正确生效时，
                            # 数字格式仍返回基础格式或其非本地化表达，
                            # 与界面条件格式后的实际显示不一致。
                            # 包装getter与直接PROPERTYGET结果相同，
                            # NumberFormatLocal也没有解决本次差异。
                            # Microsoft Learn托管社区有同类bug报告，
                            # 但未取得微软工程团队的正式修复公告。
                            # 不换调用标志，不用基础格式、规则格式或Text补值；
                            # 限制由每表“当前显示格式”标题下统一说明。
                            # 未来有明确修复依据时，定向验收后再修订说明。
                            definition = {
                                "Font": capture.fields(font, DISPLAY_FONT_FIELDS),
                                "Interior": self._fill_definition(displayed, capture),
                                "Borders": self._border_definition(displayed, capture),
                                "NumberFormat": represent_read_value(
                                    capture.get(displayed, "NumberFormat"),
                                ),
                                "Meaning": (
                                    "原单格DisplayFormat当前返回；含条件格式或"
                                    "表格样式影响，不是像素、数据条或图标资源，"
                                    "不主动重算，不反推生效规则"
                                ),
                            }
                            if any(
                                value is None
                                for value in definition["Font"].values()
                            ):
                                characters = self._rich_font(
                                    native, choice, check_cancel,
                                    source=displayed, displayed=True,
                                    inherited={
                                        (field,): value
                                        for field, value in definition["Font"].items()
                                    },
                                )
                                definition["CharactersFont"] = characters
                                if read_quantity(characters.get("Count")) == 0:
                                    definition["FontCompleteness"] = {
                                        "status": "读取不完整",
                                        "reason": (
                                            "显示Font有Null，但当前显示字符数为0；"
                                            "没有可用于补充的字符字体，"
                                            "原Null保留，不冒充完整字体配置"
                                        ),
                                    }
                            # 数字格式限制只在本表章节标题下说明，
                            # 不为每条属性记录重复添加解释字段。
                        obtained["sheet_display_formats"].append((
                            definition, selected,
                        ))
        return obtained

    def _number_regions(self, choice, sheet, scope, check_cancel, *, obtained):
        """数字格式独立分区，不受基础样式属性影响。"""
        records = obtained
        pending = list(reversed(scope.rectangles))
        processed = 0
        while pending:
            check_cancel()
            rectangle = pending.pop()
            processed += 1
            self._diagnostic_location = (
                f"区域{rectangle.address(choice.row_count, choice.column_count)}；"
                f"检查第{processed}个；待处理{len(pending)}个"
            )
            native = self._range(sheet, rectangle)
            definition = self._fields(native, ("NumberFormat",))
            value = definition["NumberFormat"]
            if rectangle.cell_count > 1 and (
                value is None or type(value) not in (str, bool, int, float)
            ):
                pending.extend(reversed(split_rectangle(rectangle)))
                continue
            strict_json(definition)
            records.append((definition, self._scope(choice, (rectangle,))))
        return tuple(records)

    def _layout(self, choice, sheet, scope, rows, check_cancel, *, obtained):
        """布局独立属性；仅ColumnWidth具有本次核实的混合二分资格。

        RowHeight多行非空可能只是首行；Hidden和OutlineLevel的
        官方正文未提供充分的区域统一保证，按单行或单列取得。
        同节点共享原生定位，输出不建立组合属性交叉分区。
        """
        intervals = []
        for rectangle in scope.rectangles:
            first, last = (
                (rectangle.first_row, rectangle.last_row) if rows
                else (rectangle.first_column, rectangle.last_column)
            )
            intervals.append((first, last))
        merged = []
        for first, last in sorted(intervals):
            if merged and first <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], last))
            else:
                merged.append((first, last))

        fields = (
            "RowHeight" if rows else "ColumnWidth", "Hidden", "OutlineLevel",
        )
        pending = [
            (first, last, fields) for first, last in reversed(merged)
        ]
        records = obtained
        processed = 0
        while pending:
            check_cancel()
            first, last, unresolved = pending.pop()
            processed += 1
            self._diagnostic_location = (
                f"{'行' if rows else '列'}区间{first}:{last}；"
                f"检查第{processed}段；待处理{len(pending)}段"
            )
            native = None
            remaining = []
            for field in unresolved:
                check_cancel()
                if first != last and field != "ColumnWidth":
                    remaining.append(field)
                    continue
                if native is None:
                    if getattr(self, "report", None) is not None:
                        self._progress("开始取得布局原生范围")
                    native = (
                        sheet.Rows(f"{first}:{last}")
                        if rows else sheet.Range(
                            sheet.Cells.Item(1, first),
                            sheet.Cells.Item(1, last),
                        ).EntireColumn
                    )
                value = self._fields(native, (field,))[field]
                if first != last and field == "ColumnWidth" and (
                    value is None or type(value) not in (int, float)
                ):
                    remaining.append(field)
                    continue
                rectangle = (
                    SheetRectangle(first, 1, last, choice.column_count)
                    if rows else SheetRectangle(1, first, choice.row_count, last)
                )
                records.append((
                    {field: value}, self._scope(choice, (rectangle,)),
                ))
            if remaining:
                if first == last:
                    raise RuntimeError("单行或单列仍有未处理布局属性")
                middle = (first + last) // 2
                remaining = tuple(remaining)
                pending.extend((
                    (middle + 1, last, remaining),
                    (first, middle, remaining),
                ))
        check_cancel()
        return tuple(records)

    def _merges(self, choice, sheet, scope, check_cancel, *, obtained):
        found = obtained
        pending = list(reversed(scope.rectangles))
        processed = 0
        while pending:
            check_cancel()
            rectangle = pending.pop()
            processed += 1
            self._diagnostic_location = (
                f"区域{rectangle.address(choice.row_count, choice.column_count)}；"
                f"检查第{processed}个；待处理{len(pending)}个；"
                f"已发现{len(found)}个合并范围"
            )
            if getattr(self, "report", None) is not None:
                self._progress("开始检查合并状态")
            native = self._range(sheet, rectangle)
            state = native.MergeCells
            if state is False or state == 0:
                continue
            first = native.Cells.Item(1, 1)
            if bool(first.MergeCells):
                merged = self._address_scope(choice, first.MergeArea)
                area = merged.rectangles[0]
                found[merged.expression] = {
                    "range": merged.expression,
                    "selected": intersect_scopes(merged, scope).expression,
                }
                if (
                    area.first_row <= rectangle.first_row
                    and area.first_column <= rectangle.first_column
                    and area.last_row >= rectangle.last_row
                    and area.last_column >= rectangle.last_column
                ):
                    continue
            parts = split_rectangle(rectangle)
            if parts:
                pending.extend(reversed(parts))
        return tuple(found[key] for key in sorted(found))

    def _cf_format(self, rule):
        capture = ContextCapture(self, self._read_check_cancel)
        font = capture.get(rule, "Font")
        return {
            "Font": capture.fields(font, CF_FONT_FIELDS)
            if is_native_read_object(font) else {
                "status": "读取不完整",
                "Return": represent_read_value(font),
                "reason": "字体入口未交付可使用对象；原返回保留，字体子属性未读取",
            },
            "NumberFormat": represent_read_value(capture.get(rule, "NumberFormat")),
        }

    def _condition_value(self, point):
        capture = ContextCapture(self, self._read_check_cancel)
        if not is_native_read_object(point):
            return {
                "status": "读取不完整",
                "Point": represent_read_value(point),
                "reason": "阈值接口未取得，未请求子属性",
            }
        result = capture.fields(point, ("Type",))
        kind = result["Type"]
        if type(kind) is int and kind not in (1, 2, 6, 7):
            result["Value"] = represent_read_value(capture.get(point, "Value"))
        elif type(kind) is not int:
            result["Value"] = {
                "status": "未读取",
                "reason": "阈值类型未确定；不猜Value适用性",
            }
        return result

    def _condition(self, choice, rule, scope):
        capture = ContextCapture(self, self._read_check_cancel)
        result = capture.fields(rule, ("Type", "Priority"))
        applies = capture.get(rule, "AppliesTo")
        if not is_native_read_object(applies):
            result.update(
                AppliesTo=represent_read_value(applies),
                status="读取不完整",
                reason="规则作用范围未取得，不能确认选区归属；未读取规则正文",
            )
            return result
        full = capture.call(lambda: self._address_scope(choice, applies))
        if not isinstance(full, SheetScope):
            result.update(
                AppliesTo=represent_read_value(full),
                status="读取不完整",
                reason="规则范围坐标未取得；未读取规则正文",
            )
            return result
        selected = intersect_scopes(full, scope)
        if not selected.rectangles:
            return {"status": "未选择"}
        result.update(AppliesTo=full.expression, Selected=selected.expression)
        kind = result["Type"]
        if type(kind) is not int:
            result["Configuration"] = {
                "status": "未读取",
                "reason": "原始规则类型未能用于接口分派；已有字段保留",
            }
            return result
        if kind in (1, 2, 5, 8, 9, 10, 11, 12, 13, 16, 17):
            result["StopIfTrue"] = represent_read_value(capture.get(rule, "StopIfTrue"))
            result["Format"] = self._cf_format(rule)
        if kind == 1:
            result.update(capture.fields(rule, ("Operator", "Formula1")))
            if type(result["Operator"]) is int and result["Operator"] in (1, 2):
                result["Formula2"] = represent_read_value(capture.get(rule, "Formula2"))
        elif kind == 2:
            result["Formula1"] = represent_read_value(capture.get(rule, "Formula1"))
        elif kind == 3:
            result["ColorScaleCriteria"] = capture.members(
                lambda: capture.get(rule, "ColorScaleCriteria"),
                self._condition_value,
            )
        elif kind == 4:
            result.update(capture.fields(rule, (
                "ShowValue", "Direction", "AxisPosition", "PercentMin", "PercentMax",
            )))
            for field in ("MinPoint", "MaxPoint"):
                result[field] = self._condition_value(capture.get(rule, field))
        elif kind == 5:
            result.update(capture.fields(rule, ("TopBottom", "Rank", "Percent")))
        elif kind == 6:
            result.update(capture.fields(rule, ("ShowIconOnly", "ReverseOrder")))
            icon_set = capture.get(rule, "IconSet")
            result["IconSet"] = represent_read_value(
                capture.get(icon_set, "ID")
            ) if is_native_read_object(icon_set) else represent_read_value(icon_set)
            criterion_number = 0

            def criterion(member):
                nonlocal criterion_number
                criterion_number += 1
                record = capture.fields(member, ("Icon",))
                if criterion_number > 1:
                    record.update(capture.fields(member, ("Type", "Value", "Operator")))
                return record

            result["IconCriteria"] = capture.members(
                lambda: capture.get(rule, "IconCriteria"), criterion,
            )
        elif kind == 8:
            result.update(capture.fields(rule, ("DupeUnique",)))
        elif kind == 9:
            result.update(capture.fields(rule, ("Text", "TextOperator")))
        elif kind == 11:
            result.update(capture.fields(rule, ("DateOperator",)))
        elif kind == 12:
            result.update(capture.fields(rule, ("AboveBelow", "EqualAverage", "NumStdDev")))
        elif kind not in (10, 13, 16, 17):
            result["Configuration"] = {
                "status": "暂不支持",
                "reason": "原始规则类型及范围保留；未读取未知专属配置",
            }
        return result

    def _conditions(self, choice, sheet, scope, check_cancel, *, obtained):
        capture = ContextCapture(self, check_cancel)
        collection = capture.members(
            lambda: capture.call(lambda: sheet.Cells.FormatConditions),
            lambda rule: self._condition(choice, rule, scope),
        )
        obtained.extend(
            record for record in collection.pop("Items")
            if record.get("status") != "未选择"
        )
        obtained.append({
            "CollectionCoverage": collection,
            "RecordMeaning": "规则集合覆盖记录，不是另一条条件格式规则",
        })
        return tuple(obtained)

    def read_names(self, workbook_index, check_cancel):
        """名称原文先保留；作用域解读不决定读取是否成功。"""
        active = getattr(self, "_capture_workbooks", None)
        if active is None or workbook_index not in active:
            raise ValueError("定义名称读取必须处于本次正式采集窗口")
        binding = self._bindings[workbook_index]
        sheet_names = {name for name, _, _ in binding["inventory"]}
        capture = ContextCapture(self, check_cancel)
        seen = set()

        def collect(native):
            definition = capture.fields(
                native, ("Name", "RefersTo", "Visible", "Comment"),
            )
            name = definition["Name"]
            if type(name) is not str or not name:
                definition["Scope"] = {
                    "status": "解读未确定",
                    "reason": "名称原值不能用于作用域解读；其他原始字段保留",
                }
                return definition
            if name in seen:
                definition["NameObservation"] = {
                    "status": "解读未确定",
                    "reason": "集合出现重复名称；保留各原生成员，不按名称合并",
                }
            seen.add(name)
            prefix, separator, _ = name.rpartition("!")
            if not separator:
                definition["Scope"] = "workbook"
                definition["Worksheet"] = None
                return definition
            if prefix.startswith("'") and prefix.endswith("'"):
                prefix = prefix[1:-1].replace("''", "'")
            if prefix in sheet_names:
                definition["Scope"] = "worksheet"
                definition["Worksheet"] = prefix
            else:
                definition["Scope"] = {
                    "status": "解读未确定",
                    "reason": "名称前缀未能对应固定工作表目录；不拒绝名称原文",
                    "ObservedPrefix": prefix,
                }
            return definition

        collection = capture.members(
            lambda: capture.get(binding["workbook"], "Names"), collect,
        )
        # 原索引、数量及覆盖作为独立元信息；没有空集合确认时不显示“无”。
        items = tuple(collection.pop("Items"))
        return WorkbookNamesRead(workbook_index, items, collection)

    def _table_range(self, choice, native):
        capture = ContextCapture(self, self._read_check_cancel)
        if native is None:
            # 此字段明确记录原生Nothing，不扩大为所有接口均不存在。
            return None
        if not is_native_read_object(native):
            return {
                "status": "未输出",
                "Return": represent_read_value(native),
                "reason": "范围入口不是可使用对象；原返回保留，未猜位置",
            }
        return capture.call(lambda: self._address_scope(choice, native).expression)

    def _tables(self, choice, sheet, scope, check_cancel, *, obtained):
        capture = ContextCapture(self, check_cancel)

        def table_record(table):
            range_return = capture.get(table, "Range")
            if not is_native_read_object(range_return):
                return {
                    "Range": represent_read_value(range_return),
                    "status": "读取不完整",
                    "reason": "表格范围未取得；不能确定选区归属，未读取配置正文",
                }
            full = capture.call(lambda: self._address_scope(choice, range_return))
            if not isinstance(full, SheetScope):
                return {
                    "Range": represent_read_value(full),
                    "status": "读取不完整",
                    "reason": "表格坐标未取得；未读取配置正文",
                }
            selected = intersect_scopes(full, scope)
            if not selected.rectangles:
                return {"status": "未选择"}
            definition = {
                "Range": full.expression, "Selected": selected.expression,
                **capture.fields(table, (
                    "Name", "DisplayName", "ShowHeaders", "ShowTotals", "SourceType",
                )),
            }
            for field in ("HeaderRowRange", "DataBodyRange", "TotalsRowRange"):
                raw = capture.get(table, field)
                definition[field] = self._table_range(choice, raw)

            def column_record(column):
                member = capture.fields(column, ("Index", "Name"))
                member["Range"] = self._table_range(
                    choice, capture.get(column, "Range"),
                )
                if definition["ShowTotals"] is True:
                    member["TotalsCalculation"] = represent_read_value(
                        capture.get(column, "TotalsCalculation"),
                    )
                return member

            definition["Columns"] = capture.members(
                lambda: capture.get(table, "ListColumns"), column_record,
            )
            if getattr(self, "_include_table_functions", False):
                definition["FilterSort"] = read_filter_sort(
                    self, table, choice, scope, check_cancel,
                )
            return definition

        collection = capture.members(
            lambda: capture.get(sheet, "ListObjects"), table_record,
        )
        obtained.extend(
            record for record in collection.pop("Items")
            if record.get("status") != "未选择"
        )
        obtained.append({
            "CollectionCoverage": collection,
            "RecordMeaning": "表格集合覆盖记录，不是另一张Excel表格",
        })
        return tuple(obtained)

    def read_sheet(self, choice, expression, options, check_cancel):
        """章节拥有普通累积结果；COM失败不丢弃已取得前缀。"""
        report = getattr(self, "report", None)
        failures = []
        self._read_check_cancel = check_cancel

        def read_stage(label, action, partial, *, required=False):
            self._diagnostic_scope = choice.name + " / " + label
            self._diagnostic_location = ""
            check_cancel()
            try:
                with diagnostic_step(report, self._diagnostic_scope):
                    return action()
            except self.com_error as error:
                if required:
                    raise
                failure = {
                    "Section": label,
                    "Location": self._diagnostic_location,
                    **native_failure(error),
                    "reason": (
                        "本章节调用中止；已取得字段及记录保留，"
                        "当前未取得字段和后续范围不冒充完整结果"
                    ),
                }
                failures.append(failure)
                if report is not None:
                    report("章节缺项：" + strict_json(failure))
                check_cancel()
                return partial()

        sheet = read_stage(
            "读取前工作表身份复核", lambda: self.check_sheet(choice),
            lambda: None, required=True,
        )
        scoped_fields = (
            "sheet_values", "sheet_formulas", "sheet_number_formats",
            "sheet_styles", "sheet_conditions", "sheet_merges",
            "sheet_layout", "sheet_tables", "sheet_fills",
            "sheet_formula_results", "sheet_borders",
            "sheet_validation", "sheet_display_formats",
            "sheet_filters", "sheet_annotations", "sheet_links",
        )
        scope_enabled = any(options.get(field, False) for field in scoped_fields)
        scope = read_stage(
            "导出范围确定",
            lambda: (
                self._read_scope(choice, sheet, expression)
                if scope_enabled else self._scope(choice, ())
            ),
            lambda: None, required=True,
        )
        if report is not None:
            report(
                f"工作表范围固定：{choice.name}；{scope.expression}；"
                f"覆盖{scope.cell_count}个网格位置。"
            )

        content = ({}, {}, {})
        cells, spills, formula_results = read_stage(
            "单元格常量与公式",
            lambda: self._cells(
                choice, sheet, scope, options, check_cancel, obtained=content,
            ),
            lambda: (
                tuple(content[0][key] for key in sorted(content[0])),
                tuple(content[1][key] for key in sorted(content[1])),
                tuple(content[2][key] for key in sorted(content[2])),
            ),
        )
        numbers, styles, rich = [], [], []
        conditions, merges = [], {}
        rows, columns, fills, tables = [], [], [], []
        if options["sheet_number_formats"]:
            read_stage(
                "数字格式",
                lambda: self._number_regions(
                    choice, sheet, scope, check_cancel, obtained=numbers,
                ),
                lambda: tuple(numbers),
            )
        if options["sheet_styles"]:
            read_stage(
                "单元格样式与字符字体",
                lambda: self._style_regions(
                    choice, sheet, scope, check_cancel, obtained=(styles, rich),
                ),
                lambda: (tuple(styles), tuple(rich)),
            )
        if options["sheet_conditions"]:
            read_stage(
                "条件格式规则",
                lambda: self._conditions(
                    choice, sheet, scope, check_cancel, obtained=conditions,
                ),
                lambda: tuple(conditions),
            )
        if options["sheet_merges"]:
            read_stage(
                "合并单元格",
                lambda: self._merges(
                    choice, sheet, scope, check_cancel, obtained=merges,
                ),
                lambda: tuple(merges[key] for key in sorted(merges)),
            )
        if options["sheet_layout"]:
            for label, is_rows, obtained in (
                ("行布局", True, rows), ("列布局", False, columns),
            ):
                read_stage(
                    label,
                    lambda is_rows=is_rows, obtained=obtained: self._layout(
                        choice, sheet, scope, is_rows, check_cancel,
                        obtained=obtained,
                    ),
                    lambda obtained=obtained: tuple(obtained),
                )
        validation = []
        if options["sheet_validation"]:
            read_stage(
                "数据验证",
                lambda: self._validation_regions(
                    choice, sheet, scope, check_cancel,
                    obtained=validation,
                ),
                lambda: tuple(validation),
            )
        # 格式入口只拥有实际依赖该入口的三类结果；
        # 独立验证结果不能被格式Range失败追加缺项。
        cell_formats = {
            "sheet_fills": fills,
            "sheet_borders": [],
            "sheet_display_formats": [],
        }
        if any(
            options[field]
            for field in ("sheet_fills", "sheet_borders", "sheet_display_formats")
        ):
            read_stage(
                "单格格式",
                lambda: self._cell_formats(
                    choice, sheet, scope, options, check_cancel,
                    obtained=cell_formats,
                ),
                lambda: cell_formats,
            )
        if options["sheet_tables"]:
            self._include_table_functions = options.get("sheet_filters", False)
            try:
                read_stage(
                    "Excel表格结构",
                    lambda: self._tables(
                        choice, sheet, scope, check_cancel, obtained=tables,
                    ),
                    lambda: tuple(tables),
                )
            finally:
                self._include_table_functions = False

        interaction = None
        interaction_coverage = []
        if options["sheet_interaction"]:
            interaction_records = []
            interaction = read_stage(
                "工作表交互对象",
                lambda: read_sheet_interaction(
                    self, sheet, choice, check_cancel,
                    obtained=interaction_records, coverage=interaction_coverage,
                ),
                lambda: tuple(interaction_records),
            )
        context_records = []
        context = read_stage(
            "工作表运行、依赖及说明信息",
            lambda: read_sheet_context(
                self, sheet, choice, scope, options, check_cancel,
                obtained=context_records,
            ),
            lambda: represent_read_value(tuple(context_records)),
        )
        read_stage(
            "读取后工作表身份复核", lambda: self.check_sheet(choice),
            lambda: None, required=True,
        )
        check_cancel()
        return SheetRead(
            choice, scope, cells,
            number_formats=tuple(numbers), styles=tuple(styles),
            conditions=tuple(conditions),
            merges=tuple(merges[key] for key in sorted(merges)),
            row_layout=tuple(rows), column_layout=tuple(columns),
            rich_text=tuple(rich), tables=tuple(tables),
            interaction=interaction, spills=spills, fills=tuple(fills),
            formula_results=formula_results,
            borders=tuple(cell_formats["sheet_borders"]),
            validation=tuple(validation),
            display_formats=tuple(cell_formats["sheet_display_formats"]),
            context_sections=context, section_failures=tuple(failures),
            interaction_coverage=tuple(interaction_coverage),
        )

    def close(self):
        self._sheet_bindings.clear()
        self._catalog = None
        self._bindings.clear()
        super().close()
