# -*- coding: utf-8 -*-

"""样式分层、同行范围及规则完整性；只消费普通快照，不连接Excel。"""

import json
import unittest
from copy import deepcopy
from dataclasses import replace

from core.excel_sheet_export import SheetRead, build_sheet_read_text
from core.excel_sheet_text import parse_sheet_scope
from test_excel_read_unified import sample_catalog, options


class FormatPresentationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = sample_catalog()
        self.choice = self.catalog.sheets.choices[0]
        self.scope = self.region("A1:D5")

    def region(self, expression):
        return parse_sheet_scope(
            expression, row_count=self.choice.row_count,
            column_count=self.choice.column_count,
        )

    def style(self, *, alignment=-4131, bold=False):
        return {
            "Font": {"Name": "微软雅黑", "Size": 11, "Bold": bold, "Color": 0},
            "Alignment": {
                "HorizontalAlignment": alignment,
                "VerticalAlignment": -4108,
                "WrapText": True,
            },
            "Protection": {"Locked": True, "FormulaHidden": False},
        }

    def layered(self, records):
        return tuple(
            ({layer: properties}, scope)
            for definition, scope in records
            for layer, properties in definition.items()
        )

    def render(self, read, selected_options=None):
        return "".join(build_sheet_read_text(
            self.catalog.sheets, (read,),
            options() if selected_options is None else selected_options,
            include_header=False,
        ))

    def sections(self, text):
        sections = {}
        current = None
        for line in text.splitlines():
            if line.startswith("【"):
                current = line
                sections[current] = []
            elif current is not None and line != "无":
                sections[current].append(line)
        return sections

    def records(self, text, title):
        return [
            (line.split(": ", 1)[0], json.loads(line.split(": ", 1)[1]))
            for line in self.sections(text)["【" + title + "】"]
        ]

    def test_same_font_is_shared_across_different_complete_styles(self):
        styles = (
            (self.style(), self.region("A1:B2")),
            (self.style(alignment=-4108), self.region("D1:D2")),
        )
        before = deepcopy(styles)
        read = SheetRead(self.choice, self.scope, (), styles=self.layered(styles))
        text = self.render(read)
        fonts = self.records(text, "字体")
        self.assertEqual(len(fonts), 1)
        self.assertEqual(fonts[0][0], "F1")
        self.assertEqual(fonts[0][1]["属性"], styles[0][0]["Font"])
        self.assertEqual(fonts[0][1]["范围"], ["A1:B2", "D1:D2"])
        self.assertEqual(len(self.records(text, "对齐")), 2)
        self.assertNotIn("【填充】", text)
        self.assertNotIn("【边框】", text)
        self.assertEqual(styles, before)
        self.assertNotIn("【单元格样式】", text)
        self.assertNotIn("应用】", text)

    def test_alignment_and_protection_are_separate_without_field_loss(self):
        definition = self.style()
        text = self.render(SheetRead(
            self.choice, self.scope, (),
            styles=self.layered(((definition, self.scope),)),
        ))
        alignment = self.records(text, "对齐")[0][1]["属性"]
        protection = self.records(text, "保护")[0][1]["属性"]
        self.assertEqual(protection, {"Locked": True, "FormulaHidden": False})
        self.assertFalse(set(alignment) & set(protection))
        self.assertEqual(alignment, definition["Alignment"])
        self.assertEqual(protection, definition["Protection"])

    def test_number_format_and_layout_have_inline_ranges(self):
        read = SheetRead(
            self.choice, self.scope, (),
            number_formats=(({"NumberFormat": "000"}, self.region("A1:A3,C1:C3")),),
            row_layout=(({"RowHeight": 20, "Hidden": False, "OutlineLevel": 1},
                         self.region("1:3,6:6,8:10")),),
            column_layout=(({"ColumnWidth": 12, "Hidden": False, "OutlineLevel": 1},
                            self.region("A:C,F:H")),),
        )
        text = self.render(read)
        self.assertEqual(self.records(text, "数字格式")[0][1]["范围"], ["A1:A3", "C1:C3"])
        self.assertEqual(self.records(text, "行布局")[0][1]["范围"], ["1:3", "6:6", "8:10"])
        self.assertEqual(self.records(text, "列布局")[0][1]["范围"], ["A:C", "F:H"])
        self.assertNotIn("应用】", text)

    def test_conditions_preserve_distinct_priorities_and_full_parameters(self):
        first = {
            "Type": 2, "Priority": 1, "StopIfTrue": True,
            "Formula1": '=A1="中文"',
            "Format": {"Font": {"Bold": True}, "NumberFormat": "000"},
            "AppliesTo": "A1:D20", "Selected": "A1:D5",
        }
        second = {**first, "Priority": 2, "StopIfTrue": False}
        records = (first, second)
        before = deepcopy(records)
        text = self.render(SheetRead(
            self.choice, self.scope, (), conditions=records,
        ))
        result = self.records(text, "条件格式")
        self.assertEqual([number for number, _ in result], ["C1", "C2"])
        self.assertEqual(result[0][1]["规则"], {
            name: value for name, value in first.items()
            if name not in ("AppliesTo", "Selected")
        })
        self.assertEqual(result[0][1]["原范围"], ["A1:D20"])
        self.assertEqual(result[0][1]["导出范围"], ["A1:D5"])
        self.assertEqual(records, before)
        line = self.sections(text)["【条件格式】"][0]
        self.assertLess(line.index('"规则"'), line.index('"原范围"'))

    def test_merge_keeps_full_area_and_selected_intersection(self):
        text = self.render(SheetRead(
            self.choice, self.scope, (),
            merges=({"range": "A1:D1", "selected": "A1:B1"},),
        ))
        self.assertEqual(self.records(text, "合并单元格"), [
            ("M1", {"合并范围": "A1:D1", "导出范围": ["A1:B1"]}),
        ])

    def test_rich_font_keeps_exact_fields_indices_and_escaped_newline(self):
        font = {"Name": '字体"名称\n完整', "Bold": True, "ThemeColor": "direct"}
        rich = {
            "cell": "A1",
            "index": "Excel Characters：1起始",
            "runs": [{"start": 1, "length": 3, "Font": font}],
        }
        before = deepcopy(rich)
        text = self.render(SheetRead(
            self.choice, self.scope, (), rich_text=(rich,),
        ))
        record = self.records(text, "字符字体")[0][1]
        self.assertEqual(record["字符段"], [{"字体": font, "起点": 1, "长度": 3}])
        self.assertEqual(record["索引"], rich["index"])
        self.assertEqual(record["范围"], ["A1"])
        self.assertEqual(rich, before)
        self.assertEqual(len(self.sections(text)["【字符字体】"]), 1)

    def test_disabled_styles_do_not_emit_style_or_rich_sections(self):
        selected = options()
        selected["sheet_styles"] = False
        text = self.render(SheetRead(
            self.choice, self.scope, (),
            styles=self.layered(((self.style(), self.scope),)),
        ), selected)
        for title in ("字体", "填充", "边框", "对齐", "保护", "字符字体"):
            self.assertNotIn("【" + title + "】", text)
        self.assertIn("【数字格式】\n无\n", text)

    def test_numbering_restarts_for_each_sheet(self):
        second_choice = replace(self.choice, index=1, name="第二张")
        catalog = replace(
            self.catalog.sheets,
            choices=(self.choice, second_choice),
            workbooks=(replace(
                self.catalog.sheets.workbooks[0],
                sheets=(self.choice, second_choice),
            ),),
        )
        reads = tuple(
            SheetRead(
                choice, self.scope, (),
                styles=self.layered(((self.style(), self.scope),)),
            )
            for choice in catalog.choices
        )
        text = "".join(build_sheet_read_text(
            catalog, reads, options(), include_header=False,
        ))
        self.assertEqual(text.count('F1: {"属性":'), 2)
        self.assertNotIn("F2:", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)