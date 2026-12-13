# -*- coding: utf-8 -*-

"""Excel专属协议和原组件成果契约；不连接Excel。"""

import unittest

from core.excel_patch import (
    build_excel_plan, code_lines, parse_excel_patch,
)


BOUNDARY = "ZIPATCH_BOUNDARY_TEST_20261208221500_K7M9R3A2"


def package(operations):
    return (
        f'<<ZIPATCH_EXCEL_V1 boundary="{BOUNDARY}">>\n'
        "---WORKBOOK\nE:\\测试\\副本.xlsm\n" + BOUNDARY + "\n"
        + operations + "<</ZIPATCH_EXCEL_V1>>\n"
    )


def operation(kind, identifier, component="Module1", component_kind="standard", **fields):
    count = fields.pop("count", None)
    head = f'---OP {kind} id="{identifier}" kind="{component_kind}"'
    if count is not None:
        head += f' count="{count}"'
    result = head + "\n---COMPONENT\n" + component + "\n" + BOUNDARY + "\n"
    labels = {
        "code": "CODE", "old": "OLD", "new": "NEW",
        "new_name": "NEW_NAME", "start_marker": "START_MARKER",
        "end_marker": "END_MARKER",
    }
    for field, value in fields.items():
        result += "---" + labels[field] + "\n" + value + "\n" + BOUNDARY + "\n"
    return result + "---END_OP\n"


class ExcelPatchContractTests(unittest.TestCase):
    def test_empty_document_code_is_modification_not_deletion(self):
        patch = parse_excel_patch(package(operation(
            "replace_code", "op001", "Sheet1", "document", code="",
        )))
        plan = build_excel_plan(patch, {"Sheet1": 100}, {"Sheet1": "old"}, {"Sheet1": "表"})
        self.assertEqual(plan[0].final_code, "")
        self.assertFalse(plan[0].delete)

    def test_document_delete_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_excel_patch(package(operation(
                "delete_component", "op001", "Sheet1", "document",
            )))

    def test_userform_delete_is_allowed(self):
        patch = parse_excel_patch(package(operation(
            "delete_component", "op001", "Form1", "userform",
        )))
        plan = build_excel_plan(patch, {"Form1": 3}, {}, {})
        self.assertTrue(plan[0].delete)

    def test_disjoint_replacements_share_original(self):
        patch = parse_excel_patch(package(
            operation("replace_exact", "op001", old="AAA", new="BBB", count=1)
            + operation("replace_exact", "op002", old="CCC", new="DDD", count=1)
        ))
        plan = build_excel_plan(patch, {"Module1": 1}, {"Module1": "AAA\nCCC"}, {})
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0].final_code, "BBB\r\nDDD")

    def test_replacement_cannot_depend_on_previous_output(self):
        patch = parse_excel_patch(package(
            operation("replace_exact", "op001", old="AAA", new="BBB", count=1)
            + operation("replace_exact", "op002", old="BBB", new="CCC", count=1)
        ))
        with self.assertRaises(ValueError):
            build_excel_plan(patch, {"Module1": 1}, {"Module1": "AAA"}, {})

    def test_overlapping_original_ranges_rejected(self):
        patch = parse_excel_patch(package(
            operation("replace_exact", "op001", old="ABC", new="", count=1)
            + operation("replace_exact", "op002", old="BCD", new="", count=1)
        ))
        with self.assertRaises(ValueError):
            build_excel_plan(patch, {"Module1": 1}, {"Module1": "ABCD"}, {})

    def test_entire_and_partial_cannot_mix(self):
        patch = parse_excel_patch(package(
            operation("replace_code", "op001", code="new")
            + operation("replace_exact", "op002", old="old", new="new", count=1)
        ))
        with self.assertRaises(ValueError):
            build_excel_plan(patch, {"Module1": 1}, {"Module1": "old"}, {})

    def test_sheet_label_uses_original_code_name(self):
        patch = parse_excel_patch(package(operation(
            "rename_sheet", "op001", "Sheet1", "document", new_name="报表",
        )))
        plan = build_excel_plan(patch, {"Sheet1": 100}, {}, {"Sheet1": "Sheet"})
        self.assertEqual(plan[0].sheet_name, "报表")

    def test_workbook_document_is_not_sheet(self):
        patch = parse_excel_patch(package(operation(
            "rename_sheet", "op001", "BookCode", "document", new_name="报表",
        )))
        with self.assertRaises(ValueError):
            build_excel_plan(patch, {"BookCode": 100}, {}, {})

    def test_name_swap_and_add_collision_rejected(self):
        patch = parse_excel_patch(package(operation(
            "rename_component", "op001", new_name="Module2",
        )))
        with self.assertRaises(ValueError):
            build_excel_plan(patch, {"Module1": 1, "Module2": 1}, {}, {})

    def test_terminal_separator_is_not_extra_blank_line(self):
        self.assertEqual(code_lines("a\r\n"), code_lines("a"))
        self.assertNotEqual(code_lines("a\r\n\r\n"), code_lines("a"))
        self.assertEqual(code_lines(""), ())

    def test_truncation_duplicate_id_and_unknown_op_rejected(self):
        source = package(operation("replace_code", "op001", code="new"))
        with self.assertRaises(ValueError):
            parse_excel_patch(source.replace("<</ZIPATCH_EXCEL_V1>>", ""))
        with self.assertRaises(ValueError):
            parse_excel_patch(package(
                operation("replace_code", "op001", code="a")
                + operation("replace_code", "op001", code="b")
            ))
        with self.assertRaises(ValueError):
            parse_excel_patch(source.replace("replace_code", "delete_workbook"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
