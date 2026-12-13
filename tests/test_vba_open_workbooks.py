# -*- coding: utf-8 -*-

"""已打开 VBA 阅读的纯契约、正式发布与选择取消回归；不冒充 Excel 实测。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.file_observation import observe_file
from core.excel_read_selection import ExcelReadCatalog, ExcelReadSelection
from core.excel_sheet_export import EXCEL_READ_OPTIONS, SheetCatalog, SheetWorkbook
from core.vba_text import (
    VbaComponentChoice, VbaComponentText, VbaInstanceScan,
    VbaScanCatalog, VbaWorkbookScan,
    build_vba_read_text,
)



def sample_catalog():
    choices = (
        VbaComponentChoice(0, "Module1", 1, 2),
        VbaComponentChoice(0, "Class1", 2, 2),
        VbaComponentChoice(1, "Form1", 3, 2),
    )
    return VbaScanCatalog(
        (
            VbaInstanceScan(0, 100, (0,)),
            VbaInstanceScan(1, 200, (1,)),
        ),
        (
            VbaWorkbookScan(
                0, 0, r"C:\books\a.xlsm", "a.xlsm", choices[:2],
                (("ThisWorkbook", 100),),
            ),
            VbaWorkbookScan(
                1, 1, r"C:\books\b.xlsm", "b.xlsm", choices[2:], (),
            ),
        ),
        choices,
        ("未保存工作簿没有正式路径，未纳入",),
    )


class VbaTextTests(unittest.TestCase):
    def test_all_three_types_output_code_once(self):
        catalog = sample_catalog()
        members = tuple(
            VbaComponentText(choice, f"' unique_{number}\r\nOption Explicit\r\n")
            for number, choice in enumerate(catalog.choices)
        )
        text = build_vba_read_text(catalog, members)
        for number in range(3):
            self.assertEqual(text.count(f"' unique_{number}"), 1)
        self.assertEqual(text.count(r"【工作簿 1】C:\books\a.xlsm"), 1)
        self.assertEqual(text.count(r"【工作簿 2】C:\books\b.xlsm"), 1)
        self.assertEqual(text.count(r"C:\books\a.xlsm"), 3)
        self.assertEqual(text.count(r"C:\books\b.xlsm"), 2)
        self.assertNotIn('"workbook_index":', text)
        self.assertNotIn('"excel_instance":', text)
        self.assertNotIn('"workbook":', text)
        self.assertNotIn('"path":', text)
        self.assertIn("【代码 1.1】", text)
        self.assertIn("【代码 1.2】", text)
        self.assertIn("【代码 2.1】", text)
        self.assertNotIn("hidden_attribute_lines", text)
        self.assertNotIn("component_properties", text)
        self.assertNotIn("native_encoding", text)
        self.assertNotIn("procedures", text)
        self.assertNotIn("GUID", text)

    def test_only_selected_workbook_enters_text(self):
        catalog = sample_catalog()
        text = build_vba_read_text(
            catalog, (VbaComponentText(catalog.choices[2], "Option Explicit"),),
        )
        self.assertNotIn("a.xlsm", text)
        self.assertIn("b.xlsm", text)
        self.assertNotIn("Module1", text)

    def test_code_tail_is_not_trimmed(self):
        catalog = sample_catalog()
        code = "Option Explicit\r\n\r\n"
        text = build_vba_read_text(
            catalog, (VbaComponentText(catalog.choices[0], code),),
        )
        self.assertIn(code + "\n<</code:", text)



    def test_empty_selection_rejected(self):
        with self.assertRaises(ValueError):
            build_vba_read_text(sample_catalog(), ())


class VbaSelectionTests(unittest.TestCase):
    def setUp(self):
        vba = sample_catalog()
        sheets = SheetCatalog(tuple(
            SheetWorkbook(book.index, book.instance_index, book.path, ())
            for book in vba.workbooks
        ), ())
        self.selection = ExcelReadSelection(ExcelReadCatalog(sheets, vba))

    def test_default_all_and_parent_cancellation(self):
        self.assertEqual(len(self.selection.selected), 3)
        self.selection.toggle(0)
        decision = self.selection.decision(
            {}, {field: False for field, _ in EXCEL_READ_OPTIONS},
        )
        self.assertEqual(decision.components, (2,))
        self.assertEqual(decision.sheets, ())

    def test_leaf_selection_derives_partial_ancestors(self):
        leaf = next(
            number for number, node in enumerate(self.selection.nodes)
            if node.leaf == ("vba", 0)
        )
        self.selection.toggle(leaf)
        self.assertEqual(self.selection.state(0), "partial")
        self.assertEqual(self.selection.state(1), "partial")
        self.selection.toggle(0)
        self.assertEqual(self.selection.state(0), "checked")
        self.assertEqual(len(self.selection.selected), 3)

    def test_all_none_and_reenable(self):
        self.selection.preset("none")
        self.assertEqual(self.selection.selected, frozenset())
        with self.assertRaises(ValueError):
            self.selection.decision(
                {}, {field: False for field, _ in EXCEL_READ_OPTIONS},
            )
        self.selection.preset("all")
        self.assertEqual(len(self.selection.selected), 3)

    def test_empty_workbook_is_not_selectable(self):
        vba = VbaScanCatalog(
            (VbaInstanceScan(0, 100, (0,)),),
            (VbaWorkbookScan(0, 0, r"C:\a.xlsx", "a.xlsx", (), ()),),
            (),
        )
        sheets = SheetCatalog(
            (SheetWorkbook(0, 0, r"C:\a.xlsx", ()),), (),
        )
        selection = ExcelReadSelection(ExcelReadCatalog(sheets, vba))
        self.assertEqual(selection.state(0), "unavailable")
        selection.toggle(0)
        self.assertEqual(selection.selected, frozenset())


if __name__ == "__main__":
    unittest.main()
