# -*- coding: utf-8 -*-

"""统一Excel读取使用的VBA工程与组件原生能力。

不发现应用、不扫描工作簿、不拥有STA或原生引用生命周期。
固定绑定由统一读取器拥有，本模块消费明确对象和身份查询能力。
"""


VBA_DESIGN_MODE = 2


def vba_component_inventory(project, identity):
    """取得组件名称、类型及原生身份，不读取源码。"""
    return tuple(
        (str(component.Name), int(component.Type), identity(component))
        for component in project.VBComponents
    )


def require_vba_design_state(project):
    """拒绝保护、运行、中断和未知状态，不改变工程状态。"""
    if int(project.Protection) != 0:
        raise ValueError("VBA 工程受保护；不解除保护或读取通过子集")
    mode = int(project.Mode)
    if mode != VBA_DESIGN_MODE:
        raise ValueError(
            "VBA 工程不处于设计状态；"
            f"状态值={mode}（0=运行，1=中断，2=设计）。"
            "不停止宏、不重置调试状态。"
        )


def resolve_vba_component(binding, choice, identity):
    """从固定工程定位原组件，不按同名接受替代对象。"""
    component = binding["project"].VBComponents.Item(choice.name)
    expected = next(
        identifier for name, kind, identifier in binding["inventory"]
        if name == choice.name and kind == choice.kind
    )
    if (
        identity(component) != expected
        or int(component.Type) != choice.kind
    ):
        raise ValueError(f"原组件对象或类型变化：{choice.name}")
    return component
