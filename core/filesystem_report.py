# -*- coding: utf-8 -*-

"""正式文件系统步骤的纯文字视图；不判定任务完成或失败处理政策。"""

from core.content_publication import ContentPublicationResult
from core.filesystem_changes import FilesystemChangeResult
from core.name_moves import NativeNameMoveResult


def filesystem_step_lines(receipt):
    """只消费原步骤事实；备份、回滚、跳过及辅助归属由调用方说明。"""
    if isinstance(receipt, ContentPublicationResult):
        return (
            f"- {receipt.target}；动作=content；机制={receipt.mechanism}；"
            f"阶段={receipt.phase}；改变发起={receipt.mutation_attempted}；"
            f"名称替换={receipt.replacement}；正常完成={receipt.succeeded}",
            f"  正文确认={receipt.content_completed}；"
            f"必要确认={receipt.confirmation_completed}；"
            f"应急状态={receipt.emergency_state}；"
            f"应急位置={receipt.emergency_path or '不适用'}",
        )
    if isinstance(receipt, (FilesystemChangeResult, NativeNameMoveResult)):
        lines = (
            f"- {receipt.target}；动作="
            + ("move_name" if isinstance(receipt, NativeNameMoveResult) else receipt.kind)
            + f"；阶段={receipt.phase}；改变发起={receipt.attempted}；"
            f"正常完成={receipt.succeeded}",
        )
        if isinstance(receipt, NativeNameMoveResult):
            lines += (f"  来源：{receipt.source}",)
        return lines
    raise TypeError("步骤报告只接受正式内容、文件系统或名称移动结果")
