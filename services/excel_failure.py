# -*- coding: utf-8 -*-

"""Excel退出失败的普通表达及异常帧清理。

不持有应用对象，不决定关闭时机，不重试设置或业务操作。
异常原因和上下文保留，清除的只是已经退出帧的局部引用。
"""

from traceback import clear_frames


class ExcelTaskCancelled(Exception):
    """用户主动取消；不代表业务失败或资源归还已经成功。

    不继承输入错误，避免准备阶段将取消转成可重试故障，
    或执行层将其包装成修改、恢复失败。
    资源归还失败仍由对应保障能力单独报告。
    """


class ExcelReadRangeRejected(ValueError):
    """指定范围没有有效交集，正常停止导出，不属于程序故障。

    不表示全部来源未曾读取，也不表示资源归还已经成功。
    设置恢复或清理失败仍由原保障机制单独报告。
    """


class ExcelSettingsRestoreError(OSError):
    """恢复失败仍阻断成功；业务失败在主要文字中直接可见。"""

    def __init__(self, message, failures, primary_error):
        failures = tuple(failures)
        if not failures:
            raise ValueError("设置恢复错误必须具有实际恢复失败")
        lines = [message]
        if primary_error is None:
            lines.append(
                "业务阶段未抛出异常，但设置归还失败，任务不算完整成功。"
            )
        else:
            lines.extend((
                "【原业务失败】",
                format_excel_failure(primary_error),
            ))
        lines.extend(("【设置归还失败】", *failures))
        super().__init__("\n".join(lines))


def format_excel_failure(error):
    """主要报告保留异常正文及实际附注，不解析堆栈或猜测副作用。

    程序异常仍由调用方自然传播；这里只形成普通展示文字。
    附注可包含设置归还或临时材料清理失败，不能只留在开发日志。
    """
    if isinstance(error, str):
        return error
    from traceback import extract_tb

    lines = []
    current = error
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        lines.extend((
            "【主要失败】" if current is error else "【原始原因／异常上下文】",
            "错误类型：" + type(current).__name__,
            str(current),
        ))
        notes = getattr(current, "__notes__", ())
        if notes:
            lines.extend(("【异常附加说明】", *notes))
        frames = extract_tb(current.__traceback__)
        if frames:
            lines.append("【实际调用位置】")
            lines.extend(
                f"- {frame.filename}:{frame.lineno} / {frame.name}"
                for frame in frames
            )
        current = (
            current.__cause__ if current.__cause__ is not None
            else current.__context__ if not current.__suppress_context__
            else None
        )
    return "\n".join(lines)


def clear_excel_exception_frames(error):
    """检查原因和上下文链，去重清除已经退出的帧。

    不清除异常链或调用位置，不捕获程序缺陷，不关闭会话。
    """
    pending = [] if error is None else [error]
    seen = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        clear_frames(current.__traceback__)
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)