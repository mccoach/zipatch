# -*- coding: utf-8 -*-

"""工作表文本与几何契约；不保留旧摘要或独立读取器测试链。"""

import unittest

from core.constants import DEFAULT_CONFIG
from core.excel_sheet_text import SheetCell, SheetRectangle, parse_sheet_scope
from core.excel_sheet_export import (
    EXCEL_READ_OPTIONS, SheetCatalog, SheetChoice, SheetRead, SheetWorkbook,
    build_sheet_read_text,
)
from services.excel_sheet_reader import split_rectangle


def sample():
    choices = (
        SheetChoice(0, 0, "明细", "Sheet1", -1, -4167, 100, 20),
        SheetChoice(1, 0, "汇总", "Sheet2", -1, -4167, 100, 20),
    )
    return SheetCatalog(
        (SheetWorkbook(0, 0, r"C:\books\a.xlsx", choices),), choices,
    )


def options():
    return {field: True for field, _ in EXCEL_READ_OPTIONS}


class SheetExportModelTests(unittest.TestCase):
    def test_text_keeps_types_formula_and_selected_workbook(self):
        catalog = sample()
        scope = parse_sheet_scope("", row_count=100, column_count=20)
        read = SheetRead(catalog.choices[0], scope, (
            SheetCell(1, 1, 3),
            SheetCell(1, 2, "003"),
            SheetCell(1, 3, "=文本"),
            SheetCell(2, 1, formula='=IF(B2=0,"",B2)'),
        ))
        text = "".join(build_sheet_read_text(catalog, (read,), options()))
        self.assertIn('"A":3', text)
        self.assertIn('"B":"003"', text)
        self.assertIn('"C":"=文本"', text)
        self.assertIn("【公式】", text)
        self.assertNotIn('】"汇总"', text)
        self.assertEqual(text.count("IF("), 1)

    def test_selected_number_format_is_expressed_without_second_snapshot(self):
        catalog = sample()
        scope = parse_sheet_scope("A1:B2", row_count=100, column_count=20)
        read = SheetRead(
            catalog.choices[0], scope, (SheetCell(1, 1, 3),),
            number_formats=(({"NumberFormat": "000"}, scope),),
        )
        text = "".join(build_sheet_read_text(catalog, (read,), options()))
        self.assertIn('"NumberFormat":"000"', text)
        selected = options()
        selected["sheet_number_formats"] = False
        text = "".join(build_sheet_read_text(catalog, (read,), selected))
        self.assertNotIn("【数字格式】", text)
        self.assertIn('"A":3', text)

    def test_split_keeps_exact_rectangle_and_makes_progress(self):
        original = SheetRectangle(1, 1, 100, 20)
        parts = split_rectangle(original)
        self.assertEqual(sum(member.cell_count for member in parts), original.cell_count)
        self.assertTrue(all(member.cell_count < original.cell_count for member in parts))
        self.assertEqual(split_rectangle(SheetRectangle(1, 1, 1, 1)), ())

    def test_defaults_enable_all_current_options(self):
        self.assertTrue(all(
            DEFAULT_CONFIG["vba_merge"][field] for field, _ in EXCEL_READ_OPTIONS
        ))


if __name__ == "__main__":
    unittest.main(verbosity=2)