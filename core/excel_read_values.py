# -*- coding: utf-8 -*-

"""已取得Excel返回的纯数据表达；不访问COM、不解释业务或发布文件。

普通值保持原有紧凑表示，特殊类型明确携带表达方式。
未知对象不调用str、repr或默认成员，不把类型记录冒充完整内容。
"""

import base64
import math
from inspect import getattr_static


def is_native_read_object(value):
    """静态识别已有COM包装，不执行getter或未知默认成员。

    仅用于决定是否可以使用已授权对象接口，不证明对象完整可读。
    """
    return value is not None and getattr_static(value, "_oleobj_", None) is not None
from datetime import date, datetime, time
from decimal import Decimal


def represent_read_value(value):
    """将已取得值转换为普通快照，不以返回类型预设拒绝来源。

    字典和数组递归表达，保留数组顺序和空成员。
    这里只消费已有返回，不承担对象展开、身份查询或读取授权。
    """
    kind = type(value)
    if value is None or kind in (str, bool, int):
        return value
    if kind is float:
        if math.isfinite(value):
            return value
        return {
            "status": "已读取",
            "PythonType": "builtins.float",
            "Representation": value.hex(),
            "RepresentationMeaning": "非有限浮点原值表示，不是空值",
        }
    if kind in (tuple, list):
        return tuple(represent_read_value(member) for member in value)
    if kind is dict:
        if all(type(field) is str for field in value):
            return {
                field: represent_read_value(member)
                for field, member in value.items()
            }
        return {
            "status": "已读取",
            "PythonType": "builtins.dict",
            "Entries": [
                {
                    "Key": represent_read_value(field),
                    "Value": represent_read_value(member),
                }
                for field, member in value.items()
            ],
            "RepresentationMeaning": "键值项表示，未将非字符串键强转为文字",
        }
    if kind is bytes:
        return {
            "status": "已读取",
            "PythonType": "builtins.bytes",
            "Base64": base64.b64encode(value).decode("ascii"),
            "RepresentationMeaning": "已有返回字节的Base64表示，未读取其他资源",
        }
    if kind is Decimal:
        return {
            "status": "已读取",
            "PythonType": "decimal.Decimal",
            "Representation": str(value),
            "RepresentationMeaning": "十进制原值表示，未转换为二进制浮点",
        }
    if isinstance(value, (datetime, date, time)):
        return {
            "status": "已读取",
            "PythonType": kind.__module__ + "." + kind.__qualname__,
            "Representation": value.isoformat(),
            "RepresentationMeaning": "日期或时间返回的ISO表示，未转换时区",
        }
    return {
        "status": "未输出",
        "PythonType": kind.__module__ + "." + kind.__qualname__,
        "reason": (
            "调用已成功返回；当前表达仅保留Python类型，"
            "未保存该对象或特殊类型的完整内容；"
            "未执行未知对象默认成员、字符串转换或递归读取"
        ),
    }


def read_quantity(raw):
    """仅为枚举派生数量；不能解释时返回None，原值由调用方保留。

    不接受布尔值、数字字符串、负数或小数作为索引数量。
    返回None不是来源调用失败，也不是数量为零。
    """
    if type(raw) is int and raw >= 0:
        return raw
    if (
        type(raw) is float and math.isfinite(raw)
        and raw >= 0 and raw.is_integer()
    ):
        return int(raw)
    return None