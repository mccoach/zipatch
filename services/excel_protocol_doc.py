# -*- coding: utf-8 -*-

"""Excel运行时唯一协议正文；不执行外部Markdown。"""

PATCH_PROTOCOL_DOC_SOURCE_PATH = ""
PATCH_PROTOCOL_DOC_SOURCE_SHA256 = ""
PATCH_PROTOCOL_DOC_UPDATED_AT = ""

PATCH_PROTOCOL_DOC_TEXT = r"""# Excel信息修改协议

协议：ZIPATCH_EXCEL_V1。一包一个当前已打开工作簿。
供AI生成完整修改包，不是ZIPATCH_V3源码文件包或阅读报告。

## 安全与流程

完整解析、预演、确认 → SaveCopyAs同目录副本 → 内存修改 → 回读。
副本名：原名_YYYYMMDDHHMMSS.原扩展名；同秒冲突停止，不覆盖。
不自动保存、关闭或重开原工作簿，不运行宏或窗体，不主动编译或刷新。
失败停止，前序及当前部分改变可能保留，不自动回滚或重试。
工作期间停止其他自动化、刷新及共同编辑；Interactive不是事务锁。
工作簿须有完整保存路径、唯一命中、可写、无VBA签名、工程处于设计状态。
不修改信任，不解除保护。
接口接通不等于全部Office环境已经实测。

## 原文结构

<<ZIPATCH_EXCEL_V1 boundary="ZIPATCH_BOUNDARY_EXAMPLE_20261208221300_M7R4K9Q2">>
---WORKBOOK
E:\测试\业务副本.xlsm
ZIPATCH_BOUNDARY_EXAMPLE_20261208221300_M7R4K9Q2
---OP replace_code id="op001" kind="standard"
---COMPONENT
Module1
ZIPATCH_BOUNDARY_EXAMPLE_20261208221300_M7R4K9Q2
---CODE
Option Explicit
ZIPATCH_BOUNDARY_EXAMPLE_20261208221300_M7R4K9Q2
---END_OP
<</ZIPATCH_EXCEL_V1>>

实际包首尾独占行；包内不放Markdown围栏或包外说明。
WORKBOOK必须是完整绝对路径，不加外层引号。
boundary以ZIPATCH_BOUNDARY_开头，至少32字符，只含ASCII字母数字、_.-；
AI生成包含14位时间码，不能与正文独占行冲突，全包统一。
id全包唯一，只含ASCII字母数字、下划线、短横线。
原文不转义；块最后一行到boundary的换行是分隔符。
需要源码真实尾换行时保留对应空行。
CODE、NEW允许为空。写入转CRLF，一个尾换行作为结束符，额外尾空行保留。
不使用PATH、CONTENT、if_exists或自创字段。

## 类型及操作

kind：standard=1；class=2；userform=3；document=100。
COMPONENT始终填写修改前VBComponent名称。
工作表使用CodeName，不使用标签；工作簿模块不假定名为ThisWorkbook。

| OP | 头参数 | 原文块 |
| --- | --- | --- |
| add_component | id、kind | COMPONENT、CODE；userform可另带PROPERTIES |
| replace_code | id、kind | COMPONENT、CODE |
| replace_exact | id、kind、count | COMPONENT、OLD、NEW |
| replace_between | id、kind | COMPONENT、START_MARKER、END_MARKER、CODE |
| rename_component | id、kind | COMPONENT、NEW_NAME |
| delete_component | id、kind | COMPONENT |
| rename_sheet | id、kind | COMPONENT、NEW_NAME |
| set_form_properties | id、kind | COMPONENT、PROPERTIES |

新增／删除只允许standard、class、userform，不允许document。
UserForm删除包括整个设计和控件；清空代码不会删除组件或宿主。
改名不自动重构代码、宏绑定或外部引用。
组件名以字母开头，最多31字符，仅字母数字下划线；还须被原生宿主接受。
rename_sheet只允许document且对应普通工作表，修改标签而不是CodeName。
工作表标签最多31字符，不含[]:*?/\及控制字符，不以单引号开头或结尾。
本阶段不开放工作表增删、控件树、单元格、引用及任意COM操作。

## 窗体属性

set_form_properties只允许kind="userform"。
PROPERTIES为非空严格JSON对象，字段不重复。
Caption、Tag：字符串。
Enabled、ShowModal：布尔值。
StartUpPosition：整数0、1、2、3。
Left、Top、Width、Height：有限数字，单位为点；尺寸必须大于0。
位置相对于原生窗体坐标含义，不推测运行界面。
尺寸回读允许不超过半点的原生舍入；其他属性按原类型和值核验。
不支持字段整包拒绝，不开放动态任意属性调用。

示例原文块：
---PROPERTIES
{"Caption":"录入窗口","Width":480,"Height":320,"Enabled":true,"StartUpPosition":1}
本包boundary

## 组合与定位

同组件局部替换基于同一原代码，原区间不重叠，一次组合全文。
replace_exact：count为规范正整数，OLD非空，非重叠命中数恰好等于count。
replace_between：开始锚点全文唯一，结束锚点在开始完整结束后恰好一处；
区间包含两个锚点，希望保留的锚点必须写回CODE。
全文替换不能重复或与局部替换混用。
新增和删除不能与同组件其他OP混用；新增携带最终初始状态。
不支持名称交换、先删复用同名、按本包改名后的名称继续定位。
同窗体每个属性只能设置一次。
代码可与组件改名、窗体属性组合；先改名称和属性，再写代码。
这些动作若联动了原代码，停止，不用旧成果覆盖；依据最新导出生成新包。
工作表标签改名必须单独成包，只包含rename_sheet，避免旧代码覆盖宿主联动。
DeleteLines与InsertLines不是原子事务。
每个实际改代码组件一次最终全文回读，不逐OP发布中间代码。
整包任一预演失败不执行通过子集。

## 独立恢复备份

页面“恢复备份”：扫描已打开工作簿选择目标，再从目标所在文件夹选择来源。
选择来源后选择磁盘版本、内存版本或取消。
磁盘版本使用最近保存的文件，不含未保存修改，不要求来源关闭。
内存版本使用已打开来源的当前最新内容，SaveCopyAs生成独立临时材料，
不保存来源原文件；正在输入的单元格须先确认。
准备失败可重试、返回版本选择或取消，保持当前目标和来源。
材料取得后固定版本，不因来源随后编辑而替换材料。
正式目标保护、关闭、替换和重开仍只执行一次，失败不整段重试。
没有自动认证备份归属，最终确认必须核对目标和来源。
一次确认后保存原名_恢复前_YYYYMMDDHHMMSS.原扩展名。
准备来源的独立替换成果 → 关闭目标不保存 → 确认已关闭 →
替换原路径 → 不更新链接、禁用VBA宏和事件重开 → 恢复临时设置。
来源备份与恢复前副本都保留。
目标须只有一个窗口，来源目标扩展名一致且是独立普通文件。
不支持共享硬链接、特殊密码流程或Excel 4.0宏样本。
宏安全设置不禁用Excel 4.0宏；不保证重开绝无提示、计算或连接行为。
失败分别报告关闭、替换、重开状态；不自动回滚或换来源。
替换成功而重开失败时磁盘已改变，不能称为原文件未修改。
普通修改失败不会隐式启动整本恢复。

## 生成、报告与维护

使用真实路径、组件名、类型和原文，不猜锚点，不放省略或占位代码。
预演显示共同组件及属性、名称目标，失败通过id定位。
副本非空及接口返回不等于副本内容已经独立验收。
结果保存失败不重新执行Excel操作。
修改成功提示尚未由程序保存，用户自行决定保存。
执行前可拒绝确认，不提供修改中主动停止入口。
实际失败或协调界面失效时停止后续，不能强制打断COM调用或撤销前序改变。
独立预演不保留执行资格；执行入口重新准备并确认。
从Markdown更新只改变本页面内置说明，不改变执行能力。
"""