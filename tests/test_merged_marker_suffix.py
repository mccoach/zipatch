# -*- coding: utf-8 -*-

"""容器后缀避撞和声明式序号测试。

只使用内存及本测试拥有的正文暂存，不读取项目来源、
不发布输出、不操作Excel或用户工作文件。
"""

import json
import unittest
from itertools import product
from unittest.mock import patch

from core.merged_container import MergedContainer, TOKEN_ALPHABET
from core.merged_format import (
    OutputSettingsError, boundary_search_suffixes,
    decode_container_declaration, parse_merge_blocks,
    validate_container_settings, validate_output_settings,
)


class MarkerSuffixTests(unittest.TestCase):
    def test_three_longest_common_suffix(self):
        self.assertEqual(
            boundary_search_suffixes("开始结束符", "代码结束符", "文件结束符"),
            ("结束符",),
        )

    def test_pair_and_remaining_tail(self):
        self.assertEqual(
            boundary_search_suffixes("开始---", "结束---", "文件>>"),
            ("---", ">>"),
        )

    def test_pair_selects_longest(self):
        self.assertEqual(
            boundary_search_suffixes("开始xyz", "结束xyz", "文件z"),
            ("xyz", "件z"),
        )

    def test_no_pair_uses_three_tails(self):
        self.assertEqual(
            boundary_search_suffixes("开始AB", "结束CD", "文件EF"),
            ("AB", "CD", "EF"),
        )

    def test_short_and_empty_tails_are_preserved(self):
        self.assertEqual(
            boundary_search_suffixes("A", "B", ""),
            ("A", "B", ""),
        )

    def test_raw_all_tokens_do_not_exhaust_default_markers(self):
        body = "\n".join(
            left + right for left, right in product(TOKEN_ALPHABET, repeat=2)
        )
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer("---开始---", "---结束---") as container:
                container.add_block(r"C:\source\00.py", body)
                text = "".join(container.text_chunks())
        declaration = json.loads(text.splitlines()[0].split(":", 1)[1])
        self.assertEqual(declaration["token"], "00")
        blocks = parse_merge_blocks(text)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].path, r"C:\source\00.py")
        self.assertEqual(blocks[0].body, body)

    def test_common_suffix_collision_skips_candidate(self):
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer("---开始---", "---结束---") as container:
                container.add_block("a.py", "普通00不冲突\n---00")
                text = "".join(container.text_chunks())
        declaration = decode_container_declaration(text.splitlines()[0])
        self.assertEqual(declaration[0], "01")
        self.assertEqual(
            parse_merge_blocks(text)[0].body, "普通00不冲突\n---00",
        )

    def test_three_separate_fragments_are_all_checked(self):
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer(
                "开始AB", "结束CD", section_suffix="文件EF",
            ) as container:
                container.add_block("a.py", "AB00\nCD01\nEF02")
                text = "".join(container.text_chunks())
        self.assertEqual(decode_container_declaration(text.splitlines()[0])[0], "03")

    def test_fixed_container_end_is_checked(self):
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer("开始AB", "结束CD", section_suffix="文件EF") as container:
                container.add_block("a.py", "ZIPATCH_MERGED_END:00")
                text = "".join(container.text_chunks())
        self.assertEqual(decode_container_declaration(text.splitlines()[0])[0], "01")
        self.assertEqual(
            parse_merge_blocks(text)[0].body, "ZIPATCH_MERGED_END:00",
        )

    def test_stream_chunk_seam_collision(self):
        with (
            patch("core.merged_container.secrets.randbelow", return_value=0),
            patch("core.merged_container.READ_CHARACTERS", 3),
        ):
            with MergedContainer("---开始---", "---结束---") as container:
                container.add_block("a.py", "x---00y")
                text = "".join(container.text_chunks())
        self.assertEqual(decode_container_declaration(text.splitlines()[0])[0], "01")
        self.assertEqual(parse_merge_blocks(text)[0].body, "x---00y")

    def test_real_fragment_exhaustion_still_stops(self):
        body = "\n".join(
            "---" + left + right
            for left, right in product(TOKEN_ALPHABET, repeat=2)
        )
        with MergedContainer("---开始---", "---结束---") as container:
            container.add_block("a.py", body)
            with self.assertRaisesRegex(ValueError, "固定标记组合均与内容冲突"):
                "".join(container.text_chunks())


class DeclaredSequenceTests(unittest.TestCase):
    @staticmethod
    def fixture(section="文件[0001]00"):
        declaration = {
            "token": "00",
            "start_label": "开始[",
            "end_label": "结束]",
            "section_prefix": "文件[",
            "section_suffix": "]",
            "section_min_digits": 4,
        }
        return (
            "ZIPATCH_MERGED:" + json.dumps(declaration, ensure_ascii=False) + "\n"
            "前言中的00合法\n"
            + section + "\n"
            r"C:\source\00.py" + "\n"
            "开始[00\n"
            "原始正文00\n"
            "结束]00\n"
            "尾部说明00\n"
            "ZIPATCH_MERGED_END:00\n"
        )

    def test_handwritten_custom_format_is_parsed(self):
        blocks = parse_merge_blocks(self.fixture())
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].body, "原始正文00")
        self.assertEqual(blocks[0].path, r"C:\source\00.py")

    def test_wrong_padding_is_rejected(self):
        for label in ("文件[1]00", "文件[00001]00"):
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, "最小位数"):
                    parse_merge_blocks(self.fixture(label))

    def test_noncontinuous_sequence_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "编号不连续"):
            parse_merge_blocks(self.fixture("文件[0002]00"))

    def test_minimum_width_and_growth(self):
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer(
                "开始AB", "结束CD",
                section_prefix="文件[", section_suffix="]EF",
                section_min_digits=1,
            ) as container:
                for number in range(1, 11):
                    container.add_block(f"{number}.py", str(number))
                text = "".join(container.text_chunks())
        self.assertIn("\r\n文件[1]EF00\r\n", text)
        self.assertIn("\r\n文件[10]EF00\r\n", text)
        self.assertNotIn("\r\n文件[01]EF00\r\n", text)
        self.assertEqual(len(parse_merge_blocks(text)), 10)

    def test_four_digit_generation_and_reference(self):
        with patch("core.merged_container.secrets.randbelow", return_value=0):
            with MergedContainer(
                "开始AB", "结束CD",
                section_prefix="文件[", section_suffix="]EF",
                section_min_digits=4,
            ) as container:
                container.add_block("a.py", "正文\n")
                container.add_reference("b.py", 1)
                text = "".join(container.text_chunks())
        self.assertIn("\r\n文件[0001]EF00\r\n", text)
        self.assertIn("\r\n文件[0002]EF00\r\n", text)
        self.assertIn("ZIPATCH_CONTENT_REF:1\r\n", text)
        blocks = parse_merge_blocks(text)
        self.assertEqual([block.body for block in blocks], ["正文\n", "正文\n"])
        self.assertEqual(blocks[1].reference_index, 1)

    def test_empty_file_and_original_tail_newlines(self):
        with MergedContainer("开始AB", "结束CD", section_suffix="文件EF") as container:
            container.add_block("empty.py", "")
            container.add_block("tail.py", "正文\r\n\r\n")
            text = "".join(container.text_chunks())
        blocks = parse_merge_blocks(text)
        self.assertEqual(blocks[0].body, "")
        self.assertEqual(blocks[1].body, "正文\r\n\r\n")

    def test_legacy_declaration_is_rejected(self):
        line = 'ZIPATCH_MERGED:{"token":"00","start_label":"开始","end_label":"结束"}'
        with self.assertRaisesRegex(ValueError, "旧三字段"):
            decode_container_declaration(line)

    def test_invalid_digit_types_are_rejected(self):
        for digits in (True, 0, -1, "4"):
            with self.subTest(digits=digits):
                with self.assertRaises(OutputSettingsError):
                    validate_container_settings("开始", "结束", "第", "个", digits)

    def test_structural_label_collision_is_rejected(self):
        with self.assertRaisesRegex(OutputSettingsError, "相同结构行"):
            validate_container_settings("第0001个", "结束", "第", "个", 4)

    def test_new_configuration_fields_are_validated(self):
        validate_output_settings("merge", {
            "code_header_line": "开始",
            "code_footer_line": "结束",
            "section_prefix": "文件[",
            "section_suffix": "]",
            "section_min_digits": 4,
        })
        with self.assertRaises(OutputSettingsError):
            validate_output_settings("merge", {"section_suffix": "尾部\n"})
        with self.assertRaises(OutputSettingsError):
            validate_output_settings("merge", {"section_min_digits": False})


if __name__ == "__main__":
    unittest.main()
