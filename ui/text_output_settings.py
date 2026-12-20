# -*- coding: utf-8 -*-

"""合并首尾标签设置及共用正文帮助；拆分边界只从来源声明读取。"""

import tkinter as tk

from core.constants import THEME
from ui.message_dialogs import safe_show_error
from core.merged_format import OutputSettingsError, validate_output_settings
from ui.window_manager import center_window
from ui.dialogs import TextDraftSession, create_managed_text_box
from ui.theme import styled_button, styled_frame, styled_text_with_scrollbars
from ui.window_manager import register_popup, take_modal_control


OUTPUT_HELP = r"""合并、拆分与备份还原规则

一、合并来源
“合并文件夹”使用左侧列表及排除名单；“合并文件”使用右侧列表，不使用排除名单；
“组合合并”先处理文件夹来源，再补充明确文件，后者可补回排除项。
列表语法及检查颜色见主页面“填写规则”；相对规则需要明确基准，基准不自动加入来源。
规则行顺序、单条命中路径排序及各源文件夹内部排序保持；
同名义文件只保留首次位置，明确补回项按其首次源根归属排列。

正式任务允许预先沿链接扫描全部必要目录元信息，包括根外目录及网络共享，
但不读取普通正文，排除文件夹不进入。之后一次树形选择：
取消父节点取消下游，启用子节点接通祖先，重新启用父节点启用子树。
不同名义路线独立选择；同实际目录名称快照只在本任务内共享。
普通来源自动保留；取消不能撤销已发生的元信息访问。
选择前后原身份、定义或目录结构变化则停止，不接受新范围或新指向。
后台检查仍停在首个待授权链接，不把检查颜色或历史许可作为执行资格。
全不选链接可生成只含遗漏说明的成果；取消整次任务不发布。

合并只输出文件正文及正文引用，不单列文件夹、链接文件夹或空文件夹。
不同保留名义路径均有记录；同对象正文只获取、保存一次，
其他记录使用ZIPATCH_CONTENT_REF:及本层此前真实正文的节号，
不生成空代码块、重复时间或来源说明，不允许引用链、结构记录或跨层引用。
拆分直接取得完整正文，不读取被引用项的磁盘路径，不重建硬链接。
同对象别名要求不同换行成果，或文件／链接叶子同时具有后代时拒绝。
文件夹遍历跳过输出；文件列表明确选中输出文件或同对象时拒绝。

“显示实际路径”默认开启，仅为经链接文件增加“实际路径：最终位置”说明；
关闭不改变授权、定位及复核。拆分只用名义主路径，说明行不参与目标映射。
正文内同名文字仍是源码，不访问说明所指位置。
各模式共用“附加文本”。

二、正文、遗漏与时间
来源严格解码后输出UTF-8，不保留原编码或BOM：
UTF-16仅凭明确BOM识别，损坏不改猜其他编码；UTF-32标记拒绝。
无标记依次使用UTF-8、GB18030、GBK，不用替代字符或Latin-1兜底。

排除、未授权及明确可处理的正文读取／解码失败不生成正文或占位块。
成果尾部列主动忽略、被动失败及原因；止于文件夹时不展开后代。
通过其他明确来源成功补入的内容仍保留。
资源、安全、来源漂移或发布故障继续中断，不伪装为普通遗漏。
完成摘要区分主动忽略、正文失败及时间缺失；尾部名单不作为拆分输入。

全部普通正文按真实内容处理，包括空文件及旧占位文字；
拆分不再按忽略标识自动跳过，拆旧成果前须核对其正文。
“记录修改时间”默认开启：普通文件使用本机本地时区秒级时间，
失败显示“未取得”并报告；关闭不额外查询或生成该时间行。
成果生成时间仍保留。时间不属于源码，也不能证明内容版本唯一。

三、换行与容器标记
合并、拆分标准化默认关闭：保留正文CRLF、LF、单独CR、空白及真实尾换行，
不使用或校验CRLF名单。开启只转换换行，命中使用CRLF，否则LF。
修改包独立默认开启。具体名单语法和各模式基准见“换行设置”的填写规则。

容器第一行ZIPATCH_MERGED声明是本层格式权威，必须且只能包含：
token、start_label、end_label、section_prefix、section_suffix、section_min_digits。
不带version，不读取旧三字段或其他旧外层格式；旧成果需重新合并。
开始／结束标记为不同非空单行字符串，序号左右文字可空；
三种结构行不能形成相同完整标记。
节头为左侧文字＋从1连续增长的编号＋右侧文字＋token。
最小位数1显示1、2、10；位数4显示0001、0002、0010，较大编号不截断。
设置只控制后续合并，拆分使用来源声明，不使用当前页面标记。

token为两位字母数字，共3844种，不附空格或方括号。
避撞先取开始、结束、序号右侧的最长共同后缀；
没有三者共同后缀时取共同后缀最长的一对，另一项取末尾最多两字符；
等长按开始、结束、序号顺序。两两无共同后缀则各取末尾最多两字符。
固定后缀与token的组合参与检查，单独token出现不构成冲突；
序号右侧为空时退化为单独token检查。
固定包尾ZIPATCH_MERGED_END:与token的组合也检查。
正文、路径、结构、时间、引用及附加文本均参与，跨暂存块组合不遗漏；
全部组合冲突时停止，调整标记末尾或缩小范围，不丢文件伪造成功。

结构使用CRLF，每份正文后额外增加一个协议分行符，不抵扣源码尾换行；
拆分只去掉紧邻结束行的一个实际协议分行符，保留空文件、尾空行及无尾换行区别。
声明错误、截断、编号不连续／补零错误、缺包尾或包尾后非空内容整份拒绝。
正文不递归解析；嵌套容器、旧声明、旧标记及version文字原样保留。
动态标记不能恢复外部工具已经改写的正文换行。

四、扫描及链接
扫描始终不读取普通文件正文，输出所选文件及文件夹结构，包括普通空文件夹。
文件大小和时间来自实际文件；经链接的文件夹日期来自实际文件夹自身，
不累计目录大小，不增加第二次元信息确认。
名义路径与可选实际路径分别展示；链接按不同实际入口统计，不按后代数重复计数。
硬链接没有独立指向定义；软链接、目录软链接及Junction保留各层原定义、
直接引用和身份，最终位置不能代替这些安全事实。
发布前复核固定路线和适用元信息；悬空、循环、未知重解析点和输出冲突仍拒绝。

修改包指定入口操作及备份恢复不同于来源跟随：
复制、移动、删除目录链接时按叶子处理，不展开引用目标；
保存／恢复使用实际原定义，不把最终目标位置冒充定义。
不扫描范围外硬链接名称或反向引用。

五、代码拆分
唯一来源是输入框快照，导入只是填入正文；后续源文件移动或变化不影响该快照。
正文只解析、转换和编码一次；按编辑完成点保存，不逐字写配置。

指定文件夹：盘符绝对路径映射为目标下的大写盘符文件夹及后续层级，
例如E:\项目\a.py → 目标\E\项目\a.py；相对路径直接拼接目标。
原位还原：绝对路径原位定位，相对路径需明确绝对基准。
拒绝穿越、映射重复、叶子后代及实际范围冲突，不支持UNC或设备表达。

普通文件按覆盖／跳过政策处理，不自动改名，不删文件夹覆盖成正文。
文件夹记录只要求存在，不清空额外成员。
只创建普通文件和文件夹，不创建、删除或改指向链接：
目标根、父链及末端已有链接先展示、授权，再沿固定路线工作。
来源目录软链接／Junction记录仅作名义文件夹要求，缺失时建普通文件夹。
仅有文件链接定义而无正文的记录明确跳过，不补读引用目标、不写定义JSON或空文件。
悬空文件链接不取得创建其引用目标的资格。
未选父目录记录不阻止所选子项按计划创建必要普通父目录，也不授权清空父目录。

目标硬链接及范围内共享正文工作共同选择，不能借另一名称修改被拒绝正文。
未选项不获取旧正文、不保护、不执行；纯访问依赖不是恢复对象。
准备及确认前不创建工作目录；取消、执行尝试或失败后原任务失效。
拆分失败停止，不自动回滚或重试，保留前序成果及备份。
有实际工作及跳过项时，完成后在本次备份内发布跳过日志；
取消或无工作不单独为日志创建任务。

六、修改包确认
预演允许取得本包必要元信息和正文，包括链接实际位置；
先检查参数、入口类型及名义冲突，再准备固定范围和成果。
完整目录操作检查普通子树，目录链接叶子不展开；执行不重新定位OLD或组合正文。
仅预演不弹链接执行授权，不备份、不改工作目标。
任一预演失败整包拒绝，不能执行通过子集。
执行先确认方案，涉及链接时再一次整包授权，不逐项裁剪；
拒绝、关闭或Esc停止整包，if_exists固定跳过仍保持。
最多一次方案确认和一次必要链接授权；通过后仍复核原身份、定义、数量及内容。

七、共同备份与失败事实
修改包、拆分、主动备份还原均强制保护：
全部必要原状态、严格version 4清单及backup.complete成功后才开始工作。
原不存在只记不存在，不造空材料；无实际工作不建空任务。
备份失败仅清理本次自有任务目录，失败报告残余并交人工处理；
不删其他任务或原有父目录，不继续工作。

材料在任务的files内，保留原名和相对层级；布局准备时固定，不改变绝对恢复位置。
单卷有适用基准时取基准与全部对象父目录的共同位置，否则按卷分组。
链接保存为普通定义材料，混合树同样处理，不创建活动源链接或读引用目标。
拒绝缺失、损坏、额外文件／空目录、活动链接、共享材料、字段及范围矛盾。
可人工取材料，但正式恢复必须核对完整依据。
只读version 4，不转换旧恢复格式，也不删除旧材料；它与修改包V3不是同一版本概念。

普通正文完整暂存后发布；现存硬链接写回原对象，关联名称共享改变。
入口复制覆盖只替换指定名称，不写旧共享正文。
原生名称失败不切换复制删除；独立重建不表示恢复原硬链接拓扑。
正文、确认、名称替换、应急、工作完成和辅助输出分别判断；
失败或没有替换不证明目标未变。

修改包工作失败按原范围及真实步骤尝试自动回滚；
主动恢复失败按还原前保护尝试回滚；均不二次备份、不重试或续执行。
现场无法可靠对应或原材料变化时停止，保留备份。
同名同字节的新材料对象也不能代替原来源。
清单事实发布失败使用本任务已确认文档及固定材料，不读失败清单或未发布候选。
工作已完成后的辅助日志错误不冒充未执行，不启动工作回滚。

八、独立备份还原页
选择含recovery.json及backup.complete的完整任务目录，不选files。
来源和还原前备份位置须为绝对路径；后者只保存保护材料，不决定恢复目标。
接受新的有效来源时保护位置跟随其上级，手动修改保持至下次来源变化。
不需用户填写保护项目根，内部布局基准不改变清单目标。

先预扫描目标必要元信息，再选择当前链接及待恢复定义；
取消不能撤销元信息访问。完整目录树是一个恢复对象，取消内部风险成员取消整树。
范围内共享正文工作共同选择；未选对象不取旧正文、不保护、不执行。
来源清单和材料仍整体严格检查，选择不能绕过损坏依据。
父链经链接时，首次旧正文或目录获取前取得实际范围授权；
之后完整预演及执行确认，执行／回滚始终复核原访问依赖，不跟随新指向。

按内容、存在性和结构比较，仅时间不同不触发恢复。
为恢复原状态可移除、重建固定入口及链接，只用保存原定义，不读链接目标；
目录树恢复可移除固定范围内额外内容，须核对完整预演。
现存硬链接写回保留关系；前序共享写回已满足的后续项可跳过，
新文件或树重建不恢复原硬链接拓扑。
全部所选目标最终检查后才报完成，部分恢复不冒称整份完成。
仅整份成功且未勾保留来源时清空来源字段；其他情况保留路径，始终不删备份。
自动打开只针对本次实际保护任务；失败时来源及还原前备份保留。

所有现场检查都不是文件锁，不保证全部竞态、完整元数据、
原硬链接拓扑、整批原子事务或断电自动恢复。
"""


class OutputFormatDraftSession(TextDraftSession):
    """全部标记和序号格式同次接受，失败保留当前窗口草稿。"""

    def __init__(
        self, dialog, commits, config, widgets, page,
        digits_variable, sequence_variables,
    ):
        super().__init__(dialog, commits, config, widgets)
        self.page = page
        self.digits_variable = digits_variable
        self.sequence_variables = sequence_variables
        self.baseline = self.values()

    def values(self):
        values = {
            field: self.commits.read_text(widget, preserve_trailing_newlines=True)
            for field, widget in self.widgets.items()
        }
        values.update(
            (field, variable.get())
            for field, variable in self.sequence_variables.items()
        )
        raw = self.digits_variable.get().strip()
        if not raw or any(character not in "0123456789" for character in raw):
            raise OutputSettingsError("序号最小位数请填写大于等于1的整数")
        try:
            digits = int(raw)
        except ValueError as error:
            raise OutputSettingsError("序号最小位数无法转换为有效整数") from error
        if digits < 1:
            raise OutputSettingsError("序号最小位数必须大于等于1")
        values["section_min_digits"] = digits
        return values

    def accept(self, values):
        try:
            validate_output_settings(self.page, {**self.config, **values})
        except OutputSettingsError as error:
            safe_show_error("容器标记未保存", str(error), self.dialog)
            return False
        return super().accept(values)

    def _save(self, *, close_after):
        try:
            return super()._save(close_after=close_after)
        except OutputSettingsError as error:
            safe_show_error("容器标记未保存", str(error), self.dialog)
            return False

    def prepare_close(self):
        try:
            return super().prepare_close()
        except OutputSettingsError as error:
            safe_show_error(
                "容器标记尚未接受",
                str(error) + "\n请修正后保存，或点击取消放弃当前草稿。",
                self.dialog,
            )
            return False


def edit_output_format_settings(parent, commits, config, page):
    """序号作为完整一行呈现；全部设置仍由同一草稿会话接受。"""
    if page != "merge":
        raise ValueError("容器标记设置只适用于合并页面")
    if config is not commits.manager.config_data[page]:
        raise ValueError("容器标记设置必须编辑合并页面的正式配置")

    dialog = tk.Toplevel(parent)
    dialog.title("文本代码合并 - 容器标记")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    take_modal_control(dialog)
    center_window(dialog, 1000, 520)
    dialog.minsize(900, 460)

    # 底部先分配，保证窗口缩小时保存和取消入口仍完整可见。
    actions = styled_frame(dialog)
    actions.pack(side="bottom", fill="x", padx=16, pady=12)
    body = styled_frame(dialog)
    body.pack(fill="both", expand=True, padx=16, pady=(12, 0))

    tk.Label(
        body,
        text="文件序号是一个完整标记：左侧文字＋自动编号＋右侧文字。"
             "开始和结束标记分别填写完整单行文字。\n"
             "动态token由程序自动追加；下面的预览不包含token。"
             "所有输入仅修改草稿，点击应用或保存后才生效。",
        bg=THEME["bg"], fg=THEME["fg_label"],
        font=THEME["font_main"], anchor="w", justify="left",
        wraplength=950,
    ).pack(fill="x", pady=(0, 12))

    sequence = tk.LabelFrame(
        body, text=" 文件序号标记（整体设置） ",
        bg=THEME["bg"], fg=THEME["fg_label"],
        font=THEME["font_title"], padx=10, pady=8,
    )
    sequence.pack(fill="x", pady=(0, 12))
    sequence.grid_columnconfigure(0, weight=1)
    sequence.grid_columnconfigure(2, weight=1)

    for column, label in enumerate((
        "序号左侧文字", "数字最小位数", "序号右侧文字",
    )):
        tk.Label(
            sequence, text=label,
            bg=THEME["bg"], fg=THEME["fg_label"],
            font=THEME["font_main"], anchor="w",
        ).grid(
            row=0, column=column, sticky="w",
            padx=(0, 10) if column < 2 else 0, pady=(0, 4),
        )

    sequence_variables = {
        field: tk.StringVar(master=dialog, value=config[field])
        for field in ("section_prefix", "section_suffix")
    }
    digits_variable = tk.StringVar(
        master=dialog, value=str(config["section_min_digits"]),
    )
    for column, variable in (
        (0, sequence_variables["section_prefix"]),
        (1, digits_variable),
        (2, sequence_variables["section_suffix"]),
    ):
        tk.Entry(
            sequence, textvariable=variable,
            width=8 if column == 1 else 1,
            justify=("right", "center", "left")[column],
            bg=THEME["bg_input"], fg=THEME["fg"],
            insertbackground=THEME["fg"],
            font=THEME["font_main"], relief="solid", bd=1,
        ).grid(
            row=1, column=column,
            sticky="ew" if column != 1 else "w",
            padx=(0, 10) if column < 2 else 0,
            ipady=3,
        )

    preview = tk.StringVar(master=dialog)
    tk.Label(
        sequence, textvariable=preview,
        bg=THEME["bg"], fg=THEME["accent"],
        font=THEME["font_main"], anchor="w", justify="left",
        wraplength=910,
    ).grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 4))
    tk.Label(
        sequence,
        text="例如位数1：1、2、10；位数4：0001、0002、0010。"
             "实际编号从1连续增长，超出最小位数时不截断。左右文字可以留空。",
        bg=THEME["bg"], fg=THEME["fg_dim"],
        font=THEME["font_main"], anchor="w", justify="left",
        wraplength=910,
    ).grid(row=3, column=0, columnspan=3, sticky="ew")

    def refresh_sequence_preview(*arguments):
        raw = digits_variable.get().strip()
        if not raw or any(character not in "0123456789" for character in raw):
            preview.set("预览：请在中间填写大于等于1的数字位数。")
            return
        try:
            digits = int(raw)
        except ValueError:
            preview.set("预览：数字位数无法转换，请检查输入。")
            return
        if digits < 1:
            preview.set("预览：数字最小位数必须大于等于1。")
            return
        if digits > 32:
            # 只限制预览展开，不改变正式格式允许的位数或保存资格。
            preview.set(
                f"预览：编号按至少{digits}位补零；"
                "位数较大，不在窗口展开完整示例。"
            )
            return
        from core.merged_format import file_section_label

        prefix = sequence_variables["section_prefix"].get()
        suffix = sequence_variables["section_suffix"].get()
        labels = tuple(
            file_section_label(number, prefix, suffix, digits)
            for number in (1, 2, 10)
        )
        preview.set(
            "预览：第1项「" + labels[0]
            + "」    第2项「" + labels[1]
            + "」    第10项「" + labels[2] + "」"
        )

    traces = tuple(
        (variable, variable.trace_add("write", refresh_sequence_preview))
        for variable in (
            sequence_variables["section_prefix"],
            digits_variable,
            sequence_variables["section_suffix"],
        )
    )
    refresh_sequence_preview()

    def release_preview_traces(event):
        if event.widget is dialog:
            for variable, identifier in traces:
                variable.trace_remove("write", identifier)

    dialog.bind("<Destroy>", release_preview_traces, add="+")

    widgets = {}
    for field, label in (
        ("code_header_line", "开始标记（完整单行字符串）"),
        ("code_footer_line", "结束标记（完整单行字符串）"),
    ):
        area = styled_frame(body)
        area.pack(fill="x", pady=(0, 6))
        widget = create_managed_text_box(
            area, label, config[field], height=1, commits=commits,
            favorite_key=f"{page}_{field}",
            enable_favorites=True, enable_clear=True,
            enable_wrap_toggle=True, enable_import_text=True,
            preserve_trailing_newlines=True, preserve_import_newlines=True,
            wrap_config_key=f"{page}.{field}",
            file_dialog_key=f"{page}.{field}",
        )
        # 保留原编辑器和全部工具，只压小正文的自然高度；
        # 标记框不再吸收窗口增长空间。
        widget.master.master.pack_configure(fill="x", expand=False)
        widgets[field] = widget

    tk.Label(
        body,
        text="开始和结束标记必须非空、单行且不同。"
             "导入或收藏回填的内容仍按此规则校验。\n"
             "序号右侧留空会降低动态token的避撞能力。"
             "收藏独立管理；自动换行只改变显示，不允许标记包含真实换行。",
        bg=THEME["bg"], fg=THEME["fg_dim"],
        font=THEME["font_main"], anchor="w", justify="left",
        wraplength=950,
    ).pack(fill="x", pady=(4, 0))

    session = OutputFormatDraftSession(
        dialog, commits, config, widgets, page,
        digits_variable, sequence_variables,
    )
    styled_button(actions, "取消", session.cancel, width=10).pack(
        side="right", padx=(8, 0),
    )
    styled_button(
        actions, "保存", session.save_and_close, width=10, accent=True,
    ).pack(side="right", padx=(8, 0))
    styled_button(actions, "应用", session.apply, width=10).pack(side="right")
    register_popup(dialog, session.close, prepare_close=session.prepare_close)
    parent.wait_window(dialog)
    return session.saved and not getattr(parent._root(), "_zipatch_closed", False)


def show_output_help(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("合并与拆分 - 正文规则")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    take_modal_control(dialog)
    center_window(dialog, 900, 740)
    frame, text = styled_text_with_scrollbars(
        dialog, height=30, wrap="word", readonly=True,
    )
    frame.pack(fill="both", expand=True, padx=16, pady=(16, 8))
    text.configure(state="normal")
    text.insert("1.0", OUTPUT_HELP)
    text.configure(state="disabled")
    row = styled_frame(dialog)
    row.pack(fill="x", padx=16, pady=(0, 14))

    def close():
        dialog.destroy()
        return True

    styled_button(row, "关闭", close, width=10).pack(side="right")
    register_popup(dialog, close)
    parent.wait_window(dialog)
