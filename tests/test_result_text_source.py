# -*- coding: utf-8 -*-

"""结果行生成、三个页面记录源和原样复制的直接回归。"""

import tempfile
import tkinter as tk
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.config import ConfigSaveManager, load_user_config
from core.constants import DEFAULT_CONFIG
from core.result_text import (
    append_result_record, build_result_section,
    render_result_lines, render_result_text,
)
from panels.patch_panel import PatchPanel
from panels.restore_panel import RestorePanel
from panels.backup_restore_panel import BackupRestorePanel
from ui.config_editing import ConfigCommitController
from ui.dialogs import create_managed_text_box


class ResultTextSourceTests(unittest.TestCase):
    def test_each_information_line_has_one_ending_without_leading_newline(self):
        self.assertEqual(
            render_result_lines(("第一行", "第二行", "第三行")),
            "第一行\n第二行\n第三行\n",
        )

    def test_existing_endings_do_not_create_extra_blank_lines(self):
        self.assertEqual(
            render_result_lines(("第一行\n", "第二行\r\n", "第三行\r")),
            "第一行\n第二行\n第三行\n",
        )

    def test_explicit_blank_lines_and_spaces_are_preserved(self):
        self.assertEqual(
            render_result_lines(("第一行", "", "  内容  \n\n")),
            "第一行\n\n  内容  \n\n",
        )

    def test_result_rendering_is_idempotent(self):
        for source in ("", "内容", "内容\n", "内容\r\n\r\n", "一\r二\n三"):
            with self.subTest(source=source):
                generated = render_result_text(source)
                self.assertEqual(render_result_text(generated), generated)
                if generated:
                    self.assertTrue(generated.endswith("\n"))

    def test_record_append_has_no_initial_blank_and_no_joined_lines(self):
        first = build_result_section("第一次", "信息一")
        self.assertFalse(first.startswith("\n"))
        self.assertTrue(first.endswith("信息一\n"))
        second = build_result_section("第二次", "信息二\n")
        history = append_result_record(first, second)
        self.assertIn("信息一\n\n" + "=" * 60, history)
        self.assertTrue(history.endswith("信息二\n"))
        self.assertEqual(append_result_record("", first), first)

    def test_patch_and_split_use_same_section_contract(self):
        for panel_type in (PatchPanel, RestorePanel):
            with self.subTest(panel=panel_type.__name__):
                section = panel_type.result_section(
                    SimpleNamespace(), "测试", "内容", {},
                )
                self.assertFalse(section.startswith("\n"))
                self.assertTrue(section.endswith("内容\n"))

    def test_three_pages_accept_exact_result_tail(self):
        for panel_type in (PatchPanel, RestorePanel, BackupRestorePanel):
            with self.subTest(panel=panel_type.__name__):
                class Commits:
                    operation_depth = 0

                    def read_text(self, widget, *, preserve_trailing_newlines):
                        self.preserve = preserve_trailing_newlines
                        return "结果\n\n"

                    def submit_values(self, config, values, root):
                        self.values = values
                        return SimpleNamespace(request_satisfied=True)

                commits = Commits()
                panel = SimpleNamespace(
                    commits=commits, result_text=object(), cfg={}, root=None,
                )
                self.assertTrue(panel_type.accept_result_control(panel))
                self.assertTrue(commits.preserve)
                self.assertEqual(commits.values["last_result_text"], "结果\n\n")

    def test_result_tail_survives_configuration_save_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config = deepcopy(DEFAULT_CONFIG)
            manager = ConfigSaveManager(config, path=path, needs_write=True)
            result = build_result_section("测试", "结果")
            for page in ("patch", "restore", "backup_restore"):
                manager.accept(config[page], {"last_result_text": result})
            self.assertTrue(manager.save(include_session=True).persisted)
            loaded, _ = load_user_config(path)
            for page in ("patch", "restore", "backup_restore"):
                self.assertEqual(loaded[page]["last_result_text"], result)


class ResultCopyTests(unittest.TestCase):
    def test_copy_uses_original_result_newline_without_copy_specific_option(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        try:
            with tempfile.TemporaryDirectory() as directory:
                config = deepcopy(DEFAULT_CONFIG)
                commits = ConfigCommitController(
                    root, ConfigSaveManager(
                        config, path=Path(directory) / "config.json",
                        needs_write=True,
                    ),
                )
                frame = tk.Frame(root)
                frame.pack(fill="both", expand=True)
                generated = build_result_section("测试", "结果")
                text = create_managed_text_box(
                    frame, "结果", generated, readonly=True,
                    commits=commits, enable_favorites=False,
                    enable_copy=True, enable_clear=False,
                )
                with (
                    patch.object(text, "clipboard_clear") as clear,
                    patch.object(text, "clipboard_append") as append,
                ):
                    text._copy_all_button.invoke()
                clear.assert_called_once_with()
                append.assert_called_once_with(generated)
                self.assertEqual(text.get("1.0", "end-1c"), generated)
                self.assertTrue(generated.endswith("\n"))
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
