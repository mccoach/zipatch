# -*- coding: utf-8 -*-

"""Excel 原生候选发现回归；替换窗口及 COM 依赖，不冒充版本实测。"""

import unittest
from types import SimpleNamespace

from services.excel_native_session import ExcelNativeSession


class FakeComError(Exception):
    pass


class FakeWindowError(Exception):
    pass


class FakeGui:
    def __init__(self, roots, children, classes):
        self.roots = roots
        self.children = children
        self.classes = classes

    def EnumWindows(self, callback, context):
        for hwnd in self.roots:
            callback(hwnd, context)

    def EnumChildWindows(self, hwnd, callback, context):
        for child in self.children.get(hwnd, ()):
            callback(child, context)

    def GetClassName(self, hwnd):
        return self.classes[hwnd]


class ExcelVbaDiscoveryTests(unittest.TestCase):
    def reader(self, roots, children, pids, outcomes, identities=None):
        classes = {root: "XLMAIN" for root in roots}
        for descendants in children.values():
            for child in descendants:
                classes[child] = "EXCEL7"

        reader = object.__new__(ExcelNativeSession)
        reader.gui = FakeGui(roots, children, classes)
        reader.process = SimpleNamespace(
            GetWindowThreadProcessId=lambda hwnd: (123, pids[hwnd]),
        )
        reader.com_error = FakeComError
        reader.window_error = FakeWindowError
        reader._applications = []
        reader._identity = (
            identities if identities is not None else lambda obj: id(obj)
        )
        attempted = []

        def native(hwnd):
            attempted.append(hwnd)
            outcome = outcomes[hwnd]
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(Application=outcome)

        reader._native_window = native
        reader._test_attempted = attempted
        return reader

    def discover(self, reader):
        reader._discover_applications(lambda: None)

    def test_actual_same_process_auxiliary_root_is_not_failure(self):
        application = object()
        reader = self.reader(
            roots=(200140, 265688),
            children={200140: (265166,), 265688: ()},
            pids={200140: 36592, 265688: 36592},
            outcomes={265166: application},
        )
        self.discover(reader)
        self.assertEqual(len(reader._applications), 1)
        found, _, process_id = reader._applications[0]
        self.assertIs(found, application)
        self.assertEqual(process_id, 36592)
        self.assertEqual(reader._test_attempted, [265166])

    def test_auxiliary_root_before_workbook_root_is_not_failure(self):
        application = object()
        reader = self.reader(
            roots=(265688, 200140),
            children={265688: (), 200140: (265166,)},
            pids={265688: 36592, 200140: 36592},
            outcomes={265166: application},
        )
        self.discover(reader)
        self.assertEqual(len(reader._applications), 1)

    def test_multiple_processes_preserve_application_ownership(self):
        first, second = object(), object()
        reader = self.reader(
            roots=(10, 20),
            children={10: (11,), 20: (21,)},
            pids={10: 100, 20: 200},
            outcomes={11: first, 21: second},
        )
        self.discover(reader)
        self.assertEqual(
            tuple(pid for _, _, pid in reader._applications), (100, 200),
        )
        self.assertIs(reader._applications[0][0], first)
        self.assertIs(reader._applications[1][0], second)

    def test_duplicate_com_identity_is_not_duplicate_application(self):
        first_wrapper, second_wrapper = object(), object()
        reader = self.reader(
            roots=(10, 20),
            children={10: (11,), 20: (21,)},
            pids={10: 100, 20: 100},
            outcomes={11: first_wrapper, 21: second_wrapper},
            identities=lambda obj: "same COM IUnknown",
        )
        self.discover(reader)
        self.assertEqual(len(reader._applications), 1)
        self.assertEqual(reader._test_attempted, [11, 21])

    def test_failed_candidate_can_use_another_same_process_candidate(self):
        for failure in (OSError("native failed"), FakeComError("COM failed")):
            with self.subTest(failure=type(failure).__name__):
                application = object()
                reader = self.reader(
                    roots=(10, 20),
                    children={10: (11,), 20: (21,)},
                    pids={10: 100, 20: 100},
                    outcomes={11: failure, 21: application},
                )
                self.discover(reader)
                self.assertEqual(len(reader._applications), 1)
                self.assertIs(reader._applications[0][0], application)

    def test_unresolved_process_rejects_scan_after_other_process_attempted(self):
        reader = self.reader(
            roots=(10, 20),
            children={10: (), 20: (21,)},
            pids={10: 100, 20: 200},
            outcomes={21: object()},
        )
        with self.assertRaisesRegex(OSError, "PID=100"):
            self.discover(reader)
        self.assertEqual(reader._test_attempted, [21])

    def test_all_native_failures_are_reported(self):
        reader = self.reader(
            roots=(10,),
            children={10: (11, 12)},
            pids={10: 100},
            outcomes={
                11: OSError("first native failure"),
                12: FakeComError("second native failure"),
            },
        )
        with self.assertRaises(OSError) as caught:
            self.discover(reader)
        message = str(caught.exception)
        self.assertIn("first native failure", message)
        self.assertIn("second native failure", message)
        self.assertIn("不发布其他实例的通过子集", message)
        self.assertEqual(reader._applications, [])

    def test_no_roots_returns_no_applications(self):
        reader = self.reader((), {}, {}, {})
        self.discover(reader)
        self.assertEqual(reader._applications, [])
        self.assertEqual(reader._test_attempted, [])


if __name__ == "__main__":
    unittest.main()
