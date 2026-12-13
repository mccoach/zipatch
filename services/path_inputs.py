# -*- coding: utf-8 -*-

"""单行路径输入的只读字段契约。

不读取普通文件正文、不创建目录、不弹授权窗口、不改变权限。
实时结果不是正式业务资格；各业务入口保持原来的重新检查。
"""

from dataclasses import dataclass
from pathlib import Path

from core.path_validation import strip_outer_quotes
from services.demand_rules import check_cancel


@dataclass(frozen=True)
class PathInputFeedback:
    state: str
    message: str

    def __post_init__(self):
        if self.state not in ("valid", "error", "authorization", "optional"):
            raise ValueError("路径反馈状态非法")


def _directory_feedback(path, cancel, *, allow_missing=False):
    from core.link_paths import LinkAccessDenied, inspect_link_path

    check_cancel(cancel)
    try:
        observed = inspect_link_path(
            path, follow_final_link=True,
            authorize_link=lambda definition, nominal: False,
        )
    except LinkAccessDenied as error:
        return PathInputFeedback(
            "authorization",
            "检查停在未授权链接节点：" + str(error.nominal_path)
            + "；未进入其引用目标。正式业务按自身许可处理。",
        )
    except (OSError, ValueError) as error:
        return PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    if observed.kind == "directory":
        return PathInputFeedback(
            "valid", "已定位到现有普通文件夹：" + str(observed.nominal_path),
        )
    if observed.kind == "absent" and allow_missing:
        return PathInputFeedback(
            "valid", "合法待创建文件夹位置：" + str(observed.nominal_path)
            + "；实时检查没有创建目录，也没有确认写权限。",
        )
    return PathInputFeedback(
        "error", "文件夹不存在或实体类型不符：" + str(observed.nominal_path),
    )


def check_source_directory(snapshot, cancel):
    selected = strip_outer_quotes(snapshot[0])
    if not selected:
        return PathInputFeedback("error", "源文件夹不能为空")
    # 扫描来源沿用正式来源任务允许普通相对输入的政策。
    return _directory_feedback(Path(selected), cancel)


def check_project_root(snapshot, cancel):
    from core.recovery_paths import checked_root

    selected = strip_outer_quotes(snapshot[0])
    if not selected:
        return PathInputFeedback("error", "项目根文件夹不能为空")
    check_cancel(cancel)
    try:
        # 项目定位根本身拒绝链接，不套用扫描来源的链接授权政策。
        target = checked_root(selected)
    except (OSError, ValueError) as error:
        return PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return PathInputFeedback(
        "valid", "现有普通项目根文件夹：" + str(target)
        + "；包内工作范围仍由正式预演检查。",
    )


def check_relative_base(snapshot, cancel):
    selected = strip_outer_quotes(snapshot[0])
    if not selected:
        return PathInputFeedback(
            "optional", "全部来源规则为绝对路径时可以留白；相对规则仍需要明确基准。",
        )
    if not Path(selected).is_absolute():
        return PathInputFeedback("error", "相对规则基准必须是明确绝对路径")
    return _directory_feedback(Path(selected), cancel)


def check_output_file(snapshot, cancel):
    from core.paths import resolve_output_path
    from core.recovery_paths import entity_type_from_attributes

    check_cancel(cancel)
    try:
        # 复用现行补.txt、绝对文件位置和输出安全契约。
        target = Path(resolve_output_path(snapshot[0]))
        try:
            attributes = target.lstat()
        except FileNotFoundError:
            result = PathInputFeedback(
                "valid", "合法待创建输出文件：" + str(target)
                + "；没有创建文件或目录，没有确认写权限。",
            )
        else:
            if entity_type_from_attributes(target, attributes) != "file":
                result = PathInputFeedback(
                    "error", "输出目标不是普通文件：" + str(target),
                )
            else:
                result = PathInputFeedback(
                    "valid", "现有输出文件：" + str(target)
                    + "；覆盖仍由正式流程决定。",
                )
    except (OSError, ValueError) as error:
        result = PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return result


def check_patch_backup(snapshot, cancel):
    from services.patch_backup import resolve_backup_base_dir
    from core.recovery_paths import entity_type_from_attributes

    value, project = snapshot
    check_cancel(cancel)
    try:
        # 保留该业务的相对／绝对、环境变量和用户目录展开政策。
        target = resolve_backup_base_dir(project, value)
        try:
            attributes = target.lstat()
        except FileNotFoundError:
            result = PathInputFeedback(
                "valid", "合法待创建备份位置：" + str(target)
                + "；正式预演仍检查材料隔离。",
            )
        else:
            if entity_type_from_attributes(target, attributes) != "directory":
                result = PathInputFeedback(
                    "error", "备份位置不是普通文件夹：" + str(target),
                )
            else:
                result = PathInputFeedback(
                    "valid", "现有备份保存位置：" + str(target)
                    + "；正式任务将在其中新建独立备份。",
                )
    except (OSError, ValueError) as error:
        result = PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return result


def check_split_target(snapshot, cancel):
    from services.restore_service import _native_path

    value, mode = snapshot
    selected = strip_outer_quotes(value)
    if not selected and mode == "in_place":
        return PathInputFeedback(
            "optional", "原位模式的全部容器路径为绝对路径时可以留白。",
        )
    try:
        target = _native_path(selected)
        if not target.is_absolute():
            raise ValueError("目标文件夹／相对路径基准必须是明确绝对路径")
    except ValueError as error:
        return PathInputFeedback("error", str(error))
    return _directory_feedback(target, cancel, allow_missing=True)


def check_split_backup(snapshot, cancel):
    from services.restore_service import _native_path
    from core.recovery_paths import checked_chain, entity_type_from_attributes

    check_cancel(cancel)
    try:
        target = _native_path(strip_outer_quotes(snapshot[0]))
        if not target.is_absolute():
            raise ValueError("拆分备份位置必须是明确绝对路径")
        target = checked_chain(target)
        try:
            attributes = target.lstat()
        except FileNotFoundError:
            result = PathInputFeedback(
                "valid", "合法待创建拆分备份位置：" + str(target),
            )
        else:
            if entity_type_from_attributes(target, attributes) != "directory":
                raise ValueError("拆分备份位置必须是普通文件夹")
            result = PathInputFeedback(
                "valid", "现有拆分备份位置：" + str(target),
            )
    except (OSError, ValueError) as error:
        result = PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return result


def check_restore_source(snapshot, cancel):
    from core.recovery_paths import checked_chain

    selected = strip_outer_quotes(snapshot[0])
    if not selected or not Path(selected).is_absolute():
        return PathInputFeedback("error", "备份来源必须是明确绝对任务文件夹")
    check_cancel(cancel)
    try:
        target, chain = checked_chain(selected, include_observation=True)
        if chain[-1][1] != "directory":
            raise ValueError("备份来源不是现有普通文件夹")
        result = PathInputFeedback(
            "valid", "现有备份来源文件夹：" + str(target)
            + "；实时检查没有读取清单，正式预演仍验证完整备份依据。",
        )
    except (OSError, ValueError) as error:
        result = PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return result


def check_restore_backup(snapshot, cancel):
    from core.recovery_paths import checked_chain

    selected = strip_outer_quotes(snapshot[0])
    if not selected or not Path(selected).is_absolute():
        return PathInputFeedback("error", "还原前备份位置必须是明确绝对路径")
    check_cancel(cancel)
    try:
        target, chain = checked_chain(selected, include_observation=True)
        if chain[-1][1] not in ("directory", "absent"):
            raise ValueError("还原前备份位置不是普通文件夹或合法缺失位置")
        result = PathInputFeedback(
            "valid", "还原前备份位置：" + str(target)
            + "；待创建位置允许，来源隔离仍由正式预演检查。",
        )
    except (OSError, ValueError) as error:
        result = PathInputFeedback(
            "error", type(error).__name__ + "：" + str(error),
        )
    check_cancel(cancel)
    return result
