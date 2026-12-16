# -*- coding: utf-8 -*-

"""Excel修改和整本恢复共用的定位、副本与临时设置。

只提供明确原生动作，不自行确认、不决定恢复来源或工作范围。
"""

import os
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from core.file_observation import observe_file
from core.recovery_paths import checked_chain
from core.vba_text import validate_excel_filename
from services.excel_failure import ExcelSettingsRestoreError, ExcelTaskCancelled


def path_key(value):
    return os.path.normcase(os.path.abspath(os.fspath(value)))


def locate_open_workbook(session, path, check_cancel):
    target = Path(path)
    validate_excel_filename(target)
    if not target.is_absolute():
        raise ValueError("工作簿必须是完整绝对路径")
    checked_chain(target)
    session._discover_applications(check_cancel)
    matches = []
    discovered = []
    for application, _, pid in session._applications:
        books = application.Workbooks
        count = books.Count
        if type(count) is not int or count < 0:
            raise ValueError("工作簿集合数量非法")
        for number in range(1, count + 1):
            check_cancel()
            workbook = books.Item(number)
            fullname = workbook.FullName
            if type(fullname) is not str:
                raise ValueError("工作簿FullName未返回字符串")
            matched = path_key(fullname) == path_key(target)
            discovered.append((pid, fullname, matched))
            if matched:
                matches.append((application, workbook, pid))
        if books.Count != count:
            raise ValueError("定位期间工作簿集合变化")
    if len(matches) != 1:
        lines = [
            "指定已打开工作簿定位失败。",
            "修改包WORKBOOK：" + str(target),
            f"完整路径匹配数量：{len(matches)}；要求恰好1个。",
            "",
            "【本次实际发现的已打开工作簿】",
        ]
        if discovered:
            lines.extend(
                f"- PID {pid}｜{fullname}｜"
                + ("路径匹配" if matched else "路径不匹配")
                for pid, fullname, matched in discovered
            )
        else:
            lines.append("没有取得已打开工作簿路径；不据此认定Excel没有打开。")
        lines.extend((
            "",
            "【修改包排错办法】",
            "零个匹配：对照上述实际FullName与WORKBOOK，"
            "核对文件名、文件夹及另存为后的实际路径。",
            "多个匹配：同一路径被多个对象打开，"
            "请在Excel中自行处理重复打开后重新预演。",
            "只修改包内WORKBOOK原文，不改boundary或组件名来尝试绕过定位。",
            "如果没有列出所需对象，请确认它已打开、已结束输入或对话框，"
            "并核对Excel与Zipatch的运行权限。",
            "本程序未自动打开文件，不采用活动对象或相似名称代替。",
        ))
        raise ValueError("\n".join(lines))
    return matches[0]


def workbook_is_open(session, application, identifier):
    books = application.Workbooks
    return any(
        session._identity(books.Item(number)) == identifier
        for number in range(1, books.Count + 1)
    )


def require_ready(application):
    if application.Ready is not True:
        raise ValueError("Excel未就绪，请先结束输入或对话框")
    state = application.CalculationState
    if type(state) is not int or state != 0:
        raise ValueError("Excel计算未完成；不主动计算或等待重试")


@contextmanager
def temporary_application_settings(session, application, settings):
    """改变前登记归还责任；各项恢复失败不阻止其余恢复。"""
    restore = []
    try:
        for field, desired in settings:
            original = getattr(application, field)
            if type(original) is not type(desired):
                raise ValueError("应用设置类型未确定：" + field)
            if original != desired:
                restore.append((field, original))
                setattr(application, field, desired)
            if getattr(application, field) != desired:
                raise ValueError("应用设置未成立：" + field)
        yield
    finally:
        primary_error = sys.exception()
        failures = []
        for field, original in reversed(restore):
            try:
                setattr(application, field, original)
                if getattr(application, field) != original:
                    raise ValueError("恢复值不符")
            except (session.com_error, OSError, ValueError) as error:
                failures.append(field + "：" + str(error))
        if failures:
            failure = ExcelSettingsRestoreError(
                "Excel临时设置恢复失败，请人工核对；"
                "此前修改、备份、关闭或替换事实仍以所属任务报告为准。",
                failures, primary_error,
            )
            if primary_error is not None and not isinstance(
                primary_error,
                (session.com_error, OSError, ValueError, ExcelTaskCancelled),
            ):
                # 不把程序缺陷改成可处理的业务错误。
                # 原异常继续传播；完整诊断同时保留设置归还失败。
                primary_error.add_note(str(failure))
            else:
                raise failure from primary_error


def save_workbook_copy(workbook, target, *, restoring=False):
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    separator = "_恢复前_" if restoring else "_"
    destination = target.with_name(
        target.stem + separator + stamp + target.suffix
    )
    observed = observe_file(destination)
    if observed.kind != "absent":
        raise ValueError("同秒副本名称已存在；不覆盖，请稍后建立新任务")
    # Excel的保存接口不是排他文件锁。自用时不要并发创建同名副本。
    workbook.SaveCopyAs(str(destination))
    actual = observe_file(destination)
    if (
        actual.kind != "file" or actual.link_count != 1
        or actual.attributes.st_size <= 0
    ):
        raise OSError("SaveCopyAs未取得非空独立普通副本：" + str(destination))
    return str(destination)


def scan_restore_targets(session, check_cancel):
    """恢复选择只取得已打开路径和PID，不读取工作簿正文。"""
    session._discover_applications(check_cancel)
    choices = []
    seen = set()
    for application, _, pid in session._applications:
        require_ready(application)
        books = application.Workbooks
        count = books.Count
        if type(count) is not int or count < 0:
            raise ValueError("工作簿集合数量非法")
        for number in range(1, count + 1):
            check_cancel()
            workbook = books.Item(number)
            path = workbook.FullName
            if type(path) is not str:
                raise ValueError("工作簿FullName未返回字符串")
            if not Path(path).is_absolute():
                continue
            try:
                validate_excel_filename(path)
            except ValueError:
                continue
            key = path_key(path)
            if key in seen:
                raise ValueError("同一路径对应多个已打开对象，请处理重复打开后再恢复")
            seen.add(key)
            choices.append((path, pid))
        if books.Count != count:
            raise ValueError("恢复目标扫描期间工作簿集合变化")
    if not choices:
        raise ValueError("没有发现支持的已打开目标工作簿；请先打开目标再恢复")
    return tuple(choices)