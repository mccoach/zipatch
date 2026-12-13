# -*- coding: utf-8 -*-

"""Excel限定整改的定向契约验证；不连接真实Excel。"""

import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from core.excel_read_selection import ExcelReadCatalog
from core.excel_sheet_export import (
    EXCEL_READ_OPTIONS, SheetCatalog, SheetChoice, SheetRead,
    SheetWorkbook, build_sheet_read_text,
)
from core.excel_sheet_text import parse_sheet_scope
from core.vba_text import (
    VbaComponentChoice, VbaComponentText, VbaInstanceScan,
    VbaScanCatalog, VbaWorkbookScan, build_vba_read_text,
)
from services.excel_read_diagnostics import ExcelDiagnosticChannel
from services.excel_read_reader import ExcelReadReader
from services.excel_vba_reader import (
    require_vba_design_state, resolve_vba_component,
)
from services.vba_merge_service import excel_read_chunks
from ui.excel_read_diagnostics import ExcelDiagnosticWindow


def catalog():
    code = VbaComponentChoice(0, "Module1", 1, 2)
    sheet = SheetChoice(0, 0, "明细", "Sheet1", -1, -4167, 100, 20)
    return ExcelReadCatalog(
        SheetCatalog(
            (SheetWorkbook(0, 0, r"C:\books\a.xlsm", (sheet,)),),
            (sheet,),
        ),
        VbaScanCatalog(
            (VbaInstanceScan(0, 100, (0,)),),
            (VbaWorkbookScan(
                0, 0, r"C:\books\a.xlsm", "a.xlsm", (code,), (),
            ),),
            (code,),
        ),
    )


class ExcelSingleChainTests(unittest.TestCase):
    def test_design_state_is_required_without_mutation(self):
        for mode, protection in ((0, 0), (1, 0), (99, 0), (2, 1)):
            project = SimpleNamespace(Mode=mode, Protection=protection)
            with self.subTest(mode=mode, protection=protection):
                with self.assertRaises(ValueError):
                    require_vba_design_state(project)
                self.assertEqual((project.Mode, project.Protection), (mode, protection))
        require_vba_design_state(SimpleNamespace(Mode=2, Protection=0))

    def test_same_name_replacement_does_not_get_component_qualification(self):
        choice = catalog().vba.choices[0]
        original = SimpleNamespace(Type=1)
        replacement = SimpleNamespace(Type=1)
        binding = {
            "project": SimpleNamespace(
                VBComponents=SimpleNamespace(Item=lambda name: replacement),
            ),
            "inventory": ((choice.name, choice.kind, id(original)),),
        }
        with self.assertRaisesRegex(ValueError, "组件对象或类型变化"):
            resolve_vba_component(binding, choice, id)

    def test_unified_reader_gets_complete_code_once(self):
        choice = catalog().vba.choices[0]
        body = "'中文\r\nOption Explicit\r\n\r\n"
        module = SimpleNamespace(
            CountOfLines=2, Lines=Mock(return_value=body),
        )
        component = SimpleNamespace(Type=1, CodeModule=module)
        reader = object.__new__(ExcelReadReader)
        reader._identity = id
        reader._capture_workbooks = frozenset((0,))
        reader._code_bindings = [{
            "project": SimpleNamespace(
                VBComponents=SimpleNamespace(Item=lambda name: component),
            ),
            "inventory": ((choice.name, choice.kind, id(component)),),
        }]
        result = reader.read_code(choice)
        self.assertEqual(result.code, body)
        module.Lines.assert_called_once_with(1, 2)
        self.assertFalse(hasattr(reader, "_vba_reader"))

    def test_code_read_outside_capture_is_rejected(self):
        reader = object.__new__(ExcelReadReader)
        reader._capture_workbooks = None
        with self.assertRaisesRegex(ValueError, "采集窗口"):
            reader.read_code(catalog().vba.choices[0])

    def test_capture_object_check_uses_shared_workbook_owner(self):
        reader = object.__new__(ExcelReadReader)
        reader._identity = id
        component = SimpleNamespace(Name="Module1", Type=1)
        project = SimpleNamespace(
            Mode=2, Protection=0, VBComponents=(component,),
        )
        workbook = SimpleNamespace(VBProject=project)
        reader.check_workbook = Mock(return_value=workbook)
        reader._code_bindings = [{
            "project": project,
            "project_id": id(project),
            "inventory": ((component.Name, component.Type, id(component)),),
        }]
        reader._check_capture_objects((0,), {0})
        reader.check_workbook.assert_called_once_with(0)
        self.assertEqual(set(reader._code_bindings[0]), {
            "project", "project_id", "inventory",
        })

    def test_read_labels_have_no_version_and_code_tail_is_preserved(self):
        scanned = catalog()
        options = {field: True for field, _ in EXCEL_READ_OPTIONS}
        body = "'唯一正文\r\n\r\n"
        code = VbaComponentText(scanned.vba.choices[0], body)
        scope = parse_sheet_scope("A1", row_count=100, column_count=20)
        sheet = SheetRead(scanned.sheets.choices[0], scope, ())
        mixed = "".join(excel_read_chunks(
            scanned, (code,), (sheet,), options,
        ))
        self.assertTrue(mixed.startswith("ZIPATCH_EXCEL_READ\n"))
        self.assertNotIn('"version"', mixed)
        self.assertEqual(mixed.count(body), 1)
        self.assertIn(body + "\n<</code:", mixed)
        self.assertTrue(build_vba_read_text(
            scanned.vba, (code,),
        ).startswith("ZIPATCH_VBA_READ\n"))
        self.assertTrue("".join(build_sheet_read_text(
            scanned.sheets, (sheet,), options,
        )).startswith("ZIPATCH_SHEET_READ\n"))

    def test_diagnostic_pending_state_follows_queue(self):
        channel = ExcelDiagnosticChannel()
        self.assertFalse(channel.has_pending_records)
        channel("第一条")
        channel.finish("结束")
        self.assertTrue(channel.has_pending_records)
        records = "".join(channel.drain())
        self.assertIn("第一条", records)
        self.assertIn("结束", records)
        self.assertFalse(channel.has_pending_records)
        self.assertTrue(channel.snapshot()[2])


class ExcelDiagnosticCompletionTests(unittest.TestCase):
    def test_completed_window_drains_tail_and_stops_timer(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            window = object.__new__(ExcelDiagnosticWindow)
            window.window = root
            window.channel = ExcelDiagnosticChannel()
            window._after = None
            window._destroyed = False
            window._last_wait_note = 0.0
            window.status = tk.StringVar(master=root)
            window.cancel_button = tk.Button(root)
            window.set_status = Mock()
            accepted = []
            window._append = lambda records: accepted.extend(records)
            for number in range(450):
                window.channel(f"记录{number}")
            window.channel.finish("最终结束")
            window._tick()
            self.assertIsNotNone(window._after)
            root.after_cancel(window._after)
            window._after = None
            window._tick()
            self.assertIsNone(window._after)
            self.assertFalse(window.channel.has_pending_records)
            content = "".join(accepted)
            self.assertIn("记录0", content)
            self.assertIn("记录449", content)
            self.assertIn("最终结束", content)
            self.assertEqual(str(window.cancel_button.cget("state")), "disabled")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
