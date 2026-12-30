# -*- coding: utf-8 -*-

"""原生消息和风险确认；错误展示统一提供简短操作引导。

引导只补充展示，不改变校验、业务结果、执行资格或失败处理政策。
文件修改与恢复失败不建议盲目重放；完整原始原因始终保留。
"""

import sys
from tkinter import messagebox, TclError


GUIDANCE_HEADING = "【正确填写／处理办法】"


def error_guidance(title, message):
    """按已有提示的主题补充操作说明，不据文字推断实际副作用。

    具体原因已经给出引导时直接沿用。
    关键词仅选择展示建议，不用于判断任务成功、回滚或磁盘状态。
    未能明确分类的错误不编造输入字段、路径或恢复结论。
    """
    text = str(message)
    if (
        GUIDANCE_HEADING in text
        or "【修改包排错办法】" in text
        or "【范围填写办法】" in text
    ):
        return ""
    subject = str(title) + "\n" + text

    # 状态及保存类先于一般输入类：原因链可能包含路径或协议文字，
    # 不能因此把已经发生的操作误导成单纯填写问题。
    if any(word in subject for word in (
        "配置保存失败", "结果未持久化", "内容未保存",
        "内容未保存", "结果保存失败", "输出配置无效，未退出",
    )):
        return (
            "先处理上方保存原因，例如关闭占用配置文件的编辑器，"
            "或检查程序文件夹的写权限，再使用原保存入口。\n"
            "只重试保存，不重新执行修改、拆分或恢复；"
            "不要删除原配置文件来消除错误。"
        )
    if any(word in subject for word in (
        "回滚未完成", "回滚未完整", "恢复未完整", "恢复失败",
        "正式恢复", "整本恢复未完整", "还原前备份失败",
        "模块已提交", "模块已替换", "模块原对象写回",
        "模块替换结果", "模块发布前", "模块替换后",
        "成果文件已替换", "成果文件替换结果",
        "原对象写回", "辅助日志", "辅助输出", "发布未完整",
        "执行失败", "修改失败", "任务未完整结束",
        "流程未完整结束", "程序异常", "业务动作已完成",
    )):
        return (
            "先查看报告中的实际阶段、已完成项和备份位置，"
            "不要直接重放原任务。\n"
            "例如：文件已替换但重开失败，应先核对目标文件和备份；"
            "仅结果保存失败时，只处理保存，不再次修改文件。\n"
            "原因仍不明确时，提交本次输入和完整运行日志，"
            "不要手工删除备份或未知残余。"
        )
    if any(word in subject for word in (
        "备份失败", "副本保存失败", "SaveCopyAs",
    )):
        return (
            "检查上方副本路径是否可写、是否被其他程序占用；"
            "同秒副本重名时，稍后重新建立任务，不覆盖旧副本。\n"
            "例如：原文件为“月报.xlsm”，副本为"
            "“月报_20261230131800.xlsm”。"
            "失败残余先人工核对，不直接删除或当作完整备份使用。"
        )
    if any(word in subject for word in (
        "范围无效", "范围填写", "区域语法", "区域越出",
        "范围与UsedRange", "范围与 UsedRange",
        "区域只允许", "逗号之间", "区域起点",
    )):
        return (
            "范围示例：A1；A1:F10；1:10；A:F；"
            "A1:F10,H1:H10。\n"
            "使用半角冒号和逗号，起点在前、终点在后；"
            "留白使用UsedRange。明确范围须与UsedRange相交。"
        )
    if any(word in subject for word in (
        "选择或范围", "至少选择一个模块", "至少选择一项工作表",
        "所选组件编号", "所选工作表编号",
    )):
        return (
            "先勾选要导出的模块或工作表；选择工作表时，"
            "至少开启一项所需内容。\n"
            "例如：勾选“订单明细”和“值（非公式）”，"
            "范围填A1:F10，或留白使用UsedRange，再点击“读取并导出”。"
        )
    if any(word in subject for word in (
        "边界设置", "码点", "全词匹配边界",
    )):
        return (
            "可见字符直接填写，例如“，。；”；"
            "空格、换行等通过勾选设置。\n"
            "添加码点可填U+200B或FEFF，不填写正则表达式；"
            "修改后点击“保存设置”。"
        )
    if any(word in subject for word in (
        "容器标记", "开始标记", "结束标记",
        "序号最小位数", "序号左右", "输出参数未接受",
    )):
        return (
            "开始和结束标记填写不同的非空单行文字，"
            "例如“---代码开始---”和“---代码结束---”。\n"
            "序号最小位数填正整数：1显示1、2；2显示01、02。"
            "序号左右文字可以留空，不手工追加动态token。"
        )
    if any(word in subject for word in (
        "收藏内容仅含排版", "内容为空", "名称为空",
        "收藏名称", "收藏已存在", "收藏正文",
    )):
        return (
            "名称填写简短说明，例如“常用Python文件”；"
            "正文先填入实际内容，再保存收藏。\n"
            "名单收藏示例：*.py；排除名单可用|*.log表示停用。"
            "只有空行或空格不能作为排除收藏；同名覆盖前核对原内容。"
        )
    if any(word in subject for word in (
        "排除名单", "CRLF", "名单未保存", "名单需要修正",
        "规则无效", "红色条目", "非法规则",
    )):
        return (
            "每行一条，例如*.log或src\\**\\*.py；"
            "排除与CRLF名单不填写盘符绝对路径。\n"
            "行首加|可停用，例如|*.log。"
            "修正红项后保存；首尾空格会参与匹配，不需要时删除。"
        )
    if any(word in subject for word in (
        "文件夹列表", "文件列表", "来源规则",
        "通配符", "相对规则", "相对路径基准",
    )):
        return (
            "每行一条：文件夹例如E:\\项目，文件例如"
            "E:\\项目\\app.py；多个文件可填E:\\项目\\*.py。\n"
            "相对规则例如src\\*.py，须同时填写绝对基准"
            "E:\\项目。文件列表不能直接填写普通文件夹；"
            "停用一行可在行首加|。"
        )
    if any(word in subject for word in (
        "暂时无法连接", "连接暂不可用", "Excel未就绪",
        "Excel未准备", "Excel原有交互锁", "Interactive",
        "设计状态", "只读", "额外窗口",
    )):
        return (
            "先返回Excel完成或放弃单元格输入，关闭对话框，"
            "停止其他宏、刷新或自动化，再按原入口重新准备。\n"
            "例如：正在编辑单元格时，先在Excel按Enter确认"
            "或Esc放弃；有额外工作簿窗口时先关闭额外窗口。"
            "不修改信任设置，不解除未知任务的锁或工程保护。"
        )
    if any(word in subject for word in (
        "OP 未选中", "当前位置或选中范围没有 OP",
    )):
        return (
            "把光标放在完整修改包的某个---OP到---END_OP之间，"
            "再点击“选中 OP”。\n"
            "例如：先查找id=\"op001\"，再选择该OP；"
            "不要把光标只放在包头、包尾或包外说明中。"
        )
    if any(word in subject for word in (
        "Dry Run", "预演", "修改包解析", "boundary",
        "replace_exact", "replace_between", "ZIPATCH_V3",
        "ZIPATCH_EXCEL_V1", "组件", "PROPERTIES",
    )):
        return (
            "按报告中的OP id定位，使用最新真实源码修正，"
            "不要猜命中次数或改boundary碰运气。\n"
            "例如：count=\"1\"要求OLD恰好命中一次；"
            "组件填写修改前名称，工作表代码填写CodeName。\n"
            "源码文件包使用ZIPATCH_V3；Excel包使用"
            "ZIPATCH_EXCEL_V1及真实WORKBOOK绝对路径。"
            "执行已经尝试过时，先核对实际结果再生成新包。"
        )
    if any(word in subject for word in (
        "拆分", "合并容器", "ZIPATCH_MERGED", "声明式容器",
    )):
        return (
            "使用完整的新合并成果：从第一行ZIPATCH_MERGED:"
            "声明到最后ZIPATCH_MERGED_END:包尾，"
            "不要只粘贴某个代码块或阅读报告。\n"
            "指定文件夹示例：E:\\拆分成果；"
            "原位模式的相对路径须填写绝对基准。"
            "旧格式或截断成果请重新合并，不手工猜标记。"
        )
    if any(word in subject for word in (
        "备份来源", "恢复来源", "recovery.json", "backup.complete",
        "还原前备份", "来源备份未接受",
    )):
        return (
            "文本备份还原请选择同时含recovery.json和"
            "backup.complete的完整任务文件夹，不选择files子文件夹。\n"
            "例如：来源E:\\备份\\任务文件夹，"
            "还原前备份位置E:\\备份。"
            "Excel恢复则选择另一份同扩展名工作簿，并核对目标与来源；"
            "不要选择目标自身。"
        )
    if any(word in subject for word in (
        "路径", "文件夹", "文件名", "打开失败", "导入失败",
        "导入未完成", "浏览未完成", "参数未填写",
    )):
        return (
            "文件路径须包含文件名，例如E:\\项目\\app.py；"
            "文件夹路径例如E:\\项目；输出路径例如E:\\成果\\合并.txt。\n"
            "检查实际存在性、文件／文件夹类型及权限。"
            "修改包PATH例外：填写src/app.py等项目相对路径，"
            "不填写盘符、..或通配符。\n"
            "无法导入时先核对来源编码；不要用重新编码覆盖原文件来试错。"
        )
    if any(word in subject for word in ("复制失败", "进度复制失败")):
        return (
            "关闭可能占用剪贴板的程序后，再点击“复制”。"
            "例如先关闭剪贴板管理器的编辑窗口；"
            "复制失败不需要重新执行业务。"
        )
    return (
        "先按上方具体原因修正对应输入或处理环境，"
        "不要通过删除配置、备份或反复执行原任务来绕过错误。\n"
        "例如：输入错误只修改对应字段；"
        "已经执行过的任务先核对实际结果。"
        "仍无法判断时，提交提示全文和本次输入。"
    )


def guided_error_message(title, message):
    """保留完整原因，只追加一份适用引导。"""
    text = str(message)
    guidance = error_guidance(title, text)
    return (
        text + "\n\n" + GUIDANCE_HEADING + "\n" + guidance
        if guidance else text
    )


def safe_show_info(title, message, parent=None):
    try:
        messagebox.showinfo(title, message, parent=parent)
    except TclError:
        print(f"[INFO] {title}: {message}")


def safe_show_error(title, message, parent=None):
    text = guided_error_message(title, message)
    try:
        messagebox.showerror(title, text, parent=parent)
    except TclError:
        print(f"[ERROR] {title}: {text}", file=sys.stderr)


def safe_ask_yes_no(title, message, parent=None, icon="question"):
    """icon仅控制原生图标，不改变yes/no按钮或返回值。"""
    try:
        return messagebox.askyesno(
            title, message, parent=parent, icon=icon,
        )
    except TclError:
        print(f"[CONFIRM] {title}: {message}")
        return False


def safe_ask_risk_confirm(title, message, parent=None, danger=False):
    """普通确认使用info，高风险确认使用warning；既有政策保持。"""
    return safe_ask_yes_no(
        title, message, parent=parent,
        icon="warning" if danger else "info",
    )