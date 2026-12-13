# -*- coding: utf-8 -*-

"""实际公式读取方法的回归；不初始化Excel原生会话。"""

import unittest
from types import SimpleNamespace

from services.excel_sheet_reader import ExcelSheetReader


class FormulaReadTests(unittest.TestCase):
    def setUp(self):
        self.reader = object.__new__(ExcelSheetReader)
        self.choice = SimpleNamespace(name="测试表", code_name="Sheet1")

    def read(self, formula, has_formula=True):
        cell = SimpleNamespace(
            HasFormula=has_formula, Formula2=formula,
        )
        return self.reader._formula_cell(self.choice, cell, 7, 3)

    def test_complete_formula_is_preserved_without_result(self):
        formula = '=IF(A1=0,"",SUM(A1:A5))'
        record = self.read(formula)
        self.assertEqual(record.formula, formula)
        self.assertEqual((record.row, record.column), (7, 3))
        self.assertIsNone(record.value)
        self.assertIsNone(record.error)

    def test_dynamic_array_formula_is_not_rewritten(self):
        formula = '=FILTER(A1:B20,A1:A20<>"")'
        self.assertEqual(self.read(formula).formula, formula)

    def test_native_non_string_is_not_coerced(self):
        for value in (None, 12, True, ("=A1",), (("=A1",),)):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    self.read(value)
                message = str(caught.exception)
                self.assertIn("第7行、第3列", message)
                self.assertIn(type(value).__name__, message)
                self.assertIn(repr(value), message)

    def test_invalid_formula_string_is_not_fabricated(self):
        for value in ("", "=", "123", "None"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.read(value)

    def test_non_formula_candidate_is_not_silently_exported(self):
        with self.assertRaises(ValueError) as caught:
            self.read("=A1", has_formula=False)
        self.assertIn("HasFormula：False", str(caught.exception))

    def test_mixed_formula_state_is_rejected(self):
        with self.assertRaises(ValueError):
            self.read("=A1", has_formula=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
