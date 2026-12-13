# -*- coding: utf-8 -*-

"""两个修改页面共用协议查看及Markdown更新交互。"""

import tkinter as tk
from pathlib import Path
from tkinter import TclError, filedialog

from core.constants import THEME
from core.content_publication import ContentPublicationError
from core.paths import get_app_dir, get_initial_dir_from_path, is_frozen_app
from services.patch_protocol_doc_service import get_patch_protocol_doc
from services.patch_protocol_doc_sync import (
    apply_protocol_doc_update, invalidate_protocol_doc_update,
    is_protocol_doc_update_available, preview_protocol_doc_update,
)
from ui.dialogs import create_managed_text_box
from ui.message_dialogs import safe_ask_yes_no, safe_show_error, safe_show_info
from ui.text_editor import set_text_value
from ui.theme import styled_button, styled_frame
from ui.window_manager import (
    center_window, register_popup, take_modal_control, unregister_popup,
)


WINDOWS = {
    "text": (
        "patch", "修改包协议规范",
        "Zipatch_V3_修改包协议规范.md", "patch.protocol_doc_text",
    ),
    "excel": (
        "excel_patch", "Excel信息修改协议规范",
        "Excel信息修改唯一版本协议.md", "excel_patch.protocol_doc_text",
    ),
}


class ProtocolDocWindow:
    def __init__(self, panel, doc_kind):
        if doc_kind not in WINDOWS:
            raise ValueError("协议窗口类别非法")
        page, title, filename, wrap_key = WINDOWS[doc_kind]
        if (
            panel.config_key != page
            or panel.cfg is not panel.commits.manager.config_data[page]
        ):
            raise ValueError("协议窗口与页面配置不对应")
        self.panel = panel
        self.doc_kind = doc_kind
        self.filename = filename
        self.closed = False
        doc = get_patch_protocol_doc(doc_kind)
        self.dialog = tk.Toplevel(panel.root)
        dialog = self.dialog
        dialog.title(title)
        dialog.configure(bg=THEME["bg"])
        dialog.transient(panel.root)
        take_modal_control(dialog)
        center_window(dialog, 980, 740)
        self.description = tk.StringVar(
            master=dialog, value=self.source_description(doc),
        )
        tk.Label(
            dialog, textvariable=self.description,
            bg=THEME["bg"], fg=THEME["fg_dim"],
            font=THEME["font_main"], anchor="w", wraplength=930,
        ).pack(fill="x", padx=16, pady=(12, 4))
        body = styled_frame(dialog)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        self.text = create_managed_text_box(
            body, "协议规范内容", doc.content, height=30, mono=True,
            readonly=True, commits=panel.commits, enable_favorites=False,
            enable_clear=False, wrap_config_key=wrap_key,
        )
        bottom = styled_frame(dialog)
        bottom.pack(fill="x", padx=16, pady=(4, 14))
        if is_protocol_doc_update_available():
            styled_button(
                bottom, "从 Markdown 更新", self.update, width=16,
            ).pack(side="left")
        styled_button(bottom, "关闭", self.close, width=10).pack(side="right")
        register_popup(dialog, self.close)

    def source_description(self, doc):
        text = "当前显示：内置" + (
            "修改包协议规范" if self.doc_kind == "text"
            else "Excel信息修改协议规范"
        )
        if doc.updated_at:
            text += "    更新时间：" + doc.updated_at
        if doc.source_sha256:
            text += "    指纹：" + doc.source_sha256[:12] + "..."
        return text

    def close(self):
        if self.panel.commits.operation_depth:
            return False
        if not self.closed:
            unregister_popup(self.dialog)
            self.dialog.destroy()
            self.closed = True
        return True

    def update(self):
        if self.closed or self.panel.commits.operation_depth:
            return
        with self.panel.commits.operation():
            self._update()

    def _update(self):
        panel, dialog = self.panel, self.dialog
        if is_frozen_app():
            safe_show_error(
                "当前环境不支持更新", "请在源码环境更新后重新封装。", dialog,
            )
            return
        current = panel.cfg["protocol_doc_source_path"]
        selected = filedialog.askopenfilename(
            title="选择" + dialog.title() + " Markdown 源文档",
            initialdir=get_initial_dir_from_path(current) or str(get_app_dir()),
            initialfile=Path(current).name if current else self.filename,
            filetypes=[("Markdown Documents", "*.md"), ("All Files", "*.*")],
            parent=dialog,
        )
        if not selected:
            return
        selected = str(Path(selected).expanduser())
        panel.commits.manager.accept(
            panel.cfg, {"protocol_doc_source_path": selected},
        )
        if not panel.commits.finish(dialog, include_session=True).persisted:
            return
        preview = None
        publication = None
        stage = "确认前固定来源、目标及完整模块成果准备"
        try:
            preview = preview_protocol_doc_update(selected, doc_kind=self.doc_kind)
            if not preview.has_difference:
                safe_show_info(
                    "无需更新", "所选文档与当前内置文档内容一致。", dialog,
                )
                return
            message = (
                f"当前内置字符数：{preview.embedded_length}\n"
                f"当前指纹：{preview.embedded_sha256}\n\n"
                f"源文档：{preview.source_path}\n编码：{preview.source_encoding}\n"
                f"字符数：{preview.source_length}\n指纹：{preview.source_sha256}\n\n"
                f"本次固定目标：{preview.target_observation.path}\n"
                "只更新本窗口所属协议，不修改另一份协议。\n"
                "完整模块已生成并完成非执行式语法检查。\n"
                "确认后只发布本次固定成果；来源或目标变化则停止。\n\n"
                "是否更新内置协议文档？"
            )
            stage = "当次更新确认"
            if not safe_ask_yes_no("发现协议文档差异", message, dialog):
                return
            stage = "固定模块成果正式发布"
            publication = apply_protocol_doc_update(preview)
            stage = "正式模块加载"
            refreshed = get_patch_protocol_doc(self.doc_kind)
            stage = "协议正文显示刷新"
            self.text.configure(state="normal")
            try:
                set_text_value(self.text, refreshed.content)
            finally:
                self.text.configure(state="disabled")
            stage = "协议来源描述刷新"
            self.description.set(self.source_description(refreshed))
            stage = "更新完成日志"
            panel.log("内置协议规范已更新：" + str(publication.target))
            panel.set_status("内置协议文档已更新")
            stage = "更新完成提示"
            safe_show_info(
                "更新完成",
                "内置协议文档已更新；发布 exe 时请重新封装。\n"
                "更新说明不增加程序尚未实现的操作能力。",
                dialog,
            )
        except ContentPublicationError as error:
            receipt = error.result
            title = (
                "模块原对象写回未完整结束"
                if receipt.mechanism == "in_place" else
                "模块替换结果未知" if receipt.replacement == "unknown" else
                "模块已替换，后续确认未完成"
                if receipt.replacement == "replaced" else
                "模块发布前复核未通过"
            )
            safe_show_error(
                title,
                "本次模块发布没有完整成功，不刷新协议显示。\n"
                "目标改变、正文完成、确认和应急状态如下；"
                "不自动重试或回滚，请重新建立更新任务。\n\n" + str(error),
                dialog,
            )
        except (OSError, ValueError, SyntaxError, ImportError, TclError) as error:
            if publication is not None:
                safe_show_error(
                    "模块已提交，后续处理未完成",
                    f"正式模块已经确认发布：{publication.target}\n"
                    f"发布机制：{publication.mechanism}\n失败阶段：{stage}\n"
                    "加载、显示或附属处理未完成，不代表模块未修改。\n"
                    "未自动回滚；请重新打开协议窗口或重启后核对。\n\n"
                    + str(error),
                    dialog,
                )
            else:
                safe_show_error(
                    "协议模块未提交",
                    f"失败阶段：{stage}\n"
                    "没有取得模块发布成功结果，不通过旧入口继续更新。\n\n"
                    + str(error),
                    dialog,
                )
        finally:
            if preview is not None:
                invalidate_protocol_doc_update(preview)