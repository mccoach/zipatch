# -*- coding: utf-8 -*-

from core.text_search import DEFAULT_BOUNDARY_CODEPOINTS

# --- 默认附加文本 ---

PREAMBLE_TEXT = ("我正在开发缠论分析系统，以下是现有的全量前端代码和开发规范、需求规则等，"
                 "你要全面阅读并充分理解开发与输出规范、功能需求和用户意图，并在后续任务中严格遵守，"
                 "接下来我们需要在这个代码基础上继续修改开发\n")

ENDING_TEXT = (
    "以上现有前端代码全部发送完毕，请全面阅读并充分理解，完成后告诉我，我会继续提出开发需求。\n"
    "我要再次强调，1. 严控范围：只对有明确具体要求的部分做改动，对未明确要求修改的内容要确保全部完美回归；"
    "2. 极简重构（严格遵循奥卡姆剃刀原则，从业务需求反推最本质的解决方案，以最稳妥简洁高效直接的逻辑做根因拉直重构式修改，不做补丁摞补丁的堆砌和头疼医头脚疼医脚的拼凑；"
    "3. 尊重原文（修改代码时，如无必要则不改变原代码中各组块的顺序，便于我对比前后差异，如确有需求必须改变顺序，则应该在注释中说明理由并说清楚是如何调序的）；"
    "4. 查缺补漏（如果明确要求是全量输出，就必须严格全量输出，输出前仔细检查决不允许任何遗漏和省略，因为我要整体替换，绝不允许因任何遗漏省略而导致功能缺损崩溃）；"
    "5. 合规变更（一切修改行为都强制要求严格遵循通用开发规范中“变更控制与交付保障协议（SOP）”规定）；"
    "6. 有序输出（一切文件内容的输出都要放在代码块里，避免格式错乱）；"
    "7. 有效交流（我是个编程小白，要用浅显易懂小白友好的自然语言跟我沟通，不要大量使用代码，我读不懂的，措辞要简洁，挑关键的讲，不要翻来覆去啰里啰嗦的信息轰炸）。"
)

SCAN_PREAMBLE_TEXT = ("全景扫描模式：下列为指定根目录下所有层级的“文件清单”（统一为绝对路径），仅列路径，不包含内容。\n")

SCAN_ENDING_TEXT = ("全景扫描已完成，请针对该目录文件结构帮我编写一个全面而稳妥的 .gitignore文件。")

# --- 默认排除项 ---

DEFAULT_EXCLUDE_FOLDERS = [
    ".git",
    ".github",
    ".vscode",
    "__pycache__",
    "node_modules",
    ".venv",
    "dist",
    "build",
    "public",
    "scripts",
    "tests",
    "dev_tests",
    "var",
    "99_归档",
]

DEFAULT_EXCLUDE_FILES = [
    ".DS_Store",
    "Thumbs.db",
    "README.md",
    "*.md",
    "*.pyc",
    "*.pyo",
    "*.o",
    "*.so",
    "*.dll",
    "*.exe",
    "*.log",
    "*.tmp",
    "*.bak",
    "*.bak1",
    "*.bak2",
    ":",
    "*.jpg",
    "*.jpeg",
    "*.png",
    "*.gif",
    "*.bmp",
    "*.svg",
    "*.ico",
    "*.mp3",
    "*.wav",
    "*.mp4",
    "*.mov",
    "*.avi",
    "*.zip",
    "*.rar",
    "*.tar",
    "*.gz",
    "*.pdf",
    "*.doc",
    "*.docx",
    "*.xls",
    "*.xlsx",
    "*.ppt",
    "*.pptx",
    ".gitignore",
    "*.sqlite",
    "*.sqlite-wal",
    "*.sqlite-shm",
]

# --- 合并/还原协议标记 ---

CODE_HEADER_LINE = "---以下是源代码---"
CODE_FOOTER_LINE = "---源代码结束---"
FILE_SECTION_PREFIX = "---第"
FILE_SECTION_SUFFIX = "个文件---"
FILE_SECTION_MIN_DIGITS = 1


SKIPPED_LOG_FILENAME = "_RESTORE_SKIPPED_FILES_.log"

MERGE_MODES = ("directory", "list", "combined")

# --- 修改包执行器协议常量 ---

PATCH_PROTOCOL_NAME = "ZIPATCH_V3"
PATCH_BOUNDARY_PREFIX = "ZIPATCH_BOUNDARY_"
PATCH_START_PREFIX = f"<<{PATCH_PROTOCOL_NAME}"
PATCH_END = f"<</{PATCH_PROTOCOL_NAME}>>"
PATCH_PROTOCOL_DESCRIPTION = f"{PATCH_PROTOCOL_NAME} 动态 boundary 原文块协议"

SUPPORTED_PATCH_OPS = {
    "write_file",
    "append_text",
    "replace_between",
    "replace_exact",
    "delete_file",
    "delete_dir",
    "rename_file",
    "move_file",
    "copy_file",
    "rename_dir",
    "move_dir",
    "copy_dir",
    "create_dir",
}

PATCH_TEXT_BLOCK_STARTERS = {
    "---PATH": "path",
    "---NEW_PATH": "new_path",
    "---START_MARKER": "start_marker",
    "---END_MARKER": "end_marker",
    "---CONTENT": "content",
    "---OLD": "old",
    "---NEW": "new",
}

# --- 编码 ---

ENCODINGS_TO_TRY = [
    "utf-8-sig",
    "utf-8",
    "gb18030",
    "gbk",
    "latin-1",
]

CONFIG_FILENAME = "zipatch_config.json"

# --- 文本框自动换行默认状态 ---
#
# 说明：
# - 这里保存的是“每个文本框”的 UI 偏好，不是业务数据；
# - key 使用“功能.语义”的稳定命名；
# - create_managed_text_box 只负责按 key 读取和保存；
# - 各业务面板只负责传入自己文本框的唯一 key。
TEXT_WRAP_DEFAULTS = {
    "scan.exclude_folders": True,
    "scan.exclude_files": True,

    "scan.preamble": True,
    "scan.ending": True,
    "merge.exclude_folders": True,
    "merge.exclude_files": True,

    "merge.regular_preamble": True,
    "merge.regular_ending": True,
    "merge.directory_list": True,
    "merge.demand_file_list": True,
    "patch.patch_text": False,
    "patch.result_text": False,
    "patch.protocol_doc_text": True,
    "app.log_text": True,
    "settings.crlf_file_list": True,
    "merge.code_header_line": True,
    "merge.code_footer_line": True,


    "restore.source_text": True,
    "restore.preview_text": True,
    "restore.result_text": False,
    "backup_restore.result_text": False,
    "excel_patch.patch_text": False,
    "excel_patch.result_text": False,
    "excel_patch.protocol_doc_text": True,

}

# --- 主题配色 ---

THEME = {
    "bg": "#e5e2dc",
    "bg_panel": "#ddd9d2",
    "bg_input": "#f2efe9",
    "bg_btn": "#d2cdc4",
    "bg_btn_accent": "#797b72",
    "bg_btn_hover": "#666b62",
    "bg_btn_selected": "#74796f",
    "bg_log": "#f2efe9",
    "fg": "#30332f",
    "fg_dim": "#696c65",
    "fg_label": "#454941",
    "fg_on_dark": "#fffdf7",
    "accent": "#686f61",
    "accent_dim": "#84897c",
    "border": "#b7b3a9",
    "border_light": "#c5c0b6",
    "select_bg": "#737b6d",
    "select_fg": "#fffdf7",
    "warning": "#9b702e",
    "danger": "#a45249",
    "danger_bg": "#f1dfd9",
    "font_main": ("Microsoft YaHei UI", 10),
    "font_title": ("Microsoft YaHei UI", 11, "bold"),
    "font_mono": ("Consolas", 9),
}

# --- 默认配置 ---

DEFAULT_CONFIG = {
    "active_mode": "merge",
    "search": {
        "boundary_codepoints": list(DEFAULT_BOUNDARY_CODEPOINTS),
    },
    "settings": {
        "entry_history_max_items": 20,
        "crlf_file_list": "*.bat\n*.CMD",
        "progress_log_enabled": True,
    },
    "entry_history": {},
    "file_dialog_directories": {},
    "ui": {
        "feature_order": ["scan", "merge", "patch", "restore"],
        "workspace_sash_positions": {},
    },
    "text_wrap": TEXT_WRAP_DEFAULTS,
    "scan": {
        "source_folder": "",
        "output_path": "",
        "exclude_folders": "",
        "exclude_files": "",
        "preamble_text": SCAN_PREAMBLE_TEXT,
        "ending_text": SCAN_ENDING_TEXT,
        "include_size": False,
        "include_date": False,
        "show_actual_path": True,
        "open_after_done": True,
        "force_overwrite": True,
    },
    "merge": {
        "merge_mode": "directory",
        "directory_list_text": "",
        "relative_base_folder": "",
        "output_path": "",
        "exclude_folders": "\n".join(DEFAULT_EXCLUDE_FOLDERS),
        "exclude_files": "\n".join(DEFAULT_EXCLUDE_FILES),
        "preamble_text": PREAMBLE_TEXT,
        "ending_text": ENDING_TEXT,
        "code_header_line": CODE_HEADER_LINE,
        "code_footer_line": CODE_FOOTER_LINE,
        "section_prefix": FILE_SECTION_PREFIX,
        "section_suffix": FILE_SECTION_SUFFIX,
        "section_min_digits": FILE_SECTION_MIN_DIGITS,
        "open_after_done": True,
        "force_overwrite": True,
        "demand_file_list_text": "",
        "normalize_text_newlines": False,
        "record_file_mtime": True,
        "show_actual_path": True,
    },
    "restore": {
        "source_text": "",
        "last_result_text": "",
        "target_folder": "",

        "backup_dir": "",
        "target_mode": "directory",

        "existing_file_policy": "overwrite",
        "open_after_done": True,
        "normalize_text_newlines": False,
    },
    "patch": {
        "project_root": "",

        "allow_delete": False,
        "allow_multi_replace_exact": False,
        "normalize_text_newlines": True,

        "backup_dir": "99_归档/AI文件修改备份",

        "patch_text": "",
        "last_result_text": "",
        "open_backup_after_done": False,
        "protocol_doc_source_path": "",
    },
    "backup_restore": {
        "restore_source_dir": "",
        "backup_dir": "",
        "keep_restore_source_path": True,
        "open_backup_after_done": False,
        "last_result_text": "",
    },
    "excel_patch": {
        "patch_text": "",
        "last_result_text": "",
        "open_backup_after_done": False,
        "protocol_doc_source_path": "",
    },
    "vba_merge": {
        "output_path": "",
        "force_overwrite": True,
        "open_after_done": True,

        "sheet_values": True,
        "sheet_formulas": True,
        "sheet_formula_results": True,
        "sheet_borders": False,
        "sheet_validation": False,
        "sheet_display_formats": False,
        "sheet_number_formats": True,
        "sheet_styles": True,
        "sheet_conditions": True,
        "sheet_merges": True,
        "sheet_layout": True,
        "workbook_names": True,
        "sheet_tables": True,
        "sheet_interaction": True,
        "sheet_fills": True,
        "workbook_environment": True,
        "vba_references": True,
        "workbook_dependencies": True,
        "sheet_structure": True,
        "sheet_filters": True,
        "sheet_annotations": True,
        "sheet_links": True,
        "sheet_sources": True,
    },
    "favorites": {
        "scan_preamble": [],
        "scan_ending": [],
        "scan_exclude_folders": [],
        "scan_exclude_files": [],

        "merge_regular_preamble": [],
        "merge_regular_ending": [],
        "merge_exclude_folders": [],
        "merge_exclude_files": [],

        "merge_code_header_line": [],
        "merge_code_footer_line": [],


        "merge_directory_list": [],
        "demand_file_list": [],
        "demand_preamble": [],
        "demand_ending": [],
        "patch_text": [],
        "excel_patch_text": [],
        "crlf_file_list": [],
    },
}
