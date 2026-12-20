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

一、合并来源与选择

主页面两份来源列表常驻，三个按钮直接确定本次来源：
• 合并文件夹：使用文件夹列表选择多个文件夹，分别应用同一排除名单。
• 合并文件：使用文件列表，不使用文件夹来源的两份排除名单。
• 组合合并：先处理文件夹列表，再补充文件列表。
文件夹顺序来自规则顺序，单条命中按完整路径排序；
每个源文件夹内部沿用原文件排序，重复实际正文只输出一次。
两份列表的相对规则共用明确的相对路径基准；
基准不自动加入合并，绝对规则不需要填写基准。
不使用程序当前目录代替缺失基准。
行高亮、悬浮摘要与底部统计只说明最近检查，不授予执行资格。

文件列表明确包含优先于文件夹来源的排除规则；被排除文件夹内的文件也能明确补入。
同一名义路径保留首次位置；同一实际普通文件只取得一次正文，
不同已保留名义路径各有正式记录，并保留全部实际使用的入口依赖。
首次记录保存真实正文，其他记录只保存节号、路径和ZIPATCH_CONTENT_REF:编号，
不生成空正文或代码开始／结束行。拆分从本层容器取得引用正文，
按各自主路径和目标政策写入，不重建硬链接。
实际别名要求不同换行成果或结构叶子同时具有后代时拒绝。
文件夹遍历跳过输出文件；文件列表明确选中输出文件或其实际对象则拒绝。

主页面每次重新准备本次使用的列表，不把后台检查颜色当作执行资格。
扫描和合并先完整预扫描可用来源的目录元信息，包括各层链接目标；
普通文件正文不在预扫描期间读取，排除文件夹仍不进入。
预扫描可能访问根外目录和网络共享；最终取消不能撤销这种元信息访问。
预扫描结束后一次树形选择，父链接取消使其下游路线全部取消；
选中子链接自动选中祖先，重新选中父链接默认选中整个子树。
不同名义路线分别选择；同一实际目录的名称快照只在本次任务内复用。
普通来源静默保留；所选来源直接消费预扫描计划，不重新枚举选择文件。
选择前后复核目录结构、原链接定义版本和对象身份，变化时停止；
不沿变化后的新指向重新授权，不跨任务保存磁盘事实或许可。
后台遇到首个待授权节点仍立即返回，不进入其引用目标。
取消整次任务不读取正文、不发布；全不选允许发布只含忽略说明的空成果。
不再对同一来源增加第二次成果选择或只读确认。

合并最终输出真实文件正文及必要正文引用记录，不单列普通文件夹、链接文件夹或空文件夹。
文件夹只是选择及遍历范围，文件全部链接节点接通后按普通正文输出。
经过链接的文件保留名义主路径；“显示实际路径”默认勾选，
勾选时另附一行“实际路径：”及最终实际位置，不使用JSON或额外字段。
关闭只隐藏成果附加路径，不关闭授权、实际对象定位或安全复核。
拆分只取得主路径和正文，不用来源说明映射目标。
修改包、拆分和备份还原继续使用各自固定工作范围及必要执行确认，
不因扫描、合并的节点模型而改变入口操作和原状态恢复语义。
所有模式共用主页面“附加文本”。

二、正文、遗漏名单与时间

普通正文按严格编码候选解码，输出UTF-8，不保留来源编码或BOM。
带明确BOM的UTF-16按标记严格解码；损坏时不猜其他编码；
UTF-32标记拒绝；无BOM不猜UTF-16。
无标记正文使用UTF-8、GB18030、GBK严格候选，
不使用替代字符或Latin-1兜底。

文件夹来源先按名称排除，排除文件夹不进入，排除文件不读正文。
排除及未授权项不生成正文或占位块；
明确可处理的正文读取／严格解码失败同样不生成块。
成果末尾集中列主动忽略和被动失败名单，附路径、类别及原因。
名单决定止于文件夹时只列该文件夹，不枚举或重复展开后代。
文件列表明确包含仍可补回文件夹来源排除的文件。
其他资源、安全、来源漂移及发布故障仍中断，不伪装遗漏后成功。
完成摘要区分主动忽略、正文失败和时间缺失。

合并不设置或发布占位正文，拆分也不再配置或比较忽略标识。
普通文件块里的全部正文均按真实内容处理，包括空文件和原来的占位文字。
成果尾部遗漏名单仅作说明，不作为拆分重建记录。
旧成果若含占位文字，不再自动跳过；执行拆分前请核对这些文件块。

合并“记录修改时间”默认打开：
只为普通文件记录本机本地时区秒级修改时间，不属于源码。
无法取得时显示“未取得”，日志及摘要明确提示，不伪造时间。
关闭后不查询或生成普通文件时间行；成果生成时间仍保留。
结构块不携带文件正文或普通文件时间。
时间不能证明内容版本唯一或相同。

三、换行与动态容器

合并、拆分各有独立标准化开关，默认关闭。
关闭保留正文CRLF、LF、单独CR、空白和真实尾换行，不校验CRLF名单。
打开只转换换行：命中名单用CRLF，否则LF；
不补末尾换行、不压缩空行、不裁剪空白。
修改包的独立标准化开关默认打开，不控制合并或拆分。

“合并文件夹”相对每个名义源文件夹根匹配，保留名单根限定；
“合并文件”从名义绝对路径尾部匹配，忽略开头根限定。
“组合合并”中，归属源文件夹的文件保留该源根语义，
其他补充文件使用名义绝对路径尾部语义。
拆分“指定文件夹”模式按名义映射位置相对基准匹配；
“原位还原”模式按实际绝对位置尾部匹配。

合并容器第一行ZIPATCH_MERGED声明是本层格式权威，
必须且只能包含token、start_label、end_label、
section_prefix、section_suffix、section_min_digits，不包含版本字段。
开始和结束标记分别填写完整单行字符串，符号和文字均自由设置。
文件节头由序号左侧文字、自动序号、序号右侧文字和token组成。
最小位数1产生1、2、10；最小位数4产生0001、0002、0010；
较大编号自然增长，不截断，实际编号从1连续生成。
开始／结束标记非空且不同；序号左右文字可以留空，
三种结构行不得产生相同完整标记。

两位字母数字标识仍有3844种组合，不附加空格或方括号。
避撞先取开始、结束及序号右侧文字的最长共同后缀；
没有三者共同后缀时，取共同后缀最长的一对，
另一个取末尾最多两个字符；等长时按开始、结束、序号顺序选择。
两两也没有共同后缀时，各取末尾最多两个字符。
这些固定文字与token组合后检查，不因单独token出现在正文而拒绝。
短文字使用实际字符；序号右侧留空会退化为单独token检查。
固定包尾ZIPATCH_MERGED_END:与token的组合也必须避撞。
正文、路径、结构、时间及附加文本都参与组合检查，
正文跨暂存读取块的组合同样检查，不重新获取来源。
全部组合均冲突时停止，请调整标记末尾或缩小范围，
不丢弃正常文件来伪造被动失败。

旧三字段声明、带version字段及其他旧外层格式不再读取；
需要拆分的旧成果应重新合并，不自动转换或回退解析。
设置只控制之后的合并，拆分完全按来源声明的标记和序号格式解析，
不使用当前页面设置，也不接受错误补零或不连续编号。
声明后的本层节头、开始、结束和包尾使用同一标识。
不搜索正文中的声明，不递归拆开嵌套容器。
正文中的旧声明、旧标记、version文字及嵌套材料原样保留，
不因为它们属于旧格式而删除或拒绝外层现行容器。

容器结构使用CRLF；每份正文后额外追加一个独立协议分行符，
原正文尾换行不抵扣；拆分只移除紧邻结束行的一个实际协议分行符。
空文件、末尾空行、无末尾换行分别保留。
声明错误、截断、缺少本层包尾、包尾后非空内容整份拒绝。
只接受新声明式来源，不自动读取旧无声明格式。
动态边界不能恢复外部工具已改写的正文换行。

四、链接与扫描

运行期分别保存各层链接原定义、直接引用和对象身份，供固定路线复核；
最终实际路径不替代这些安全事实。
扫描、合并允许选择前沿各层链接预扫描目录结构，不读取普通文件正文。
最终树形选择决定成果路线；未选分支只在遗漏说明列最外层取消节点。
父链接未选时，其下游不再读取正文或进入成果，但可能已经被预扫描。
所选文件全链成立后，合并读取实际文件正文；扫描始终只查询元信息。

合并文件块主路径保留名义位置。
实际路径说明直接显示为“实际路径：最终实际位置”，不加JSON引号。
这一行位于源码开始行之外，不是第二个主路径；
拆分只取名义主路径和正文，识别说明行后不访问或映射其中的路径。
正文开始后出现的“实际路径：”属于源码原文，不作为容器说明处理。
扫描与合并的“显示实际路径”默认开启；
关闭时成果只展示名义路径，不影响链接节点的授权及安全检查。
授权列表使用名义路径和原定义路径，实际入口相同时不重复列出。
原定义为相对路径时按链接所在位置解释，不作简单字符串替换。

扫描输出授权范围内全部文件及文件夹结构，普通空文件夹同样列出。
勾选“显示文件大小”／“显示修改时间”时，
文件大小及修改时间来自实际普通文件；
经过链接的文件夹显示实际文件夹自身修改时间，
不累计文件夹内容大小，不增加第二次目标元信息确认。
链接节点数按不同实际入口统计，不按后代文件重复计数。
发布前核对固定路线、对象身份和适用元信息，变化则停止。
悬空目标、循环、未知重解析点和输出冲突不因勾选而放行。

修改包复制、移动、删除及备份原状态恢复与上述来源访问不同：
指定入口操作仍保存或操作链接入口，不展开、修改或删除引用目标；
恢复仍按保存原定义处理，不把最终实际路径冒充原定义。

五、拆分位置、选择与执行

唯一输入是“待拆分内容”文本框快照；导入只是把正文放入该文本框。
按既有配置完成点保存，不是每敲一字写盘。
导入源文件后来变化、移动或删除，不改变已收到的快照。
来源只解析、转换和编码一次，执行消费固定成果。

“指定文件夹”模式：
完整盘符路径映射到目标文件夹下的大写盘符字母文件夹，并保留后续层级。
例如 E:\项目\a.py 映射到目标文件夹\E\项目\a.py。
相对路径直接拼接目标文件夹，不写回原绝对来源。
“原位还原”模式：绝对路径直接定位；相对路径需要明确的绝对基准路径。
路径穿越、映射后重复、叶子后代、实际范围冲突拒绝；
网络共享和设备表达不支持。

普通文件覆盖／跳过政策保持；不自动改名，不删除文件夹覆盖成正文。
文件夹记录只要求文件夹存在，不清空未列出的成员。
代码拆分不创建、删除或改指向链接，只创建普通文件和文件夹。
目标根、各级文件夹或末端文件已有链接时，先展示原定义和实际位置，
由用户筛选授权后沿既有路线工作，链接保持不变。
文件夹软链接和文件夹联接（Junction）来源结构只作为名义文件夹要求；
缺失时创建普通文件夹，不按来源定义创建链接。
文件链接结构只有原定义而没有正文时，明确报告并跳过：
不读取其保存定义指向的对象，不编造空文件，不把定义JSON当正文。
悬空文件链接没有既有实际正文对象时拒绝，不猜测创建目标。
所选子项可以按固定计划创建必要普通父文件夹，
不因未选父文件夹记录而取得清空父文件夹权限。
目标现场文件硬链接同样列入授权，不为来源定义请求链接创建许可。
范围内共享正文的相关记录共同选择，不能通过另一名称继续修改被拒绝的正文。
未选记录不获取旧正文、不保护、不执行；范围外关联名称不扫描。
经链接正文访问先展示实际位置并授权，访问依赖不变成保护对象。
完整准备及执行确认之前不创建工作文件夹。
取消、执行尝试或失败后旧任务失效。

六、修改包预演与整包执行授权

启动修改包预演允许取得本包必要目录元信息及正文，包括链接实际位置。
先检查全部参数、入口类型及名义路径冲突，再完成必要范围和正文预演。
文件只检查其访问路线及自身；完整目录操作扫描其普通子树。
目录软链接或Junction作为指定入口时仍是叶子，不展开其引用目标。
预演固定全部成果、来源、对象身份、链接定义和硬链接数量；
执行不重新选择范围，不重新定位OLD或组合正文。

“仅预演”不出现链接执行授权窗口，不创建正式备份或修改工作目标。
预演失败整包停止；通过后可查看报告。
“预演并执行”先展示方案并确认，涉及链接时再一次集中授权整包。
链接窗口只展示四类链接对象及访问层级，不提供逐项勾选。
拒绝、关闭或Esc阻断整包，不裁剪OP，不执行通过子集。
if_exists固定跳过继续保持，不与授权拒绝混同。
确认后复核固定现场，身份、定义、数量或内容变化则停止。
执行前最多一次方案确认和一次必要链接授权，不再分阶段重复授权。

七、强制保护、材料与失败处理

修改包、拆分、主动备份还原均强制保护，不提供关闭开关。
全部必要原状态、严格version 4清单和backup.complete成功后，
才开始首个工作改变；原先不存在只记录不存在，不造空材料。
无实际工作不创建空保护任务。
备份失败清理本次唯一任务目录，失败则提示残余并交人工处理；
不删除其他任务或原有父目录，不继续工作。

实际工作对象由共同保护投影拥有；纯访问依赖不成为恢复对象。
链接保存为独立普通定义材料，混合树内同样如此；
材料中不创建活动源链接，不读取引用目标正文。
材料、完整定义、摘要、清单编号及位置严格对应。
拒绝缺失、损坏、额外文件或空目录、活动链接、共享材料、
重复或未知字段及范围矛盾，不猜测旧备份完整性。

材料位于备份任务的 files 文件夹，保留原名及相对层级。
单卷有适用基准时，基准与全部对象父目录取共同位置；
无适用基准或跨卷时按卷分组，避免重名。
布局在任务准备时固定；不改变清单绝对恢复位置。
文件可人工取用，正式恢复仍要求完整清单和严格材料核验。

普通单名称正文完整暂存后发布；
现存硬链接正文写回原对象，保留关联关系，不扫描其他名称。
入口复制覆盖只替换指定名称，不写入旧硬链接共享正文。
原生名称操作失败不切换复制删除。
新名称独立重建不等于恢复原硬链接拓扑。

修改包工作失败按原固定范围和真实步骤尝试自动回滚。
主动恢复工作失败按还原前保护及实际步骤尝试回滚。
自动回滚不二次备份、不自动重试或续执行；
无法可靠对应现场或备份变化时停止并保留备份。
原材料同名同字节但换成新对象，也不重新取得回滚来源资格。
清单事实发布失败使用本任务已确认文档及固定原材料，
不重读失败清单，不使用未发布候选或旧格式。
拆分失败沿用停止政策，不自动回滚，保留前序成果和备份。
工作已完成后的辅助日志故障不冒充工作未执行，不启动工作回滚。
拆分有实际工作及跳过项时，工作后在本次备份任务内发布跳过日志；
取消或无工作不单为日志创建任务。

八、独立“备份还原”页面

修改包页只执行修改包，拆分页只拆分容器；
主动恢复只在第五页“备份还原”进行。
“备份来源文件夹”填写含 recovery.json 与 backup.complete 的
完整备份任务文件夹绝对路径，不是 files 材料文件夹。
“还原前备份位置”也必须是明确绝对路径；这里不是还原目标。
接受新的有效来源后，还原前备份位置跟随来源上一级；
手动修改后保持，再次改变有效来源重新跟随。
不要求用户填写保护项目根；材料布局基准内部提供，
不以备份保存位置解释或改变清单还原目标。

主动还原先预扫描清单目标的必要元信息，不读取旧目标正文；
授权窗口展示当前四类链接对象及保存状态中的待恢复定义。
一个完整文件夹树仍是一个恢复对象，内部风险成员没有独立执行资格。
取消任一内部风险成员取消整个恢复对象，不执行树内子集。
本次范围内会被共享正文写回影响的相关工作共同选择。
未选对象不获取当前正文、不保护、不执行；取消不能撤销元信息预扫描。
原清单和引用材料仍整体严格检查，选择不绕过损坏来源。
还原按内容、存在性和结构比较，仅时间不同不触发还原。
父链经过文件夹链接时，首次旧正文获取或文件夹枚举前授权实际范围；
随后完整预演及所选执行确认，执行及回滚复核原访问依赖。
改指向则停止，不访问新指向，不扩大恢复范围。

本页的备份原状态恢复与代码拆分不同：
为准确恢复先前删除或改变的入口，备份恢复及自动回滚仍可按固定依据
移除或重建链接；只用保存原定义，不把定义JSON写成普通正文。
代码拆分不创建或消灭链接的政策不改变备份恢复及明确入口操作。
还原文件夹树可以移除其固定范围内的额外内容，应核对完整预演。
全部所选对象最终核验后才报所选完成；
部分恢复不宣称整份备份全部恢复。
仅完整恢复成功且未勾选保留来源时才清空来源字段；
部分恢复、取消或失败保留来源，不删除备份。
自动打开仅针对本次实际产生的还原前保护任务，不猜历史目录。
来源备份和还原前保护备份在恢复失败时均保留。

所有新边界检查都是固定事实比较，不是文件锁。
不承诺完整元数据、原硬链接拓扑、全部竞态、
整批原子事务或断电自动恢复。
新系统只读取严格version 4，不兼容转换旧恢复格式，也不删除旧材料。
恢复清单版本与Zipatch V3修改包版本不是同一个概念。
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
