# -*- coding: utf-8 -*-

"""两个协议的明确内置来源；运行时不读取外部Markdown。"""

import importlib
import sys
from dataclasses import dataclass


PROTOCOL_MODULES = {
    "text": "services.patch_protocol_doc",
    "excel": "services.excel_protocol_doc",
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
    module = importlib.import_module(PROTOCOL_MODULES[doc_kind])
    if not bool(getattr(sys, "frozen", False)):
        module = importlib.reload(module)
    return PatchProtocolDoc(
        module.PATCH_PROTOCOL_DOC_TEXT,
        module.PATCH_PROTOCOL_DOC_SOURCE_PATH,
        module.PATCH_PROTOCOL_DOC_SOURCE_SHA256,
        module.PATCH_PROTOCOL_DOC_UPDATED_AT,
    )