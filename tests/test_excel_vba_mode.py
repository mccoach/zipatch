# -*- coding: utf-8 -*-

"""现行统一读取器的工程及组件复核；不恢复独立VBA读取器。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from services.excel_read_reader import ExcelReadReader
from services.excel_vba_reader import VBA_DESIGN_MODE, require_vba_design_state


class ExcelVbaModeTests(unittest.TestCase):
    def reader_and_workbook(self):
        component = SimpleNamespace(Name="ThisWorkbook", Type=100)
        project = SimpleNamespace(
            Mode=2, Protection=0, VBComponents=[component],
        )
        workbook = SimpleNamespace(VBProject=project)
        reader = object.__new__(ExcelReadReader)
        reader._identity = id
        reader.check_workbook = Mock(return_value=workbook)
        reader._code_bindings = [{
            "project": project,
            "project_id": id(project),
            "inventory": ((component.Name, component.Type, id(component)),),
        }]
        return reader, workbook

    def test_design_mode_constant_and_acceptance(self):
        self.assertEqual(VBA_DESIGN_MODE, 2)
        project = SimpleNamespace(Mode=2, Protection=0)
        require_vba_design_state(project)
        self.assertEqual((project.Mode, project.Protection), (2, 0))

    def test_running_break_unknown_and_protected_are_rejected_without_mutation(self):
        for mode, protection in ((0, 0), (1, 0), (99, 0), (2, 1)):
            project = SimpleNamespace(Mode=mode, Protection=protection)
            with self.subTest(mode=mode, protection=protection):
                with self.assertRaises(ValueError):
                    require_vba_design_state(project)
                self.assertEqual((project.Mode, project.Protection), (mode, protection))

    def test_capture_accepts_fixed_design_project(self):
        reader, _ = self.reader_and_workbook()
        reader._check_capture_objects((0,), {0})
        reader.check_workbook.assert_called_once_with(0)

    def test_capture_rejects_state_changes(self):
        for mode, protection in ((0, 0), (1, 0), (99, 0), (2, 1)):
            with self.subTest(mode=mode, protection=protection):
                reader, workbook = self.reader_and_workbook()
                workbook.VBProject.Mode = mode
                workbook.VBProject.Protection = protection
                with self.assertRaises(ValueError):
                    reader._check_capture_objects((0,), {0})

    def test_closed_workbook_rejection_propagates_from_shared_owner(self):
        reader, _ = self.reader_and_workbook()
        original = ValueError("原工作簿已关闭")
        reader.check_workbook.side_effect = original
        with self.assertRaises(ValueError) as caught:
            reader._check_capture_objects((0,), {0})
        self.assertIs(caught.exception, original)

    def test_project_replacement_is_rejected(self):
        reader, workbook = self.reader_and_workbook()
        workbook.VBProject = SimpleNamespace(Mode=2, Protection=0)
        with self.assertRaisesRegex(ValueError, "工程身份变化"):
            reader._check_capture_objects((0,), {0})

    def test_component_replacement_is_rejected(self):
        reader, workbook = self.reader_and_workbook()
        workbook.VBProject.VBComponents[:] = [
            SimpleNamespace(Name="ThisWorkbook", Type=100),
        ]
        with self.assertRaisesRegex(ValueError, "组件清单或身份变化"):
            reader._check_capture_objects((0,), {0})

    def test_sheet_only_capture_does_not_access_vba_project(self):
        reader, _ = self.reader_and_workbook()

        class Workbook:
            @property
            def VBProject(self):
                raise AssertionError("纯工作表复核不得读取VBA工程")

        reader.check_workbook.return_value = Workbook()
        reader._check_capture_objects((0,), set())
        reader.check_workbook.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)