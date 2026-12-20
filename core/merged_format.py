# -*- coding: utf-8 -*-

"""合并容器的完整行结构、正文分隔和输出参数契约。"""

import re
from datetime import datetime

from core.constants import (
    CODE_FOOTER_LINE, CODE_HEADER_LINE, MERGE_MODES,
    FILE_SECTION_PREFIX, FILE_SECTION_SUFFIX, FILE_SECTION_MIN_DIGITS,
)


STRUCTURAL_NEWLINE = "\r\n"
MTIME_PREFIX = "最后修改时间："
SOURCE_PREFIX = "实际路径："
CONTENT_REFERENCE_PREFIX = "ZIPATCH_CONTENT_REF:"
MTIME_UNAVAILABLE = "未取得"
MTIME_FORMAT = "%Y-%m-%d %H:%M:%S"

_MTIME_VALUE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}"
)


class OutputSettingsError(ValueError):
    """用户输出参数不符合正式契约，不是磁盘保存失败或程序缺陷。"""


from core import text_locations


def validate_markers(start_marker, end_marker):
    for name, marker in (("开始标记", start_marker), ("结束标记", end_marker)):
        if not isinstance(marker, str) or marker == "":
            raise OutputSettingsError(f"{name}必须是非空字符串")
        if "\r" in marker or "\n" in marker:
            raise OutputSettingsError(f"{name}必须为单行，不能包含 CR 或 LF")
    if start_marker == end_marker:
        raise OutputSettingsError("开始标记与结束标记不能相同")
    if start_marker.startswith(MTIME_PREFIX):
        raise OutputSettingsError("开始标记不能使用“最后修改时间：”结构前缀")
    if start_marker.startswith(STRUCTURE_PREFIX):
        raise OutputSettingsError("开始标记不能使用ZIPATCH_ENTRY:结构前缀")
    if start_marker.startswith(SOURCE_PREFIX):
        raise OutputSettingsError("开始标记不能使用“实际路径：”说明前缀")
    if start_marker.startswith(CONTENT_REFERENCE_PREFIX):
        raise OutputSettingsError("开始标记不能使用正文引用结构前缀")



def _common_right_suffix(labels):
    """只比较固定文字右端，不将文件序号纳入固定部分。"""
    shortest = min(map(len, labels))
    length = 0
    while length < shortest:
        character = labels[0][-length - 1]
        if any(label[-length - 1] != character for label in labels[1:]):
            break
        length += 1
    return labels[0][-length:] if length else ""


def boundary_search_suffixes(start_label, end_label, section_suffix):
    """三个右端依次采用共同、两两共同或各自末尾文字。

    两对共同后缀等长时按开始、结束、序号的稳定顺序选择。
    短标记使用实际末尾；空序号右侧使用空字符串，
    其组合退化为token本身，不擅自增加文字限制。
    """
    labels = (start_label, end_label, section_suffix)
    if any(type(label) is not str for label in labels):
        raise TypeError("边界后缀必须来自三个固定字符串")
    common = _common_right_suffix(labels)
    if common:
        return (common,)

    pairs = ((0, 1, 2), (0, 2, 1), (1, 2, 0))
    best = None
    for left, right, remaining in pairs:
        suffix = _common_right_suffix((labels[left], labels[right]))
        if suffix and (best is None or len(suffix) > len(best[0])):
            best = suffix, remaining
    if best is not None:
        suffix, remaining = best
        return tuple(dict.fromkeys((suffix, labels[remaining][-2:])))
    return tuple(dict.fromkeys(label[-2:] for label in labels))


def container_boundary_fragments(token, start_label, end_label, section_suffix):
    """生成与解析消费同一组合；固定容器包尾另行保护。"""
    suffixes = boundary_search_suffixes(
        start_label, end_label, section_suffix,
    )
    return tuple(dict.fromkeys((
        *(suffix + token for suffix in suffixes),
        CONTAINER_END_PREFIX + token,
    )))


def _section_label_matches(label, prefix, suffix, minimum_digits):
    matched = re.fullmatch(
        re.escape(prefix) + r"([0-9]+)" + re.escape(suffix), label,
    )
    if matched is None:
        return False
    digits = matched.group(1)
    significant = digits.lstrip("0")
    return bool(significant) and digits == significant.zfill(minimum_digits)


def validate_container_settings(
    start_label, end_label, section_prefix, section_suffix, section_min_digits,
):
    """固定文字、序号格式和三种结构行必须能明确区分。"""
    validate_markers(start_label, end_label)
    for name, label in (
        ("序号左侧文字", section_prefix),
        ("序号右侧文字", section_suffix),
    ):
        if type(label) is not str or "\r" in label or "\n" in label:
            raise OutputSettingsError(f"{name}必须是单行字符串，可以留空")
    if type(section_min_digits) is not int or section_min_digits < 1:
        raise OutputSettingsError("序号最小位数必须是大于等于1的整数")

    for name, label in (
        ("开始标记", start_label),
        ("结束标记", end_label),
        ("容器包尾", CONTAINER_END_PREFIX),
    ):
        if _section_label_matches(
            label, section_prefix, section_suffix, section_min_digits,
        ):
            raise OutputSettingsError(f"文件序号格式会与{name}形成相同结构行")
    if start_label == CONTAINER_END_PREFIX or end_label == CONTAINER_END_PREFIX:
        raise OutputSettingsError("开始或结束标记不能与容器包尾前缀相同")


def file_section_label(index, prefix, suffix, minimum_digits):
    """实际编号从1连续增长；最小位数只补零，不截断较大编号。"""
    if type(index) is not int or index < 1:
        raise ValueError("文件节号必须是正整数")
    return prefix + str(index).zfill(minimum_digits) + suffix


def validate_output_settings(section_name, settings):
    """显式错误不能被默认合并静默替代。"""
    if not isinstance(settings, dict):
        raise OutputSettingsError(f"配置 {section_name} 必须是对象；原文件未修改。")
    try:
        if section_name == "merge":
            validate_container_settings(
                settings.get("code_header_line", CODE_HEADER_LINE),
                settings.get("code_footer_line", CODE_FOOTER_LINE),
                settings.get("section_prefix", FILE_SECTION_PREFIX),
                settings.get("section_suffix", FILE_SECTION_SUFFIX),
                settings.get("section_min_digits", FILE_SECTION_MIN_DIGITS),
            )

        switches = ["normalize_text_newlines"]
        if section_name == "merge":
            switches.append("record_file_mtime")
            mode = settings.get("merge_mode", MERGE_MODES[0])
            if type(mode) is not str or mode not in MERGE_MODES:
                raise OutputSettingsError(
                    "merge_mode 必须是 directory、list 或 combined"
                )
        for field in switches:
            if field in settings and type(settings[field]) is not bool:
                raise OutputSettingsError(f"{field} 必须是布尔值")
    except OutputSettingsError as error:
        raise OutputSettingsError(
            f"配置 {section_name} 无效：{error}；原配置文件未因此修改。"
        ) from error


CONTAINER_PREFIX = "ZIPATCH_MERGED:"
CONTAINER_END_PREFIX = "ZIPATCH_MERGED_END:"
_CONTAINER_TOKEN = re.compile(r"[0-9A-Za-z]{2}")


def container_marker_lines(token, start_label, end_label):
    """唯一现行格式；两位标识直接接在首尾标签后面。"""
    if type(token) is not str or _CONTAINER_TOKEN.fullmatch(token) is None:
        raise ValueError("容器标识必须是两位字母数字")
    validate_markers(start_label, end_label)
    return (
        start_label + token,
        end_label + token,
        CONTAINER_END_PREFIX + token,
    )


def encode_container_declaration(
    token, start_label, end_label, *,
    section_prefix, section_suffix, section_min_digits,
):
    import json

    container_marker_lines(token, start_label, end_label)
    validate_container_settings(
        start_label, end_label,
        section_prefix, section_suffix, section_min_digits,
    )
    return CONTAINER_PREFIX + json.dumps(
        {
            "token": token,
            "start_label": start_label,
            "end_label": end_label,
            "section_prefix": section_prefix,
            "section_suffix": section_suffix,
            "section_min_digits": section_min_digits,
        },
        ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    )


def decode_container_declaration(line):
    import json

    if not line.startswith(CONTAINER_PREFIX):
        raise ValueError(
            "拆分来源缺少第一行ZIPATCH_MERGED声明；"
            "只接受新声明式容器，不搜索正文中的声明或猜测旧标记"
        )

    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"合并容器声明包含重复字段：{key}")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError(f"合并容器声明包含非JSON数值：{value}")

    try:
        value = json.loads(
            line[len(CONTAINER_PREFIX):],
            object_pairs_hook=unique_fields,
            parse_constant=reject_constant,
        )
    except json.JSONDecodeError as error:
        raise ValueError(f"合并容器声明无法解析：{error}") from error
    fields = (
        "token", "start_label", "end_label",
        "section_prefix", "section_suffix", "section_min_digits",
    )
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError(
            "合并容器声明必须且只能包含token、start_label、end_label、"
            "section_prefix、section_suffix、section_min_digits；"
            "旧三字段声明及带version字段的声明不再读取，请重新合并"
        )
    container_marker_lines(
        value["token"], value["start_label"], value["end_label"],
    )
    validate_container_settings(
        value["start_label"], value["end_label"],
        value["section_prefix"], value["section_suffix"],
        value["section_min_digits"],
    )
    return tuple(value[field] for field in fields)



def validate_mtime_line(line, number, path):
    value = line[len(MTIME_PREFIX):]
    if value == MTIME_UNAVAILABLE:
        return
    if _MTIME_VALUE.fullmatch(value) is not None:
        try:
            parsed = datetime.strptime(value, MTIME_FORMAT)
        except ValueError:
            pass
        else:
            if parsed.strftime(MTIME_FORMAT) == value:
                return
    raise ValueError(f"合并包第 {number} 行最后修改时间结构无效；文件：{path}")


STRUCTURE_PREFIX = "ZIPATCH_ENTRY:"
LINK_ENTRY_KINDS = frozenset((
    "file_symlink", "directory_symlink", "junction",
))


from dataclasses import dataclass


@dataclass(frozen=True)
class MergeBlock:
    """名义路径拥有恢复位置；引用正文只来自同层容器的真实正文记录。

    reference_index仅说明来源记录，不授予链接创建或磁盘读取资格。
    body已经由解析器解析为完整正文，普通文件消费者无需另建引用链。
    """

    path: str
    body: str
    kind: str = "file"
    specification: object = None
    reference_index: int | None = None


def encode_content_reference(index):
    """引用编号使用本层连续节号，不保存重复路径或链接拓扑。"""
    if type(index) is not int or index < 1:
        raise ValueError("正文引用必须是正整数记录编号")
    return CONTENT_REFERENCE_PREFIX + str(index)


def decode_content_reference(line, blocks):
    """只接受此前真实文件正文，拒绝引用链和结构记录。"""
    value = line[len(CONTENT_REFERENCE_PREFIX):]
    if re.fullmatch(r"[1-9][0-9]*", value) is None:
        raise ValueError("正文引用编号必须是规范正整数")
    # 先限制位数，再转换，避免非法巨大编号触发整数转换限制。
    if len(value) > len(str(len(blocks))) or int(value) > len(blocks):
        raise ValueError("正文引用目标不存在或不是此前记录")
    index = int(value)
    target = blocks[index - 1]
    if target.kind != "file" or target.reference_index is not None:
        raise ValueError("正文引用必须直接指向真实文件正文，不允许引用链或结构记录")
    return index, target.body


def encode_structure_line(kind, specification=None, *, entry_path):
    import json
    from core.link_paths import validate_link_specification

    if kind == "directory":
        if specification is not None:
            raise ValueError("普通目录不得携带链接定义")
        value = {"kind": kind}
    elif kind in LINK_ENTRY_KINDS:
        validate_link_specification(specification, entry_path)
        if specification.kind != kind:
            raise ValueError("结构类型与链接定义类型不匹配")
        value = {
            "kind": kind,
            "raw_target": specification.raw_target,
            "relative": specification.relative,
        }
    else:
        raise ValueError("结构行只用于普通目录或三类链接入口")
    return STRUCTURE_PREFIX + json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    )


def decode_structure_line(line, *, entry_path):
    import json
    from core.link_paths import LinkSpecification, validate_link_specification

    def unique_fields(pairs):
        value = {}
        for key, member in pairs:
            if key in value:
                raise ValueError(f"结构行包含重复字段：{key}")
            value[key] = member
        return value

    def reject_constant(value):
        raise ValueError(f"结构行包含非JSON数值：{value}")

    try:
        value = json.loads(
            line[len(STRUCTURE_PREFIX):],
            object_pairs_hook=unique_fields,
            parse_constant=reject_constant,
        )
    except json.JSONDecodeError as error:
        raise ValueError(f"结构行JSON无法解析：{error}") from error
    if type(value) is not dict or type(value.get("kind")) is not str:
        raise ValueError("结构行缺少准确类型字段")
    kind = value["kind"]
    if kind == "directory":
        if set(value) != {"kind"}:
            raise ValueError("普通目录结构行包含未知字段")
        return kind, None
    if kind not in LINK_ENTRY_KINDS or set(value) != {
        "kind", "raw_target", "relative",
    }:
        raise ValueError("链接结构行类型或字段集合非法")
    specification = LinkSpecification(
        kind, value["raw_target"], value["relative"],
    )
    validate_link_specification(specification, entry_path)
    return kind, specification


def encode_source_line(path):
    """直接显示实际路径；说明不参与拆分位置映射。"""
    if (
        type(path) is not str or not path
        or any(ord(character) < 32 for character in path)
    ):
        raise ValueError("实际路径说明必须是有效单行字符串")
    return SOURCE_PREFIX + path


def validate_source_line(line):
    """只检查独立说明行，不解析JSON、不访问路径、不交付写入位置。"""
    if type(line) is not str or not line.startswith(SOURCE_PREFIX):
        raise ValueError("实际路径说明缺少正式前缀")
    encode_source_line(line[len(SOURCE_PREFIX):])


def parse_merge_blocks(full_text):
    """第一行声明固定本层；正文不递归解析，完整包尾是必要条件。"""
    lines = iter(text_locations.iter_physical_lines(full_text))
    _, declaration, _, _ = next(lines)
    # 导入解码通常已经消费UTF-8 BOM；粘贴的文件头允许一个BOM。
    if declaration.startswith("\ufeff"):
        declaration = declaration[1:]
    (
        token, start_label, end_label,
        section_prefix, section_suffix, section_min_digits,
    ) = decode_container_declaration(declaration)
    start_marker, end_marker, container_end = container_marker_lines(
        token, start_label, end_label,
    )
    section = re.compile(
        re.escape(section_prefix) + r"([0-9]+)"
        + re.escape(section_suffix) + re.escape(token)
    )
    fragments = container_boundary_fragments(
        token, start_label, end_label, section_suffix,
    )

    def has_boundary_fragment(line):
        return any(fragment in line for fragment in fragments)
    blocks = []
    state = "SEEK_SECTION"
    section_number = None
    path = None
    body_start = None
    kind = "file"
    specification = None
    source_seen = False

    for number, line, line_start, next_start in lines:
        if state == "END":
            if line != "":
                raise ValueError(f"合并容器第 {number} 行：包尾之后仍有非空内容")
            continue

        if state == "SEEK_SECTION":
            if line == container_end:
                state = "END"
                continue
            matched = section.fullmatch(line)
            if matched is not None:
                expected_section = file_section_label(
                    len(blocks) + 1,
                    section_prefix, section_suffix, section_min_digits,
                ) + token
                if line != expected_section:
                    raise ValueError(
                        f"合并容器第 {number} 行：文件编号不连续或不符合声明的最小位数"
                    )
                section_number = number
                state = "EXPECT_PATH"
            elif has_boundary_fragment(line):
                raise ValueError(f"合并容器第 {number} 行：本层结构标识出现在非法位置")
            continue

        if state == "EXPECT_PATH":
            if line == "" or any(ord(character) < 32 for character in line):
                raise ValueError(
                    f"合并容器第 {number} 行缺少有效完整路径；"
                    f"文件节头位于第 {section_number} 行"
                )
            if has_boundary_fragment(line):
                raise ValueError("合并容器路径与本层标识组合冲突")
            path = line
            state = "EXPECT_TIME_OR_START"
            continue

        if state == "EXPECT_TIME_OR_START" and line.startswith(CONTENT_REFERENCE_PREFIX):
            if source_seen or has_boundary_fragment(line):
                raise ValueError("正文引用记录不能携带来源说明或与本层标识组合冲突")
            reference_index, body = decode_content_reference(line, blocks)
            blocks.append(MergeBlock(
                path, body, reference_index=reference_index,
            ))
            source_seen = False
            section_number = None
            path = None
            state = "SEEK_SECTION"
            continue

        if state == "EXPECT_TIME_OR_START" and line.startswith(SOURCE_PREFIX):
            if source_seen or has_boundary_fragment(line):
                raise ValueError("附加来源说明重复或与本层标识组合冲突")
            validate_source_line(line)
            source_seen = True
            continue

        if state == "EXPECT_TIME_OR_START" and line.startswith(STRUCTURE_PREFIX):
            kind, specification = decode_structure_line(line, entry_path=path)
            state = "EXPECT_START"
            continue

        if state == "EXPECT_TIME_OR_START" and line.startswith(MTIME_PREFIX):
            validate_mtime_line(line, number, path)
            state = "EXPECT_START"
            continue

        if state in ("EXPECT_TIME_OR_START", "EXPECT_START"):
            if line != start_marker:
                raise ValueError(
                    f"合并容器第 {number} 行不是声明的完整开始行；文件：{path}"
                )
            body_start = next_start
            state = "IN_BODY"
            continue

        if state == "IN_BODY":
            if line != end_marker:
                continue
            enclosed = full_text[body_start:line_start]
            if enclosed.endswith("\r\n"):
                body = enclosed[:-2]
            elif enclosed.endswith(("\r", "\n")):
                body = enclosed[:-1]
            else:
                raise ValueError(
                    f"合并容器第 {number} 行结束标记前缺少独立协议分行符；"
                    f"文件：{path}"
                )
            if kind != "file" and body != "":
                raise ValueError("普通目录及链接结构块不得携带文件正文或占位")
            blocks.append(MergeBlock(path, body, kind, specification))
            source_seen = False
            kind = "file"
            specification = None
            section_number = None
            path = None
            body_start = None
            state = "SEEK_SECTION"

    if state != "END":
        raise ValueError(
            f"合并容器未完整结束：阶段={state}；"
            f"文件节头={section_number}；文件={path!r}。"
            "缺少本层完整包尾或文件块；不猜测边界，不读取旧格式"
        )
    return blocks


def parse_file_blocks(full_text):
    """普通正文消费者整份拒绝结构容器，不执行普通文件子集。"""
    blocks = parse_merge_blocks(full_text)
    if any(block.kind != "file" for block in blocks):
        raise ValueError(
            "本容器包含普通目录或链接结构记录；"
            "普通正文消费者不能只处理其中的文件子集"
        )
    return [(block.path, block.body) for block in blocks]
