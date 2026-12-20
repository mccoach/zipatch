# -*- coding: utf-8 -*-

"""两个正式文本写入业务共用的换行设置。"""

import tkinter as tk

from core.constants import THEME
from ui.window_manager import center_window
from ui.dialogs import TextDraftSession, create_managed_text_box, show_rule_help
from ui.rule_list_editor import (
    RULE_DISABLED_BACKGROUND, RULE_WARNING_BACKGROUND, RuleListEditor,
)
from ui.theme import styled_button, styled_frame
from ui.window_manager import register_popup, take_modal_control


NEWLINE_HELP = r"""CRLF 文件名单填写规则

一、作用
LF和CRLF都是换行形式；初始名单为*.bat、*.CMD，匹配不区分大小写。
开启对应业务的“标准化换行”后：命中任一启用规则使用CRLF，否则LF。
空名单或全部停用时使用LF；只转换换行，不补末尾换行、不裁剪空白或压缩空行。
关闭时保留最终正文原换行，不使用或校验本名单，但不表示保留原编码或BOM。

修改包默认开启；合并、拆分各自默认关闭，开关互不控制。
合并只转换源码正文，容器结构仍使用CRLF。
本设置不影响备份还原、路径扫描、文件复制或移动，只作用于之后准备的新任务。

二、填写
• 每行一条完整名称、通配符或相对路径，不用逗号或分号分隔。
• 输入、粘贴、回填实时删除全部半角双引号；保存忽略空行，保留重复和顺序。
• 不自动删除规则首尾空格，纯半角空格规则无效；零命中不是错误。
• 名称内部空格、逗号、分号和方括号按字面处理。
• 不展开环境变量或 ~，不支持行尾注释、正则、花括号和取反。
• 合法启用规则保存时统一反斜杠、移除末尾斜杠。
• 禁止盘符、UNC、独立 .／..、内部连续分隔符及控制字符；
  名称不能以句点结尾，中间路径段不能以空格结尾。
• 禁止Windows设备名及带扩展名形式，例如CON、NUL、CON .txt；
  CON*等通配模式可以使用。

三、匹配位置
不加开头斜杠可从任意层级开始；一个开头 \ 或 / 表示根限定：
• 修改包：本次项目根文件夹。
• 合并文件夹：每个名义源文件夹。
• 组合合并：归属源文件夹的文件使用该根，其他补充按名义绝对路径尾部匹配。
• 合并文件：按名义绝对路径尾部匹配，忽略开头根限定。
• 拆分指定文件夹：名义映射位置相对目标文件夹，保留根限定。
• 拆分原位还原：按实际绝对目标路径尾部匹配，忽略开头根限定。

例如scripts\*.cmd要求普通路径段连续；
在根限定有效的模式中，\*.cmd只匹配根层文件。
合并文件中，\scripts\*.cmd与scripts\*.cmd均可匹配
E:\scripts\a.cmd及E:\Project\scripts\a.cmd。
跨层级请使用scripts\**\*.cmd；基准差异不改变来源列表或排除规则。

四、通配符、无扩展名与停用
* 匹配当前路径段零个或多个字符，? 匹配一个字符，不跨层级。
** 必须独占路径段，支持零层或多层；
tools\**\*.bat匹配tools及其后代中的BAT文件。
a**b、**.bat、***无效；[ab].cmd只匹配字面文件名。

文件规则行首 : 表示无扩展名且满足后续模式：
: 匹配全部无扩展名文件；:README*匹配无扩展名README前缀；
:.git*可匹配.gitignore，不匹配.git.txt；
:\README在根限定有效时只匹配根层README。
只有单独 : 可省略模式；:\、:/、::及正文冒号无效。

行首 | 停用，单独 | 有效；有前导空格的“ |...”不是停用。
停用正文除删除双引号外保持原样，不校验。
Ctrl+反引号逐行切换一个 |，无选区处理光标行；
选区结束在下一行行首时排除该行，屏幕折行不算新行。
空行变为 |，||abc变为|abc；可一次撤销，不自动保存。

五、诊断、保存与收藏
红：无效，须修正、删除或停用后保存。
黄：有效但首尾半角空格参与匹配，需要当次确认。
灰：停用；普通名称内部空格不一律标黄。

编辑、查找替换、撤销重做、清空及失焦只改变草稿。
应用／保存均整理并校验；整理不代表保存成功。
应用成功后留在窗口，保存成功后关闭，失败保留草稿。
取消只放弃尚未应用的内容；标题关闭和Esc对未保存变化询问保存。

收藏保存校验收藏正文，不提交未保存的业务名单；
支持新增、覆盖、改名、删除及原文回填。
收藏改名校验原收藏，不回填当前草稿；回填只实时删除双引号。
空名单可保存，空正文不能新增收藏。
自动换行只影响文本框显示；已固定的预演不随设置变化。
"""


def show_newline_help(parent):
    return show_rule_help(
        parent, "换行设置 - 填写规则", NEWLINE_HELP,
        width=860, height=720,
    )


class NewlineDraftSession(TextDraftSession):
    def __init__(self, dialog, commits, widget, status):
        super().__init__(
            dialog, commits, commits.manager.config_data["settings"],
            {"crlf_file_list": widget},
        )
        self.status = status
        self.list_editor = RuleListEditor(
            dialog, commits, self.widgets,
            (("crlf_file_list", "CRLF 文件名单", "file"),), status,
            commits.manager.config_data["settings"],
        )

    def values(self):
        return self.list_editor.values()

    def has_changes(self, values):
        return self.list_editor.has_changes()

    def accept(self, values):
        results = self.list_editor.prepare(values)
        if not self.list_editor.confirm(results):
            return False
        completed = super().accept({
            field: result.normalized_text for field, result in results.items()
        })
        if completed:
            self.list_editor.accepted(results)
        self.status.set("已保存" if completed else "保存失败，内容仍在当前窗口")
        return completed


def edit_newline_settings(parent, commits):
    dialog = tk.Toplevel(parent)
    dialog.title("换行设置")
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    take_modal_control(dialog)
    center_window(dialog, 900, 700)
    header = styled_frame(dialog)
    header.pack(fill="x", padx=16, pady=(12, 4))
    tk.Label(
        header,
        text="LF、CRLF 都表示换行。初始名单为 *.bat 和 *.CMD。\n"
             "修改包标准化默认打开；打开时命中使用 CRLF，未命中使用 LF。\n"
             "修改包关闭标准化时保留原换行，不使用或校验本名单。\n"
             "合并与拆分各有独立开关，默认关闭；开启时才使用本名单。\n"
             "文件夹来源相对于名义源文件夹匹配；文件列表来源从名义绝对路径尾部匹配。\n"
             "备份还原、路径全景扫描及复制移动不受影响。\n"
             "快捷键：Ctrl+F 查找，Ctrl+H 替换，Ctrl+Z 撤销，Ctrl+Y 重做，Ctrl+` 逐行停用／启用。",
        bg=THEME["bg"], fg=THEME["fg_label"], font=THEME["font_main"],
        anchor="w", justify="left", wraplength=740,
    ).pack(side="left", fill="x", expand=True)
    styled_button(
        header, "填写规则", lambda: show_newline_help(dialog), width=10,
    ).pack(side="right")
    legend = styled_frame(dialog)
    legend.pack(fill="x", padx=16, pady=4)
    for color, description in (
        (THEME["danger_bg"], "红：无效，阻止保存"),
        (RULE_WARNING_BACKGROUND, "黄：有效，有空格风险"),
        (RULE_DISABLED_BACKGROUND, "灰：停用，不参与 CRLF 选择"),
    ):
        tk.Label(legend, text="  ", bg=color, relief="solid", bd=1).pack(
            side="left", padx=(0, 5),
        )
        tk.Label(
            legend, text=description, bg=THEME["bg"], fg=THEME["fg_label"],
            font=THEME["font_main"],
        ).pack(side="left", padx=(0, 16))
    body = styled_frame(dialog)
    body.pack(fill="both", expand=True, padx=16)
    widget = create_managed_text_box(
        body, "CRLF 文件名单",
        commits.manager.config_data["settings"]["crlf_file_list"],
        height=20, mono=True, commits=commits,
        favorite_key="crlf_file_list", wrap_config_key="settings.crlf_file_list",
    )
    status = tk.StringVar(master=dialog)
    session = NewlineDraftSession(dialog, commits, widget, status)
    row = styled_frame(dialog)
    row.pack(fill="x", padx=16, pady=12)
    tk.Label(
        row, textvariable=status, bg=THEME["bg"], fg=THEME["fg_dim"],
        font=THEME["font_main"], anchor="w",
    ).pack(side="left", fill="x", expand=True)
    styled_button(row, "取消", session.cancel, width=10).pack(
        side="right", padx=(8, 0),
    )
    styled_button(row, "保存", session.save_and_close, width=10, accent=True).pack(
        side="right", padx=(8, 0),
    )
    styled_button(row, "应用", session.apply, width=10).pack(side="right")
    register_popup(dialog, session.close, prepare_close=session.prepare_close)
    parent.wait_window(dialog)
    return session.saved and not getattr(parent._root(), "_zipatch_closed", False)