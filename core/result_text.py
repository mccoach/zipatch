# -*- coding: utf-8 -*-

"""结果信息的统一行生成和记录追加；不处理业务正文或剪贴板。

结果信息使用LF作为行结束符。每个实际信息行输出一次结束换行，
已有结束符不产生额外空白行；明确的空白行和尾部空白行保留。
"""

from core.text_locations import iter_physical_lines


def iter_result_lines(text):
    """只消除分行器的末尾哨兵，不裁剪实际空白行或行内空格。"""
    if type(text) is not str:
        raise TypeError("结果信息必须是字符串")
    if not text:
        return
    terminated = text.endswith(("\r", "\n"))
    for _, line, start, _ in iter_physical_lines(text):
        if terminated and start == len(text):
            continue
        yield line


def render_result_lines(parts):
    """消费信息行或多行信息块；行首不插入换行，行尾统一结束。"""
    if isinstance(parts, str):
        raise TypeError("信息行生成需要行序列，不是单个字符串")
    fragments = []
    for part in parts:
        if type(part) is not str:
            raise TypeError("每条结果信息必须是字符串")
        if part == "":
            fragments.append("\n")
        else:
            fragments.extend(line + "\n" for line in iter_result_lines(part))
    return "".join(fragments)


def render_result_text(text):
    """生产边界使用统一行规则，不为已有尾换行累加空行。"""
    return render_result_lines(iter_result_lines(text))


def build_result_section(heading, content):
    """创建一份有标题的结果记录；正文按统一信息行规则生成。"""
    if type(heading) is not str or not heading or "\r" in heading or "\n" in heading:
        raise ValueError("结果标题必须是有效单行字符串")
    return render_result_lines((
        "=" * 60,
        "【" + heading + "】",
        "=" * 60,
        content,
    ))


def append_result_record(history, section):
    """完整历史记录之间增加一条明确空白行，不添加前导空行。

    旧历史在此接受到现行结果行格式；控件和持久化消费同一正文。
    后续重复接受已标准化结果不会继续增加末尾空白行。
    """
    current = render_result_text(history)
    record = render_result_text(section)
    if not record:
        return current
    if not current:
        return record
    return current + "\n" + record
