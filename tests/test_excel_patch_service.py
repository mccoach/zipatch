# -*- coding: utf-8 -*-

"""原生执行协调的模拟契约；不证明Excel外部接口真实行为。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.excel_patch import parse_excel_patch
from services.excel_patch_service import (
    ExcelPatchExecutionError, _run,
)


BOUNDARY = "ZIPATCH_BOUNDARY_SERVICE_TEST_20261208222500_K3M7R9Q2"


class NativeError(Exception):
    pass


class CodeModule:
    def __init__(self, text=""):
        self.text = text
        self.calls = []
        self.fail_insert = False

    @property
    def CountOfLines(self):
        if not self.text:
            return 0
        return len(self.text.replace("\r\n", "\n").splitlines())

    def Lines(self, start, count):
        return self.text

    def DeleteLines(self, start, count):
        self.calls.append(("delete", start, count))
        self.text = ""

    def InsertLines(self, start, text):
        self.calls.append(("insert", start, text))
        if self.fail_insert:
            raise NativeError("模拟插入失败")
        self.text = text


class Component:
    def __init__(self, name, kind, text=""):
        self.Name = name
        self.Type = kind
        self.CodeModule = CodeModule(text)


class Components:
    def __init__(self, members):
        self.members = list(members)

    def __iter__(self):
        return iter(self.members)

    def Item(self, name):
        return next(member for member in self.members if member.Name == name)


class Books:
    def __init__(self, book):
        self.book = book

    @property
    def Count(self):
        return 1

    def Item(self, number):
        return self.book


class Book:
    def __init__(self, path, components):
        self.FullName = str(path)
        self.ReadOnly = False
        self.VBASigned = False
        self.HasVBProject = True
        self.FileFormat = 52
        self.VBProject = SimpleNamespace(
            Protection=0, Mode=2, VBComponents=Components(components),
        )
        self.Worksheets = []
        self.backups = []
        self.save_calls = 0

    def SaveCopyAs(self, path):
        self.backups.append(path)
        Path(path).write_bytes(b"SIMULATED_WORKBOOK_COPY")

    def Save(self):
        self.save_calls += 1
        raise AssertionError("普通修改不得自动保存")


class Application:
    def __init__(self, book):
        self.Interactive = True
        self.Ready = True
        self.CalculationState = 0
        self.Workbooks = Books(book)


class Session:
    com_error = NativeError

    def __init__(self, application):
        self._applications = [(application, id(application), 123)]

    def _identity(self, native):
        return id(native)

    def _discover_applications(self, check_cancel):
        check_cancel()


def operation(kind, identifier, name, component_kind="standard", **fields):
    head = f'---OP {kind} id="{identifier}" kind="{component_kind}"'
    if "count" in fields:
        head += f' count="{fields.pop("count")}"'
    text = head + "\n---COMPONENT\n" + name + "\n" + BOUNDARY + "\n"
    labels = {
        "code": "CODE", "old": "OLD", "new": "NEW",
        "new_name": "NEW_NAME",
    }
    for field, value in fields.items():
        text += "---" + labels[field] + "\n" + value + "\n" + BOUNDARY + "\n"
    return text + "---END_OP\n"


def package(path, operations):
    return parse_excel_patch(
        f'<<ZIPATCH_EXCEL_V1 boundary="{BOUNDARY}">>\n'
        "---WORKBOOK\n" + str(path) + "\n" + BOUNDARY + "\n"
        + operations + "<</ZIPATCH_EXCEL_V1>>\n"
    )


class ExcelPatchServiceTests(unittest.TestCase):
    def environment(self, folder, components):
        path = Path(folder) / "sample.xlsm"
        path.write_bytes(b"ORIGINAL")
        book = Book(path, components)
        application = Application(book)
        book.Application = application
        return path, book, application, Session(application)

    def run_task(self, session, patch_value, execute=True, confirm=True):
        return _run(
            session, patch_value, execute,
            lambda report: confirm, lambda: None, lambda message: None,
        )

    def test_two_existing_components_execute_without_old_code_recheck(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Component("Module1", 1, "old1")
            second = Component("Module2", 1, "old2")
            path, book, app, session = self.environment(folder, [first, second])
            result = self.run_task(session, package(path,
                operation("replace_code", "op001", "Module1", code="new1")
                + operation("replace_code", "op002", "Module2", code="new2")
            ))
            self.assertTrue(result.executed)
            self.assertEqual(first.CodeModule.text, "new1")
            self.assertEqual(second.CodeModule.text, "new2")
            self.assertEqual(len(book.backups), 1)
            self.assertEqual(book.save_calls, 0)
            self.assertTrue(app.Interactive)

    def test_original_empty_component_is_not_compared_after_insert(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "")
            path, book, app, session = self.environment(folder, [component])
            result = self.run_task(session, package(path,
                operation("replace_code", "op001", "Module1", code="new")
            ))
            self.assertTrue(result.executed)
            self.assertEqual(component.CodeModule.calls, [("insert", 1, "new")])
            self.assertTrue(app.Interactive)

    def test_clear_code_is_modification_and_does_not_remove_component(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])
            result = self.run_task(session, package(path,
                operation("replace_code", "op001", "Module1", code="")
            ))
            self.assertTrue(result.executed)
            self.assertEqual(component.CodeModule.text, "")
            self.assertEqual(list(book.VBProject.VBComponents), [component])
            self.assertTrue(app.Interactive)

    def test_insert_failure_stops_second_component_and_restores_interactive(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Component("Module1", 1, "old1")
            first.CodeModule.fail_insert = True
            second = Component("Module2", 1, "old2")
            path, book, app, session = self.environment(folder, [first, second])
            with self.assertRaises(ExcelPatchExecutionError) as caught:
                self.run_task(session, package(path,
                    operation("replace_code", "op001", "Module1", code="new1")
                    + operation("replace_code", "op002", "Module2", code="new2")
                ))
            self.assertEqual(first.CodeModule.text, "")
            self.assertEqual(second.CodeModule.text, "old2")
            self.assertEqual(second.CodeModule.calls, [])
            self.assertIn("插入完整代码", str(caught.exception))
            self.assertEqual(len(book.backups), 1)
            self.assertEqual(book.save_calls, 0)
            self.assertTrue(app.Interactive)

    def test_readback_difference_is_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])

            def changed_insert(start, text):
                component.CodeModule.text = "DIFFERENT"

            component.CodeModule.InsertLines = changed_insert
            with self.assertRaisesRegex(ExcelPatchExecutionError, "回读物理行"):
                self.run_task(session, package(path,
                    operation("replace_code", "op001", "Module1", code="new")
                ))
            self.assertTrue(app.Interactive)
            self.assertEqual(book.save_calls, 0)

    def test_preview_does_not_backup_or_write(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])
            result = self.run_task(session, package(path,
                operation("replace_code", "op001", "Module1", code="new")
            ), execute=False)
            self.assertFalse(result.executed)
            self.assertEqual(book.backups, [])
            self.assertEqual(component.CodeModule.calls, [])
            self.assertTrue(app.Interactive)

    def test_confirmation_cancel_does_not_backup_or_write(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])
            result = self.run_task(session, package(path,
                operation("replace_code", "op001", "Module1", code="new")
            ), confirm=False)
            self.assertFalse(result.executed)
            self.assertEqual(book.backups, [])
            self.assertEqual(component.CodeModule.calls, [])
            self.assertTrue(app.Interactive)

    def test_unverified_userform_rename_stops_before_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Form1", 3)
            path, book, app, session = self.environment(folder, [component])
            with self.assertRaisesRegex(ExcelPatchExecutionError, "禁止整包执行"):
                self.run_task(session, package(path,
                    operation(
                        "rename_component", "op001", "Form1",
                        "userform", new_name="Form2",
                    )
                ))
            self.assertEqual(book.backups, [])
            self.assertEqual(component.Name, "Form1")
            self.assertTrue(app.Interactive)

    def test_external_code_change_during_confirmation_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])

            def confirm(report):
                component.CodeModule.text = "EXTERNAL"
                return True

            with self.assertRaisesRegex(ExcelPatchExecutionError, "偏离预演基线"):
                _run(
                    session,
                    package(path, operation(
                        "replace_code", "op001", "Module1", code="new",
                    )),
                    True, confirm, lambda: None, lambda message: None,
                )
            self.assertEqual(book.backups, [])
            self.assertEqual(component.CodeModule.calls, [])
            self.assertTrue(app.Interactive)

    def test_backup_collision_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            component = Component("Module1", 1, "old")
            path, book, app, session = self.environment(folder, [component])
            existing = Path(folder) / "sample_20261208222500.xlsm"
            existing.write_bytes(b"KEEP")
            fixed_time = SimpleNamespace(
                now=lambda: SimpleNamespace(
                    strftime=lambda expression: "20261208222500",
                ),
            )
            with patch("services.excel_patch_service.datetime", fixed_time):
                with self.assertRaisesRegex(ExcelPatchExecutionError, "同秒备份"):
                    self.run_task(session, package(path,
                        operation("replace_code", "op001", "Module1", code="new")
                    ))
            self.assertEqual(existing.read_bytes(), b"KEEP")
            self.assertEqual(book.backups, [])
            self.assertEqual(component.CodeModule.calls, [])
            self.assertTrue(app.Interactive)


if __name__ == "__main__":
    unittest.main(verbosity=2)
