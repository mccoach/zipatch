# -*- coding: utf-8 -*-

"""三类代码编号、完整正文及固定组件身份回归；不启动Excel。"""

import unittest
from types import SimpleNamespace

from core.vba_text import (
    VbaComponentChoice, VbaComponentText, VbaInstanceScan,
    VbaScanCatalog, VbaWorkbookScan, build_vba_read_text,
)
from services.excel_vba_reader import resolve_vba_component


class VbaStandardOutputTests(unittest.TestCase):
    def member(self, kind=1, code="'中文注释\r\nOption Explicit\r\n\r\n"):
        return VbaComponentText(VbaComponentChoice(0, "TestModule", kind, 3), code)

    def render(self, member):
        scan = VbaWorkbookScan(
            0, 0, r"C:\test\test.xlsm", "test.xlsm", (member.choice,), (),
        )
        catalog = VbaScanCatalog(
            (VbaInstanceScan(0, 123, (0,)),), (scan,), (member.choice,),
        )
        return build_vba_read_text(catalog, (member,))

    def binding(self, member):
        component = SimpleNamespace(Type=member.choice.kind)
        project = SimpleNamespace(
            VBComponents=SimpleNamespace(Item=lambda name: component),
        )
        return {
            "project": project,
            "inventory": ((member.choice.name, member.choice.kind, id(component)),),
        }, component

    def test_all_types_have_numbered_heading_and_one_complete_body(self):
        for kind, label in ((1, "标准模块"), (2, "类模块"), (3, "用户窗体")):
            with self.subTest(kind=kind):
                member = self.member(kind)
                text = self.render(member)
                heading = r"【代码 1.1】C:\test\test.xlsm :: " + label + " :: TestModule"
                self.assertEqual(text.count(heading), 1)
                self.assertEqual(text.count(member.code), 1)
                self.assertIn(member.code + "\n<</code:", text)
                self.assertNotIn("<<native:", text)
                self.assertNotIn('"component_properties"', text)

    def test_empty_module_keeps_real_code_section(self):
        text = self.render(self.member(code=""))
        self.assertIn("【完整可见代码】", text)
        self.assertIn("<<code:", text)

    def test_replaced_same_name_component_is_rejected(self):
        member = self.member()
        binding, original = self.binding(member)
        replacement = SimpleNamespace(Type=original.Type)
        binding["project"].VBComponents.Item = lambda name: replacement
        with self.assertRaisesRegex(ValueError, "组件对象或类型变化"):
            resolve_vba_component(binding, member.choice, id)

    def test_component_type_change_is_rejected(self):
        member = self.member()
        binding, component = self.binding(member)
        component.Type = 2
        with self.assertRaisesRegex(ValueError, "组件对象或类型变化"):
            resolve_vba_component(binding, member.choice, id)


if __name__ == "__main__":
    unittest.main()