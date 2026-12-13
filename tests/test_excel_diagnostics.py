# -*- coding: utf-8 -*-

"""诊断节流、异常传播、真实Tk复制和正式服务阶段接入回归。"""

import tempfile
import tkinter as tk
import unittest
from copy import deepcopy
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

from core.config import ConfigSaveManager
from core.constants import DEFAULT_CONFIG
from core.excel_read_selection import ExcelReadDecision
from core.file_observation import observe_file
from services.excel_read_diagnostics import (
    ExcelDiagnosticChannel, diagnostic_step,
)
from services.vba_merge_service import export_open_excel
from ui.config_editing import ConfigCommitController
from ui.excel_read_diagnostics import ExcelDiagnosticWindow
from test_excel_read_unified import FakeReader, options


class DiagnosticChannelTests(unittest.TestCase):
    def test_progress_is_throttled_but_latest_location_is_preserved(self):
        channel = ExcelDiagnosticChannel()
        channel("开始阶段")
        for number in range(100):
            channel(f"当前区域{number}", progress=True)
        self.assertEqual(len(channel.drain()), 1)
        self.assertEqual(channel.snapshot()[0], "当前区域99")

    def test_stage_events_are_not_throttled_and_order_is_preserved(self):
        channel = ExcelDiagnosticChannel()
        with diagnostic_step(channel, "样式"):
            channel("处理中", progress=True)
        records = "".join(channel.drain())
        self.assertIn("开始：样式", records)
        self.assertIn("完成：样式", records)
        self.assertLess(records.index("开始："), records.index("完成："))

    def test_failure_records_traceback_and_propagates_original_error(self):
        channel = ExcelDiagnosticChannel()
        original = ValueError("真实失败")
        with self.assertRaises(ValueError) as caught:
            with diagnostic_step(channel, "读取"):
                raise original
        self.assertIs(caught.exception, original)
        records = "".join(channel.drain())
        self.assertIn("失败：读取", records)
        self.assertIn("Traceback", records)
        self.assertIn("真实失败", records)
        self.assertNotIn("完成：读取", records)

    def test_worker_only_emits_plain_messages(self):
        channel = ExcelDiagnosticChannel()
        worker = Thread(target=lambda: channel("后台阶段"))
        worker.start()
        worker.join()
        self.assertIn("后台阶段", "".join(channel.drain()))
        channel.finish("任务结束")
        self.assertTrue(channel.snapshot()[2])

    def test_formal_service_reports_single_final_recheck_and_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            reader = FakeReader()
            channel = ExcelDiagnosticChannel()
            output = observe_file(Path(folder) / "result.txt", include_digest=True)
            with patch(
                "services.excel_read_reader.ExcelReadReader", return_value=reader,
            ):
                result = export_open_excel(
                    output,
                    select_objects=lambda catalog:
                    ExcelReadDecision((), ((0, "A1:B3"),), options()),
                    check_cancel=lambda: None, report=channel,
                )
            records = "".join(channel.drain())
            self.assertTrue(result.output_result.succeeded)
            self.assertEqual(len(reader.sheets), 1)
            self.assertEqual(reader.capture_count, 1)
            self.assertNotIn("正式发布前复核", records)
            self.assertNotIn("输出生成前复核", records)
            self.assertIn("完整成果正式发布及核验", records)
            for label in (
                "首次读取工作表",
                "采集保护与一次内存快照获取",
                "生成阅读文本",
                "释放本线程Excel引用",
            ):
                self.assertIn(label, records)


class DiagnosticWindowTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.commits = ConfigCommitController(
            self.root,
            ConfigSaveManager(
                deepcopy(DEFAULT_CONFIG),
                path=Path(temporary.name) / "config.json",
                needs_write=True,
            ),
        )
        self.channel = ExcelDiagnosticChannel()
        self.cancelled = Event()
        self.window = ExcelDiagnosticWindow(
            self.root, self.commits, self.channel,
            self.cancelled.set, lambda text: None,
        )

    def test_one_click_copies_queued_records_and_latest_position(self):
        self.channel("阶段开始")
        self.channel("当前R7C3 / NumberFormat", progress=True)
        with (
            patch.object(self.window.window, "clipboard_clear") as clear,
            patch.object(self.window.window, "clipboard_append") as append,
        ):
            self.window.text._copy_all_button.invoke()
        clear.assert_called_once_with()
        content = append.call_args.args[0]
        self.assertIn("阶段开始", content)
        self.assertIn("当前R7C3 / NumberFormat", content)
        self.assertIn("复制时最新位置", content)
        self.assertTrue(content.endswith("\n"))

    def test_hide_is_not_cancel_and_window_has_no_modal_grab(self):
        self.assertIsNone(self.root.grab_current())
        self.window.hide()
        self.assertFalse(self.cancelled.is_set())
        self.window.show()
        self.assertFalse(self.cancelled.is_set())
        self.window.request_cancel()
        self.assertTrue(self.cancelled.is_set())

    def test_hidden_window_still_consumes_logs_and_updates_status(self):
        self.window.destroy()
        # 依附窗口的显示必须在真实可见父窗口及映射事件完成后验证。
        self.root.geometry("1180x800")
        self.root.deiconify()
        self.root.update()
        statuses = []
        self.window = ExcelDiagnosticWindow(
            self.root, self.commits, self.channel,
            self.cancelled.set, statuses.append, visible=False,
        )
        self.channel("隐藏时的真实阶段")
        # 通过正式定时消费链验证日志和状态，不直接替测试追加正文。
        self.root.after(250, self.root.quit)
        self.root.mainloop()
        self.assertEqual(self.window.window.state(), "withdrawn")
        self.assertIn(
            "隐藏时的真实阶段", self.window.text.get("1.0", "end-1c"),
        )
        self.assertTrue(any(
            "隐藏时的真实阶段" in status for status in statuses
        ))
        self.assertFalse(self.cancelled.is_set())
        self.window.show()
        self.root.update()
        self.assertNotEqual(self.window.window.state(), "withdrawn")
        self.assertTrue(self.window.window.winfo_ismapped())

    def test_destroy_removes_own_timer(self):
        pending = self.window._after
        self.assertIsNotNone(pending)
        self.window.destroy()
        self.assertIsNone(self.window._after)
        remaining = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        self.assertNotIn(pending, remaining)


if __name__ == "__main__":
    unittest.main(verbosity=2)
