# -*- coding: utf-8 -*-


def get_feature_registry():
    """
    功能注册表。

    主窗口不直接知道每个功能怎么创建，
    只通过这里拿到 key、标题、面板类。
    """

    from panels.scan_panel import ScanPanel
    from panels.merge_panel import MergePanel
    from panels.restore_panel import RestorePanel
    from panels.patch_panel import PatchPanel
    from panels.backup_restore_panel import BackupRestorePanel
    from panels.vba_merge_panel import VbaMergePanel
    from panels.excel_patch_panel import ExcelPatchPanel

    return {
        "scan": {
            "title": "路径全景扫描",
            "panel_class": ScanPanel,
            "default_order": 10,
        },
        "merge": {
            "title": "文本代码合并",
            "panel_class": MergePanel,
            "default_order": 20,
        },
        "restore": {
            "title": "文本代码拆分",
            "panel_class": RestorePanel,
            "default_order": 30,
        },
        "patch": {
            "title": "文本代码修改",
            "panel_class": PatchPanel,
            "default_order": 40,
        },
        "backup_restore": {
            "title": "文本代码备份还原",
            "panel_class": BackupRestorePanel,
            "default_order": 50,
        },
        "vba_merge": {
            "title": "Excel信息导出",
            "panel_class": VbaMergePanel,
            "default_order": 60,
        },
        "excel_patch": {
            "title": "Excel信息修改",
            "panel_class": ExcelPatchPanel,
            "default_order": 70,
        },
    }
