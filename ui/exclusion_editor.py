# -*- coding: utf-8 -*-

import tkinter as tk
from core.constants import THEME
from ui.window_manager import center_window
from ui.rule_list_editor import (
    RULE_DISABLED_BACKGROUND, RULE_WARNING_BACKGROUND, RuleListEditor,
)
from ui.dialogs import TextDraftSession, create_managed_text_box, show_rule_help
from ui.theme import styled_button, styled_frame
from ui.window_manager import register_popup, take_modal_control


EXCLUSION_FIELDS = (
    ("exclude_folders", "文件夹排除名单", "directory"),
    ("exclude_files", "文件排除名单", "file"),
)



EXCLUSION_RULES_TEXT = r"""排除名单填写规则

一、作用与填写
文件夹名单命中后跳过该文件夹及全部后代，源文件夹自身不参与匹配。
文件名单匹配完整文件名或源文件夹下的相对文件路径，不自动做子串匹配。
例如 cache 不匹配 mycache，README.md 不匹配 README.md.bak。
匹配不区分大小写，保存保留原大小写。

• 每行一条，不用逗号、分号或空格分隔规则；名称内部的这些字符及方括号是普通字符。
• 输入、粘贴、收藏回填实时删除全部半角双引号，包括路径内部的双引号。
  单引号、反引号和中文引号不删除。
• 空行及纯半角空格行保留位置、数量和空格，不高亮、不参与排除。
• 实际规则首尾空格参与匹配；重复行保留，不自动合并或调序。
• Tab、孤立CR及禁用控制字符不是排版；使用普通回车换行。
• 不展开环境变量或 ~，不支持行尾注释、正则、花括号扩展或取反。
• 规则不要求文件目前存在；填写绝对路径、盘符或UNC路径无效。

二、停用与无扩展名
行首 | 停用；除删除双引号外，停用正文不整理、不校验、不要求空格风险确认。
例如 |cache、|src/cache/、|*.log、|:.git*；单独 | 有效。
有前导空格的“ |cache”和“:|README”不是停用；分号也不表示停用或注释。
Ctrl+反引号逐物理行切换一个 |；无选区处理光标行，选区结束在下一行行首时排除该行。
屏幕折行不算新行；空行变为 |，||abc 变为 |abc，可一次撤销，不自动保存。

只有文件名单支持行首 :，要求文件无扩展名并匹配后续模式：
:              任意层级全部无扩展名文件
:README*       任意层级以README开头的无扩展名文件
:.git*         匹配.gitignore，不匹配.git.txt或.gitconfig.bak
:\README       只匹配源根下的无扩展名README
README、LICENSE、.env、.gitignore无扩展名；archive.tar.gz、.config.json有扩展名。
只有单独 : 可省略模式；:\、:/、::、:|及正文冒号无效。

三、路径与通配符
不加开头斜杠可从任意层级开始；开头一个 \ 或 / 只限定本次源根，不是磁盘根。
cache 匹配 cache、a\cache；\cache 只匹配根下cache。
src\cache 匹配 src\cache、a\src\cache，不匹配src\other\cache。

合法启用规则保存时统一反斜杠并移除末尾斜杠：
"src/cache/" → src\cache；/src/cache/ → \src\cache。
停用行保留原斜杠；禁止内部连续分隔符、独立 . 或 ..。
单独 \、/、重复开头斜杠和无模式的根限定符无效。

* 匹配当前段零个或多个字符，? 匹配一个字符，不跨文件夹：
*.log 匹配任意层级日志；\*.log只匹配根层；
part?.txt匹配part1.txt，不匹配part.txt或part10.txt。

** 必须独占路径段，支持零层或多层：
src\**\*.py 匹配src\a.py、src\lib\a.py、a\src\lib\a.py；
\src\**\*.py只从根下src开始。
tools\** 在文件夹名单中包含tools本身及后代文件夹，
在文件名单中只匹配tools下文件。
单独 ** 匹配对应类别全部后代，不把源根当作待排除文件夹。
a**b、**.py、***、**name无效；[ab].txt和!file.txt按字面匹配。

四、诊断与保存
红：规则无效，两份名单均不能保存；修正、删除或加 | 停用，程序不替你删除。
启用规则禁止：
• < >、正文冒号、正文竖线及控制字符；
• 空路径段、独立 .／..、非独占双星号、盘符及UNC；
• 根限定或 : 后只有半角空格；
• 名称以句点结尾或句点后只有空格，中间路径段以空格结尾；
• Windows设备名及其带扩展名形式：
  CON、PRN、AUX、NUL、CONIN$、CONOUT$、COM1—9、LPT1—9，
  以及COM¹／²／³、LPT¹／²／³。
例如CON、con.txt、CON .txt、folder \file.txt、file.、bad|name无效；
CON*、COM?.txt可作为通配模式。

黄：规则有效，可能是首尾半角空格风险或结构等价重复。
首尾空格仍参与匹配，需要当次确认；名称内部空格不一律提示。
同时有非法内容时先修红项，再判断空格风险。
重复只比较合法标准化结构及ASCII字母大小写，引用最早实际行号，不增加确认：
*.LOG与*.log、SRC/cache/与src\cache等价；
cache与\cache、README*与:README*、有无实际空格不等价。
不判断一般包含关系，不删除重复。

灰：停用；空白排版不高亮。光标所在物理行的原因显示在底部。
确认、保存和关闭期间优先显示操作状态；保存失败提示保持至业务名单保存成功。
诊断的转义展示用于看清字符，不要求输入转义形式；空白行同样占行号。

应用／保存均校验并整理两份名单；整理文字不代表保存成功。
应用成功后留在窗口，保存成功后关闭，失败保留草稿。
取消只放弃尚未应用的内容；标题关闭及Esc对未保存变化询问保存。
只改空行或空格行也属于修改。

五、收藏与实际效果
收藏保存校验对应名单，支持新增、覆盖、改名、删除及原文回填。
回填只删除双引号，业务保存时再整理。
业务名单可为空或只有排版；新增、覆盖和改名收藏至少需一条非排版行，
停用行也可，红项仍拒绝。仅排版拒绝不整理草稿；历史仅排版收藏不自动删除。
收藏及保存均保留排版和重复。

扫描不列出、不统计排除对象。合并文件夹不读取排除文件正文，不生成占位；
排除文件夹不进入，仅在成果尾部列该文件夹。
合并文件不使用排除名单；组合合并的明确文件来源可补回排除项，
被排除文件夹中的明确文件也可补入。
来源链接预扫描后集中选择，未选路线不读取正文；取消不撤销已发生的元信息访问。
同对象只存一份正文，其他路径保留引用；遗漏名单不作为拆分输入。
明确可处理的正文读取／解码失败列被动失败；安全、资源或来源漂移仍中断。
文件夹遍历自动跳过输出文件，文件列表明确选中输出文件时拒绝。
"""


def show_exclusion_rules(parent):
    """展示只读帮助，不读取草稿、不提交配置。"""
    return show_rule_help(
        parent, "排除名单 - 填写规则", EXCLUSION_RULES_TEXT,
        width=900, height=720,
    )


class ExclusionDraftSession(TextDraftSession):
    """排除业务拥有两份名单的联合接受与提交。"""

    def __init__(self, dialog, commits, config, widgets, status):
        super().__init__(dialog, commits, config, widgets)
        self.status = status
        self.list_editor = RuleListEditor(
            dialog, commits, widgets, EXCLUSION_FIELDS, status, config,
            semantics="exclusion",
        )

    def values(self):
        return self.list_editor.values()

    def has_changes(self, values):
        return self.list_editor.has_changes()

    def accept(self, values):
        editor = self.list_editor
        with editor.operation_status("正在校验并保存排除名单"):
            completed = False
            try:
                results = editor.prepare(values)
                if not editor.confirm(results):
                    editor.set_status(
                        "本次未保存：名单需要修正"
                        if any(result.has_errors for result in results.values())
                        else "本次未保存：空格风险确认已取消"
                    )
                    return False
                completed = super().accept({
                    field: result.normalized_text
                    for field, result in results.items()
                })
                if completed:
                    editor.accepted(results)
                    editor.set_status("已保存")
                else:
                    editor.mark_save_failed()
                return completed
            finally:
                # 自然传播程序异常，同时保留操作未完成事实。
                # 红项拒绝和取消未尝试持久化，不登记保存失败。
                if not completed and editor.base_status == "校验完成，等待确认或保存":
                    editor.set_status("保存未完成，内容仍在当前窗口")

    def prepare_close(self):
        with self.list_editor.operation_status("正在处理排除名单关闭决定"):
            return super().prepare_close()


def create_exclusion_dialog(parent, title, config, commits, page):
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(bg=THEME["bg"])
    dialog.transient(parent)
    take_modal_control(dialog)
    center_window(dialog, 920, 780)

    header = styled_frame(dialog)
    header.pack(fill="x", padx=16, pady=(12, 4))
    tk.Label(
        header,
        text="快捷键：Ctrl+F 查找，Ctrl+H 替换，Ctrl+Z 撤销，Ctrl+Y 重做，Ctrl+` 逐行停用／启用。",
        justify="left", anchor="w",
        bg=THEME["bg"], fg=THEME["fg_label"], font=THEME["font_main"],
        wraplength=730,
    ).pack(side="left", fill="x", expand=True, padx=(0, 12))
    styled_button(
        header, "填写规则", lambda: show_exclusion_rules(dialog), width=10,
    ).pack(side="right")

    legend = styled_frame(dialog)
    legend.pack(fill="x", padx=16, pady=(4, 4))
    tk.Label(
        legend, text="色块图例：", bg=THEME["bg"], fg=THEME["fg_label"],
        font=THEME["font_main"],
    ).pack(side="left", padx=(0, 8))
    for color, description in (
        (THEME["danger_bg"], "红：无效，阻止保存"),
        (RULE_WARNING_BACKGROUND, "黄：空格风险或结构重复"),
        (RULE_DISABLED_BACKGROUND, "灰：临时停用，不参与排除"),
    ):
        tk.Label(
            legend, text="  ", bg=color, relief="solid", bd=1,
        ).pack(side="left", padx=(0, 5))
        tk.Label(
            legend, text=description, bg=THEME["bg"], fg=THEME["fg_label"],
            font=THEME["font_main"],
        ).pack(side="left", padx=(0, 16))

    body = styled_frame(dialog)
    body.pack(fill="both", expand=True, padx=16)
    widgets = {}
    for field, name, _ in EXCLUSION_FIELDS:
        label = (
            "排除文件夹名称 / 相对路径"
            if field == "exclude_folders" else
            "排除完整文件名 / 相对路径"
        )
        widgets[field] = create_managed_text_box(
            body, label, config[field], height=11, mono=True, commits=commits,
            favorite_key=f"{page}_{field}", wrap_config_key=f"{page}.{field}",
        )
    status = tk.StringVar(master=dialog, value="尚未校验")
    session = ExclusionDraftSession(dialog, commits, config, widgets, status)
    buttons = styled_frame(dialog)
    buttons.pack(fill="x", padx=16, pady=12)

    # 先为按钮保留完整空间，提示只消费剩余宽度。
    actions = styled_frame(buttons)
    actions.pack(side="right", anchor="s", padx=(12, 0))
    styled_button(actions, "取消", session.cancel, width=10).pack(
        side="right", padx=(8, 0),
    )
    styled_button(
        actions, "保存", session.save_and_close, width=10, accent=True,
    ).pack(side="right", padx=(8, 0))
    styled_button(actions, "应用", session.apply, width=10).pack(side="right")

    # width=1 避免长提示提出过大的横向尺寸请求；
    # 实际宽度由剩余空间决定，窗口缩放时同步调整换行宽度。
    status_label = tk.Label(
        buttons, textvariable=status, anchor="w", justify="left",
        width=1, wraplength=1,
        bg=THEME["bg"], fg=THEME["fg_dim"], font=THEME["font_main"],
    )
    status_label.pack(side="left", fill="x", expand=True)

    def resize_status_wrap(event):
        status_label.configure(wraplength=max(1, event.width))

    status_label.bind("<Configure>", resize_status_wrap)
    register_popup(dialog, session.close, prepare_close=session.prepare_close)
    parent.wait_window(dialog)
    return session.saved and not getattr(parent._root(), "_zipatch_closed", False)
