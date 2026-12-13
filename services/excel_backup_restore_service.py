# -*- coding: utf-8 -*-

"""明确确认后的整本恢复；来源保留，不自动回滚或重试。"""

import sys
from dataclasses import dataclass
from pathlib import Path
from traceback import clear_frames

from core.content_publication import (
    ContentPublicationError, ContentPublicationOptions,
    cleanup_content_artifact, prepare_copy_content_artifact, publish_content,
)
from core.file_observation import observe_file, recheck_file
from core.vba_text import validate_excel_filename
from services.excel_native_session import ExcelNativeSession
from services.excel_failure import clear_excel_exception_frames
from services.excel_vba_reader import require_vba_design_state
from services.excel_workbook_actions import (
    locate_open_workbook, path_key, require_ready, save_workbook_copy,
    temporary_application_settings, workbook_is_open, scan_restore_targets,
)


@dataclass(frozen=True)
class ExcelBackupRestoreResult:
    report: str
    backup_path: str
    outcome: str


def _restore(
    session, target, binding, source, expected, origin, version,
    confirm, check_cancel, report,
):
    application, workbook, _ = binding
    require_ready(application)
    if workbook.ReadOnly is not False:
        raise ValueError("当前工作簿只读；不开始恢复")
    if workbook.Windows.Count != 1:
        raise ValueError("当前工作簿须只有一个窗口；请先关闭其额外窗口")
    if workbook.HasVBProject is True:
        require_vba_design_state(workbook.VBProject)
    identifier = session._identity(workbook)
    file_format = workbook.FileFormat
    def recheck_source():
        # 材料取得后是固定恢复版本，不再以来源内存变化使它失效。
        check_cancel()
        recheck_file(source, check_mtime=True)

    artifact = None
    backup = ""
    closed = False
    replacement = None
    reopened = False
    stage = "恢复预检"
    try:
        with temporary_application_settings(
            session, application,
            (("Interactive", False), ("EnableEvents", False)),
        ):
            def guard():
                check_cancel()
                require_ready(application)
                if (
                    not workbook_is_open(session, application, identifier)
                    or session._identity(workbook) != identifier
                    or path_key(workbook.FullName) != path_key(target)
                    or workbook.FileFormat != file_format
                    or workbook.ReadOnly is not False
                    or workbook.Windows.Count != 1
                ):
                    raise ValueError("原工作簿身份、路径、格式或窗口前提变化")
                if workbook.HasVBProject is True:
                    require_vba_design_state(workbook.VBProject)
                recheck_source()
                recheck_file(expected)

            guard()
            description = (
                "当前工作簿：" + str(target)
                + "\n指定恢复来源：" + str(origin)
                + "\n恢复版本：" + (
                    "内存版本：已取得当前工作簿最新内容的独立副本"
                    if version == "memory" else
                    "磁盘版本：已固定最近保存的文件内容"
                )
                + "\n本程序没有自动认证来源属于该目标，请核对两端。"
                + "\n\n这是整本恢复，会覆盖备份之后的全部工作簿更改。"
                "\n先SaveCopyAs保存当前内存为同目录“恢复前”副本。"
                "\n随后关闭当前工作簿且不保存，替换原文件，再禁用VBA宏和事件重开。"
                "\n来源备份和恢复前副本都保留；失败不自动回滚或重试。"
                "\n不适用于Excel 4.0宏或需要特殊密码处理的工作簿。"
                "\n不能保证重开绝无计算、连接行为或系统提示。"
                "\n\n确认“备份当前并恢复”？"
            )
            stage = "恢复执行确认"
            if confirm(description) is not True:
                return ExcelBackupRestoreResult(
                    "整本恢复已取消，未备份、关闭或替换。", "", "cancelled",
                )
            guard()
            stage = "SaveCopyAs恢复前副本"
            if report is not None:
                report("保存恢复前整本副本")
            backup = save_workbook_copy(workbook, target, restoring=True)
            guard()
            stage = "准备指定备份的独立替换成果"
            artifact = prepare_copy_content_artifact(
                source, expected, preserve_target_mode=True,
                options=ContentPublicationOptions(durable_publication=True),
            )
            guard()
            stage = "关闭原工作簿且不保存"
            if report is not None:
                report(stage)
            workbook.Close(False, session.pythoncom.Missing, False)
            stage = "核对原工作簿已关闭"
            if workbook_is_open(session, application, identifier):
                raise OSError("原工作簿关闭未确认；未替换原文件")
            closed = True
            workbook = None
            recheck_source()
            stage = "原路径文件正式替换"
            if report is not None:
                report(stage)
            try:
                replacement = publish_content(artifact)
            except ContentPublicationError as error:
                replacement = error.result
                raise
            check_cancel()
            stage = "安全重新打开原路径"
            if report is not None:
                report(stage)
            with temporary_application_settings(
                session, application, (("AutomationSecurity", 3),),
            ):
                opened = application.Workbooks.Open(
                    str(target), 0, False,
                    session.pythoncom.Missing, session.pythoncom.Missing,
                    session.pythoncom.Missing, True,
                    session.pythoncom.Missing, session.pythoncom.Missing,
                    session.pythoncom.Missing, False,
                    session.pythoncom.Missing, False,
                )
                if (
                    path_key(opened.FullName) != path_key(target)
                    or opened.FileFormat != file_format
                    or opened.ReadOnly is not False
                    or not workbook_is_open(session, application, session._identity(opened))
                ):
                    raise OSError("重开结果路径、格式或可写状态不符；不自动关闭或重试")
                reopened = True
                opened = None
            stage = "恢复结束来源状态与内容复核"
            recheck_source()
        return ExcelBackupRestoreResult(
            "整本恢复完成。\n目标：" + str(target)
            + "\n指定来源保留：" + str(origin)
            + "\n恢复版本：" + ("内存版本" if version == "memory" else "磁盘版本")
            + "\n恢复前副本保留：" + backup
            + "\n原路径已替换并重新打开；临时设置已恢复。"
            "\n请在Excel核对，不运行宏；本程序未再次保存重开的工作簿。",
            backup, "completed",
        )
    except (session.com_error, OSError, ValueError) as error:
        fact = (
            "整本恢复未完整结束。\n阶段：" + stage
            + "\n目标：" + str(target)
            + "\n指定来源：" + str(origin)
            + "\n固定恢复材料：" + str(source.path)
            + "\n已确认恢复前副本：" + (backup or "未取得；可能存在失败残余")
            + f"\n原工作簿关闭已确认：{closed}"
            + f"\n重新打开已确认：{reopened}"
        )
        if replacement is not None:
            fact += (
                f"\n文件改变调用已发起：{replacement.mutation_attempted}"
                f"\n名称替换状态：{replacement.replacement}"
                f"\n正式发布成功：{replacement.succeeded}"
            )
        else:
            fact += "\n未发起正式文件替换。"
        raise OSError(
            fact + "\n停止后续，不自动回滚、重试或换来源。\n" + str(error)
        ) from error
    finally:
        primary_error = sys.exception()
        if primary_error is not None:
            primary_error.add_note(
                "Excel整本恢复实际现场：目标=" + str(target)
                + "；指定来源=" + str(origin)
                + "；固定材料=" + str(source.path)
                + "；阶段=" + stage
                + f"；关闭已确认={closed}；重开已确认={reopened}"
                + "；已确认恢复前副本=" + (backup or "未取得")
                + "。\n没有完整结果时不认定成功，不重新执行恢复。"
            )
        cleanup_content_artifact(artifact)


def prepare_restore_source(target, source_path, *, include_content):
    """同一资格规则按用途取得最小事实，不访问来源COM。

    版本选择前只查元信息；选定材料时取得完整bytes、摘要和时间。
    每次调用是新的准备边界，不复用早先检查取消必要现场复核。
    """
    if type(include_content) is not bool:
        raise TypeError("恢复材料完整获取开关必须是布尔值")
    source = observe_file(
        source_path, include_bytes=include_content,
        include_digest=include_content, include_mtime=include_content,
    )
    expected = observe_file(target, include_digest=include_content)
    if source.kind != "file" or expected.kind != "file":
        raise ValueError("来源和目标须为现有普通文件")
    if source.path.suffix.casefold() != target.suffix.casefold():
        raise ValueError("来源与目标扩展名不同；本功能不转换工作簿格式")
    if source.object_identity == expected.object_identity:
        raise ValueError("选择的是目标本身或同一文件对象，请选择另一份备份")
    if source.link_count != 1 or expected.link_count != 1:
        raise ValueError("恢复只支持独立普通文件，不覆盖共享硬链接对象")
    recheck_file(source, check_mtime=include_content)
    recheck_file(expected)
    return source, expected


def _check_restore_target(session, target, binding, identifier):
    """等待处理后仍核对最初目标，不按同名替代对象继续。"""
    application, workbook, _ = binding
    require_ready(application)
    if (
        session._identity(workbook) != identifier
        or not workbook_is_open(session, application, identifier)
        or path_key(workbook.FullName) != path_key(target)
    ):
        raise ValueError("原恢复目标已关闭、替换或改变路径，请取消后重新选择")
    if workbook.ReadOnly is not False:
        raise ValueError("恢复目标只读，请处理后重试")
    if workbook.Windows.Count != 1:
        raise ValueError("恢复目标有额外窗口，请处理后重试")
    if workbook.HasVBProject is True:
        require_vba_design_state(workbook.VBProject)


def restore_excel_backup(
    *, select_target, select_source, decide, confirm, check_cancel, report,
    diagnostic_report,
):
    """选择与材料准备可由用户重试；正式恢复从不整段重放。"""
    import stat
    from tempfile import mkdtemp
    from core.recovery_paths import checked_chain

    for callback in (
        select_target, select_source, decide, confirm, check_cancel,
        diagnostic_report,
    ):
        if not callable(callback):
            raise TypeError("整本恢复缺少明确选择、协调或必要诊断能力")
    if report is not None and not callable(report):
        raise TypeError("整本恢复进度回调必须可调用或为None")
    check_cancel()
    session = ExcelNativeSession()
    temporary = None
    container = None
    container_identity = None
    memory_observation = None
    source_binding = source_app = source_book = source_id = None
    binding = target_id = None

    def cancelled():
        return ExcelBackupRestoreResult(
            "整本恢复已取消，未开始目标备份、关闭或替换。",
            "", "cancelled",
        )

    def recover_connection(detail):
        diagnostic_report("连接暂不可用，等待用户处理：\n" + detail)
        return decide(
            "暂时无法连接Excel",
            "请结束单元格编辑或关闭Excel对话框，再点击重试。\n"
            "可以保持此窗口打开，返回Excel处理。",
            (("retry", "重试"), ("cancel", "取消恢复")),
        )

    session.connection_recovery = recover_connection

    def cleanup_memory():
        """只清理身份已确认的自有副本，不删除未知SaveCopyAs残余。"""
        nonlocal temporary, container, container_identity, memory_observation
        if container is None:
            return
        retained = container
        try:
            checked, chain = checked_chain(container, include_observation=True)
            if chain[-1][1] != "directory":
                raise ValueError("临时容器不再是普通文件夹")
            attributes = checked.lstat()
            if (attributes.st_dev, attributes.st_ino) != container_identity:
                raise ValueError("临时容器身份变化，不清理")
            current = observe_file(temporary)
            if current.kind == "file":
                if (
                    memory_observation is None
                    or current.object_identity != memory_observation.object_identity
                    or current.link_count != 1
                ):
                    raise ValueError("临时副本所有权未确认，不删除未知文件")
                mode = stat.S_IMODE(current.attributes.st_mode)
                if not mode & stat.S_IWRITE:
                    import os
                    os.chmod(current.path, mode | stat.S_IWRITE)
                current.path.unlink()
            elif current.kind != "absent":
                raise ValueError("临时副本类型变化，不清理")
            # 只移除空容器；不递归删除任何额外成员。
            checked.rmdir()
        except (OSError, ValueError) as error:
            raise OSError(
                "临时内存副本清理未完成，请人工核对：\n"
                + str(retained)
                + "\n目标状态以此前实际恢复阶段为准，不重新执行恢复。\n"
                + str(error)
            ) from error
        temporary = None
        container = None
        container_identity = None
        memory_observation = None

    def release_failed_memory():
        """失败材料没有执行资格；未知残余保留并告知实际位置。"""
        nonlocal temporary, container, container_identity, memory_observation
        if container is None:
            return
        if memory_observation is None:
            diagnostic_report(
                "SaveCopyAs失败残余未确认，未自动删除；请人工核对：\n"
                + str(container)
            )
        else:
            cleanup_memory()
            return
        temporary = None
        container = None
        container_identity = None
        memory_observation = None

    try:
        if report is not None:
            report("扫描已打开的恢复目标")
        choices = scan_restore_targets(session, check_cancel)
        selected = select_target(choices)
        if selected is None:
            return cancelled()
        if selected not in {path for path, _ in choices}:
            raise ValueError("所选目标不属于本次已打开目录")
        target = Path(selected)
        binding = locate_open_workbook(session, target, check_cancel)
        target_id = session._identity(binding[1])
        issue = ""

        while True:
            check_cancel()
            selected_source = select_source(str(target), issue)
            if selected_source is None:
                return cancelled()
            origin = Path(selected_source)
            try:
                validate_excel_filename(origin)
                if not origin.is_absolute():
                    raise ValueError("来源必须为完整绝对路径")
                # 在任何来源COM访问前，先拒绝目标自身和格式错配。
                prepare_restore_source(target, origin, include_content=False)
            except (OSError, ValueError) as error:
                issue = str(error)
                continue
            break

        while True:
            check_cancel()
            version = decide(
                "选择恢复版本",
                "磁盘版本：使用最近保存的文件，不含未保存修改。\n"
                "内存版本：使用当前工作簿最新内容，不保存来源原文件。\n"
                "内存版本要求来源已打开；正在输入的单元格须先确认。\n"
                "来源：" + str(origin),
                (
                    ("disk", "磁盘版本"),
                    ("memory", "内存版本"),
                    ("cancel", "取消恢复"),
                ),
            )
            if version == "cancel":
                return cancelled()
            if version not in ("disk", "memory"):
                raise TypeError("非法恢复版本决定")

            back_to_versions = False
            while True:
                check_cancel()
                try:
                    if version == "disk":
                        source, expected = prepare_restore_source(
                            target, origin, include_content=True,
                        )
                    else:
                        # 用户处理、重试或返回选择已跨越新边界；
                        # 来源COM访问之前重新检查同一元信息资格规则。
                        prepare_restore_source(
                            target, origin, include_content=False,
                        )
                        source_binding = locate_open_workbook(
                            session, origin, check_cancel,
                        )
                        source_app, source_book, _ = source_binding
                        require_ready(source_app)
                        if source_book.HasVBProject is True:
                            require_vba_design_state(source_book.VBProject)
                        source_id = session._identity(source_book)
                        if source_id == target_id:
                            raise ValueError("来源不能是恢复目标本身")

                        container = Path(mkdtemp(
                            prefix=".zipatch_memory_", dir=origin.parent,
                        ))
                        attributes = container.lstat()
                        container_identity = (
                            attributes.st_dev, attributes.st_ino,
                        )
                        temporary = container / ("snapshot" + origin.suffix)
                        if report is not None:
                            report("生成来源内存版本独立副本")
                        source_book.SaveCopyAs(str(temporary))
                        # 此处只确认副本资格和清理所有权；
                        # 完整正文由随后正式材料准备取得，不先持有无用全文。
                        memory_observation = observe_file(temporary)
                        if (
                            memory_observation.kind != "file"
                            or memory_observation.link_count != 1
                            or memory_observation.attributes.st_size <= 0
                        ):
                            raise OSError("未取得非空独立内存副本")
                        if (
                            not workbook_is_open(session, source_app, source_id)
                            or session._identity(source_book) != source_id
                            or path_key(source_book.FullName) != path_key(origin)
                        ):
                            raise ValueError("来源对象或路径在副本生成期间变化")
                        source, expected = prepare_restore_source(
                            target, temporary, include_content=True,
                        )
                        if (
                            source.path != memory_observation.path
                            or source.object_identity
                            != memory_observation.object_identity
                            or source.link_count != memory_observation.link_count
                        ):
                            raise ValueError(
                                "内存副本在完整材料获取期间被替换或改变链接数量；"
                                "不接受同名替代文件，原清理所有权保持"
                            )
                except (session.com_error, OSError, ValueError) as error:
                    # 不把任务协调取消转换成可继续的材料故障。
                    check_cancel()
                    source_binding = source_app = source_book = source_id = None
                    clear_frames(error.__traceback__)
                    diagnostic_report("恢复材料准备未完成：\n" + str(error))
                    release_failed_memory()
                    response = decide(
                        "恢复材料暂未取得",
                        "请结束单元格编辑或关闭Excel对话框，检查来源路径及权限。\n"
                        "处理后点击重试；也可返回选择另一版本。\n"
                        "目标尚未开始恢复。\n原因：" + str(error),
                        (
                            ("retry", "重试"),
                            ("back", "返回选择"),
                            ("cancel", "取消恢复"),
                        ),
                    )
                    check_cancel()
                    if response == "retry":
                        continue
                    if response == "cancel":
                        return cancelled()
                    if response != "back":
                        raise TypeError("非法材料准备决定")
                    back_to_versions = True
                    break
                finally:
                    source_binding = source_app = source_book = source_id = None
                # 成功取得材料后才退出本版本的准备循环。
                break

            if back_to_versions:
                continue
            # 已取得明确版本，退出版本选择循环。
            break

        # 这里只重试无写入的目标准备，不包围正式_restore。
        # 等待期间仍使用最初目标身份和已经取得的恢复材料。
        while True:
            check_cancel()
            try:
                _check_restore_target(session, target, binding, target_id)
                recheck_file(expected)
                recheck_file(source, check_mtime=True)
            except (session.com_error, OSError, ValueError) as error:
                check_cancel()
                clear_frames(error.__traceback__)
                diagnostic_report("恢复目标准备未完成：\n" + str(error))
                response = decide(
                    "请先处理恢复目标",
                    "请结束Excel输入或对话框，并处理只读、额外窗口等限制。\n"
                    "处理后点击重试，原目标和来源选择仍保留。\n"
                    "固定文件已改变或原目标已关闭时，请取消后重新选择。\n"
                    "目标尚未开始备份或恢复。\n原因：" + str(error),
                    (("retry", "重试"), ("cancel", "取消恢复")),
                )
                check_cancel()
                if response == "cancel":
                    return cancelled()
                if response != "retry":
                    raise TypeError("非法目标准备决定")
                continue
            break

        # 正式恢复只执行一次，关闭、发布或重开失败不返回重试循环。
        return _restore(
            session, target, binding, source, expected, origin, version,
            confirm, check_cancel, report,
        )
    finally:
        primary_error = sys.exception()
        try:
            cleanup_memory()
        except (OSError, ValueError) as cleanup_error:
            diagnostic_report(str(cleanup_error))
            if primary_error is None:
                raise
            # 保留主失败及其真实恢复阶段，附加清理故障而非覆盖它。
            primary_error.add_note(str(cleanup_error))
        finally:
            # 当前函数尚未退出，异常帧清理不能替它释放这些局部引用。
            # 临时材料清理结束后，先归还本层目标、来源及IUnknown引用，
            # 再清理已退出帧，最后结束本次STA；不强行Release包装对象。
            source_binding = source_app = source_book = source_id = None
            binding = target_id = None
            clear_excel_exception_frames(sys.exception())
            session.close()
