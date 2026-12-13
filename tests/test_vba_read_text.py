# -*- coding: utf-8 -*-

"""一次取得源码后的文本、编号及动态边界契约；不连接Excel。"""

import unittest
from unittest.mock import patch

from core.vba_text import (
    VbaComponentChoice, VbaComponentText, VbaInstanceScan,
    VbaScanCatalog, VbaWorkbookScan,
    build_vba_read_text, validate_excel_filename,
)


class VbaReadTextTests(unittest.TestCase):
    def catalog(self, choice):
        workbook = VbaWorkbookScan(
            0, 0, r"C:\test\a.xlsm", "a.xlsm", (choice,), (),
        )
        return VbaScanCatalog(
            (VbaInstanceScan(0, 123, (0,)),), (workbook,), (choice,),
        )

    def test_four_extensions_only(self):
        for name in ("a.xlsx", "a.XLSM", "a.xls", "a.xlsb"):
            self.assertEqual(validate_excel_filename(name).name, name)
        for name in ("a.xlam", "a.xltm", "a.txt", "~$a.xlsm"):
            with self.assertRaises(ValueError):
                validate_excel_filename(name)

    def test_complete_chinese_code_and_real_tail_are_preserved(self):
        choice = VbaComponentChoice(0, "模块1", 1, 1)
        code = 'MsgBox "中文"\r\n\r\n'
        text = build_vba_read_text(
            self.catalog(choice), (VbaComponentText(choice, code),),
        )
        self.assertEqual(text.count(code), 1)
        self.assertIn("【工作簿 1】", text)
        self.assertIn("【代码 1.1】", text)
        self.assertIn(code + "\n<</code:", text)
        self.assertNotIn("Attribute VB_Name", text)
        self.assertNotIn("<<native:", text)
        self.assertFalse(text.startswith("ZIPATCH_MERGED:"))

    def test_no_selected_components_no_output(self):
        choice = VbaComponentChoice(0, "M", 1, 0)
        with self.assertRaises(ValueError):
            build_vba_read_text(self.catalog(choice), ())

    def test_dynamic_boundary_collision_is_replaced(self):
        choice = VbaComponentChoice(0, "M", 1, 1)
        first, second = "a" * 32, "b" * 32
        code = "' ZIPATCH_VBA_TEXT_" + first + "\r\n"
        with patch(
            "core.vba_text.secrets.token_hex", side_effect=(first, second),
        ) as generate:
            text = build_vba_read_text(
                self.catalog(choice), (VbaComponentText(choice, code),),
            )
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(text.count(code), 1)
        self.assertIn("<<code:ZIPATCH_VBA_TEXT_" + second + ">>", text)


if __name__ == "__main__":
    unittest.main()