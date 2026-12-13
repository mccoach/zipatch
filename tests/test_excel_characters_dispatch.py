# -*- coding: utf-8 -*-

"""Characters索引属性调用及外层异常期间的诊断回归；不连接Excel。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from services.excel_read_diagnostics import (
    ExcelDiagnosticChannel, diagnostic_step,
)
from services.excel_sheet_reader import ExcelSheetReader


class CharactersDispatchTests(unittest.TestCase):
    def setUp(self):
        self.reader = object.__new__(ExcelSheetReader)

    def test_indexed_property_is_called_on_original_cell(self):
        font = object()
        characters = SimpleNamespace(Font=font)
        lookup = Mock(return_value=603)
        apply = Mock(return_value=characters)

        class Cell:
            _oleobj_ = SimpleNamespace(GetIDsOfNames=lookup)
            _ApplyTypes_ = staticmethod(apply)

            @property
            def Characters(self):
                raise AssertionError("不得先取得Characters再调用默认成员")

        result = self.reader._characters(Cell(), 3, 1)
        lookup.assert_called_once_with("Characters")
        apply.assert_called_once_with(
            603, 2, (9, 0), ((12, 1), (12, 1)),
            "Characters", None, 3, 1,
        )
        self.assertIs(result, characters)
        self.assertIs(result.Font, font)

    def test_different_character_positions_are_not_cached(self):
        apply = Mock(side_effect=(
            SimpleNamespace(Font="first"),
            SimpleNamespace(Font="second"),
        ))
        cell = SimpleNamespace(
            _oleobj_=SimpleNamespace(
                GetIDsOfNames=Mock(return_value=603),
            ),
            _ApplyTypes_=apply,
        )
        first = self.reader._characters(cell, 1, 1)
        second = self.reader._characters(cell, 2, 1)
        self.assertEqual(first.Font, "first")
        self.assertEqual(second.Font, "second")
        self.assertEqual(apply.call_count, 2)
        self.assertEqual(apply.call_args_list[0].args[-2:], (1, 1))
        self.assertEqual(apply.call_args_list[1].args[-2:], (2, 1))

    def test_native_call_failure_propagates_without_fallback(self):
        original = RuntimeError("原生Characters读取失败")
        cell = SimpleNamespace(
            _oleobj_=SimpleNamespace(
                GetIDsOfNames=Mock(return_value=603),
            ),
            _ApplyTypes_=Mock(side_effect=original),
        )
        with self.assertRaises(RuntimeError) as caught:
            self.reader._characters(cell, 1, 1)
        self.assertIs(caught.exception, original)
        cell._ApplyTypes_.assert_called_once()


class CleanupDiagnosticTests(unittest.TestCase):
    def test_successful_cleanup_during_outer_failure_is_not_failed(self):
        channel = ExcelDiagnosticChannel()
        original = ValueError("正文读取失败")
        with self.assertRaises(ValueError) as caught:
            try:
                raise original
            finally:
                with diagnostic_step(channel, "释放会话"):
                    pass
        self.assertIs(caught.exception, original)
        records = "".join(channel.drain())
        self.assertIn("完成：释放会话", records)
        self.assertNotIn("失败：释放会话", records)
        self.assertNotIn("正文读取失败", records)

    def test_actual_cleanup_failure_is_reported(self):
        channel = ExcelDiagnosticChannel()
        original = RuntimeError("释放确实失败")
        with self.assertRaises(RuntimeError) as caught:
            with diagnostic_step(channel, "释放会话"):
                raise original
        self.assertIs(caught.exception, original)
        records = "".join(channel.drain())
        self.assertIn("失败：释放会话", records)
        self.assertIn("释放确实失败", records)
        self.assertNotIn("完成：释放会话", records)


if __name__ == "__main__":
    unittest.main(verbosity=2)
