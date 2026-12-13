# -*- coding: utf-8 -*-

"""自动已用范围与明确范围契约；不连接Excel、不检查最大网格。"""

import unittest
from types import SimpleNamespace

from core.excel_sheet_export import SheetChoice
from services.excel_sheet_reader import ExcelSheetReader


class ExcelUsedScopeTests(unittest.TestCase):
    def setUp(self):
        self.reader = object.__new__(ExcelSheetReader)
        self.choice = SheetChoice(
            0, 0, "明细", "Sheet1", -1, -4167, 1_048_576, 16_384,
        )

    def used_sheet(self, row=1, column=1, rows=7, columns=8):
        return SimpleNamespace(
            UsedRange=SimpleNamespace(
                Row=row, Column=column,
                Rows=SimpleNamespace(Count=rows),
                Columns=SimpleNamespace(Count=columns),
            ),
        )

    def test_blank_uses_seven_row_used_range_not_maximum_grid(self):
        scope = self.reader._read_scope(self.choice, self.used_sheet(), "")
        self.assertEqual(scope.expression, "A1:H7")
        self.assertEqual(scope.cell_count, 56)
        self.assertFalse(scope.contains(1000, 1))

    def test_used_range_origin_is_preserved(self):
        scope = self.reader._read_scope(
            self.choice, self.used_sheet(row=3, column=2), "   ",
        )
        self.assertEqual(scope.expression, "B3:I9")
        self.assertEqual(scope.cell_count, 56)

    def test_explicit_scope_does_not_query_or_clip_to_used_range(self):
        class Sheet:
            @property
            def UsedRange(self):
                raise AssertionError("明确范围不应查询UsedRange")

        scope = self.reader._read_scope(self.choice, Sheet(), "A1:H20")
        self.assertEqual(scope.expression, "A1:H20")
        self.assertEqual(scope.cell_count, 160)

    def test_used_range_drift_changes_resolved_scope(self):
        first = self.reader._read_scope(self.choice, self.used_sheet(rows=7), "")
        second = self.reader._read_scope(self.choice, self.used_sheet(rows=8), "")
        self.assertNotEqual(first, second)

    def test_empty_sheet_single_cell_range_is_valid(self):
        scope = self.reader._read_scope(
            self.choice, self.used_sheet(rows=1, columns=1), "",
        )
        self.assertEqual(scope.expression, "A1")

    def test_diagnostics_report_actual_resolved_range(self):
        records = []
        self.reader.report = records.append
        scope = self.reader._read_scope(self.choice, self.used_sheet(), "")
        self.assertEqual(scope.cell_count, 56)
        self.assertIn("自动有效范围：明细；A1:H7", "".join(records))


if __name__ == "__main__":
    unittest.main(verbosity=2)
