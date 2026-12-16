# -*- coding: utf-8 -*-

"""两个协议的明确内置来源；运行时不读取外部Markdown。"""

import importlib
import sys
from dataclasses import dataclass

from services import excel_protocol_doc, patch_protocol_doc


# 固定正文使用明确导入，使源码与PyInstaller构建消费同一模块集合。
# 不使用字符串动态查找，也不增加外置文件或旧正文回退。
PROTOCOL_MODULES = {
    "text": patch_protocol_doc,
    "excel": excel_protocol_doc,
}


@dataclass
class PatchProtocolDoc:
    content: str
    source_path: str
    source_sha256: str
    updated_at: str


def get_patch_protocol_doc(doc_kind="text"):
    if type(doc_kind) is not str or doc_kind not in PROTOCOL_MODULES:
        raise ValueError("协议类别必须为text或excel")
    module = PROTOCOL_MODULES[doc_kind]
    if not bool(getattr(sys, "frozen", False)):
        module = importlib.reload(module)
    return PatchProtocolDoc(
        module.PATCH_PROTOCOL_DOC_TEXT,
        module.PATCH_PROTOCOL_DOC_SOURCE_PATH,
        module.PATCH_PROTOCOL_DOC_SOURCE_SHA256,
        module.PATCH_PROTOCOL_DOC_UPDATED_AT,
    )