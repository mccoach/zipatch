# -*- coding: utf-8 -*-

"""复用、一次定位、报告及协议目标隔离；不连接Excel。"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import core.excel_patch as excel_core
from core.excel_patch import parse_excel_patch
from panels.excel_patch_panel import ExcelPatchPanel
from panels.patch_panel import PatchPanel
from services.excel_patch_reporter import prepare_excel_preview
from services.patch_protocol_doc_sync import (
    apply_protocol_doc_update, preview_protocol_doc_update,
)
from ui.patch_interaction import (
    PatchInteraction, format_failure_summary, format_grouped_operations,
)
from ui.patch_op_selection import locate_op_selection


BOUNDARY = "ZIPATCH_BOUNDARY_REUSE_TEST_20261208232500_K7M9R3Q2"


def operation(kind, identifier, name="Module1", component_kind="standard", **fields):
    count = fields.pop("count", None)
    text = f'---OP {kind} id="{identifier}" kind="{component_kind}"'
    if count is not None:
        text += f' count="{count}"'
    text += "\n---COMPONENT\n" + name + "\n" + BOUNDARY + "\n"
    labels = {"code": "CODE", "old": "OLD", "new": "NEW", "new_name": "NEW_NAME"}
    for field, value in fields.items():
        text += "---" + labels[field] + "\n" + value + "\n" + BOUNDARY + "\n"
    return text + "---END_OP\n"


def package(operations):
    return (
        f'<<ZIPATCH_EXCEL_V1 boundary="{BOUNDARY}">>\n'
        "---WORKBOOK\nE:\\测试\\副本.xlsm\n" + BOUNDARY + "\n"
        + operations + "<</ZIPATCH_EXCEL_V1>>\n"
    )


class ReuseTests(unittest.TestCase):
    def test_both_pages_use_same_result_and_clear_methods(self):
        for name in (
            "clear_all", "display_result", "accept_result_control",
            "result_section", "finish_result",
        ):
            self.assertIs(getattr(PatchPanel, name), getattr(PatchInteraction, name))
            self.assertIs(getattr(ExcelPatchPanel, name), getattr(PatchInteraction, name))

    def test_exact_location_is_once_per_op_across_single_and_global_checks(self):
        value = parse_excel_patch(package(
            operation("replace_exact", "op001", old="AAA", new="BBB", count=1)
            + operation("replace_exact", "op002", old="CCC", new="DDD", count=1)
        ))
        with patch(
            "core.excel_patch.locate_exact", wraps=excel_core.locate_exact,
        ) as locate:
            preview = prepare_excel_preview(
                value, {"Module1": 1}, {"Module1": "AAA\nCCC"}, {}, 123,
            )
        self.assertEqual(locate.call_count, 2)
        self.assertEqual(preview.failed_count, 0)
        self.assertEqual(preview.plans[0].final_code, "BBB\r\nDDD")

    def test_overlapping_single_successes_are_globally_rejected(self):
        value = parse_excel_patch(package(
            operation("replace_exact", "op001", old="ABC", new="x", count=1)
            + operation("replace_exact", "op002", old="BCD", new="y", count=1)
        ))
        preview = prepare_excel_preview(
            value, {"Module1": 1}, {"Module1": "ABCD"}, {}, 123,
        )
        self.assertTrue(all(c.ok for c in preview.check_results))
        self.assertEqual(len(preview.global_checks), 1)
        self.assertIn("最终可执行 OP：0", preview.preview_text)

    def test_each_failed_op_has_locator(self):
        value = parse_excel_patch(package(
            operation("replace_exact", "op001", old="missing1", new="a", count=1)
            + operation("replace_exact", "op002", old="missing2", new="b", count=1)
        ))
        preview = prepare_excel_preview(
            value, {"Module1": 1}, {"Module1": "old"}, {}, 123,
        )
        self.assertEqual(preview.failed_count, 2)
        for identifier in ("op001", "op002"):
            self.assertIn('id="' + identifier + '"', preview.preview_text)

    def test_shared_summary_uses_excel_records(self):
        value = parse_excel_patch(package(operation(
            "replace_code", "op001", code="Option Explicit",
        )))
        preview = prepare_excel_preview(
            value, {"Module1": 1}, {"Module1": ""}, {}, 123,
        )
        text = format_grouped_operations(preview.summary)
        self.assertIn("组件记录 1 条", text)
        self.assertIn("副本.xlsm :: Module1", text)

    def test_shared_failure_overview_does_not_modify_full_reason(self):
        check = SimpleNamespace(
            ok=False, op_type="replace_exact", op_id="op001",
            path="Module1", message="x" * 500,
        )
        text = format_failure_summary((check,), ("拒绝",), object_label="组件")
        self.assertIn("完整原因", text)
        self.assertEqual(len(check.message), 500)

    def test_excel_op_selection_consumes_parser_ranges(self):
        source = package(operation(
            "replace_code", "op001",
            code='\' ---OP delete_component id="fake"',
        ))
        parsed = parse_excel_patch(source)
        self.assertEqual(len(parsed.op_ranges), 1)
        _, start, end = parsed.op_ranges[0]
        self.assertEqual(
            locate_op_selection(source, start=start, op_ranges=parsed.op_ranges),
            (start, end),
        )

    def test_userform_structure_remains_blocked(self):
        value = parse_excel_patch(package(operation(
            "rename_component", "op001", "Form1", "userform", new_name="Form2",
        )))
        preview = prepare_excel_preview(value, {"Form1": 3}, {}, {}, 123)
        self.assertTrue(preview.check_results[0].ok)
        self.assertEqual(preview.failed_count, 1)

    def test_protocol_update_targets_are_isolated(self):
        for kind in ("text", "excel"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder)
                source = directory / "source.md"
                text_target = directory / "patch_protocol_doc.py"
                excel_target = directory / "excel_protocol_doc.py"
                source.write_text("# Updated protocol\n", encoding="utf-8")
                text_target.write_bytes(b"# TEXT KEEP\n")
                excel_target.write_bytes(b"# EXCEL KEEP\n")
                untouched = excel_target if kind == "text" else text_target
                before = untouched.read_bytes()
                with (
                    patch("services.patch_protocol_doc_sync.TARGET_MODULE_PATH", text_target),
                    patch("services.patch_protocol_doc_sync.EXCEL_TARGET_MODULE_PATH", excel_target),
                    patch(
                        "services.patch_protocol_doc_sync.get_patch_protocol_doc",
                        return_value=SimpleNamespace(content="OLD"),
                    ),
                ):
                    preview = preview_protocol_doc_update(source, doc_kind=kind)
                    receipt = apply_protocol_doc_update(preview)
                self.assertTrue(receipt.succeeded)
                self.assertEqual(untouched.read_bytes(), before)

    def test_unknown_protocol_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            preview_protocol_doc_update("unused.md", doc_kind="unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)