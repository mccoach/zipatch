# Zipatch_Excel_V1_修改包协议规范

**执行声明：**AI 在生成 Excel 信息修改包时，必须严格遵守本文规定的包结构、操作范围、定位方式、组合限制及安全边界。不得以普通任务授权、实现便利或其他项目文件替代、绕过本文档的约束。

**维护声明：**本文描述 ZIPATCH_EXCEL_V1 的现有契约，是适用于所有Excel相关项目的通用核心交付协议。未经人类针对本文档修改的明确指令授权，AI 不得擅自更改任何内容。确有修改必要时，AI 可提出建议及理由，但必须获得明确授权后方可实施；一般任务授权不得视为修改本文档的授权。

协议名固定为：`ZIPATCH_EXCEL_V1`。

本文供 AI 生成可交给 Excel 信息修改执行器的完整修改包。它不是 ZIPATCH_V3 源码文件修改包，不是 Excel 阅读报告，也不是可直接运行的 VBA 脚本。

---

## 1. 适用范围与核心区别

### 1.1 修改目标

一个修改包只针对一个当前已打开的工作簿。

目标通过包内 `WORKBOOK` 的完整绝对路径指定；组件通过修改前的 VBComponent 名称定位，并声明其实际类型。

本协议支持：

- 新增标准模块、类模块或 UserForm；
- 替换组件完整代码；
- 精确替换组件代码中的旧文本；
- 替换两个代码锚点覆盖的完整区间；
- 重命名组件；
- 删除标准模块、类模块或 UserForm；
- 重命名普通工作表的标签；
- 设置允许范围内的 UserForm 属性。

### 1.2 不支持的能力

不得在修改包中要求或编码为操作字段：

- 文件、目录的创建、移动、复制或删除；
- 工作表的新增或删除；
- 单元格、公式、样式或其他表格数据修改；
- 引用的增删；
- UserForm 控件树、二进制设计资源或任意 COM 操作；
- 密码破解、解除保护或修改信任设置；
- 运行宏、运行窗体、主动编译或主动刷新；
- 自动保存、自动关闭或自动重开普通修改的原工作簿；
- 普通修改失败后的自动回滚或自动整本恢复。

需要上述能力时，不得通过自创 OP、属性或字段绕过限制。

### 1.3 与源码文件修改包的区别

本协议不使用 `PATH`、`NEW_PATH`、`CONTENT`、`if_exists` 或文件、目录操作。

`WORKBOOK` 是工作簿完整绝对路径，不是相对项目根目录的路径。

`COMPONENT` 是修改前的组件名称，不是文件路径，也不一定是工作表标签。

`CODE` 是组件代码正文，不是完整工作簿内容，也不包含 UserForm 的全部设计资源。

不得将 ZIPATCH_V3 的格式或文件操作语义直接套用到本协议。

---

## 2. 安全流程与执行条件

### 2.1 普通修改流程

完整解析 → 完整预演 → 用户确认 → SaveCopyAs 同目录副本 → 内存修改 → 回读核验。

整包任一预演失败，不执行已经通过的子集。

独立预演不保留执行资格。执行入口必须重新准备并确认，不能把早先预演成功当作当前状态仍然有效的证明。

### 2.2 执行前提

目标工作簿必须：

1. 已经在 Excel 中打开；
2. 具有完整保存路径；
3. 在当前连接范围内唯一命中；
4. 可写；
5. 无 VBA 签名；
6. VBA 工程处于设计状态；
7. 满足实际目标对象所需的原生访问条件。

程序不修改信任设置，不解除保护。对象访问被拒绝时应停止，不得生成“先解除保护再继续”的隐含流程。

工作期间应停止其他自动化、刷新及共同编辑。`Interactive` 设置不是事务锁，不保证排除所有并发改变。

### 2.3 修改前副本

副本由执行器管理，修改包不声明备份路径。

副本位于原工作簿同目录，命名为：

`原名_YYYYMMDDHHMMSS.原扩展名`

同秒命名冲突时停止，不覆盖已有副本。

副本非空或 SaveCopyAs 接口返回成功，不等于副本内容已经完成独立验收。

### 2.4 成功与失败的实际含义

普通修改在工作簿内存中执行，不由程序自动保存原工作簿。

修改成功后，用户自行决定是否保存。

实际失败时停止后续操作；前序改变及当前操作的部分改变可能保留。不自动回滚，不自动重试，不重新执行整包。

`DeleteLines` 与 `InsertLines` 不是原子事务。不能把“失败”解释为“原代码完全未改变”。

接口接通、预演成功或回读成功，不等于所有 Office 环境均已实测，也不等于代码已经编译或业务逻辑已经验证。

---

## 3. 交付载体与基本结构

### 3.1 Markdown 交付要求

AI 应把完整修改包放在一个 Markdown `text` 代码块中，便于一次复制。

外层围栏默认至少使用四个反引号；如果载荷正文包含同等或更长的连续反引号，外层围栏必须继续加长。

外层 Markdown 围栏不属于载荷，不得粘贴进执行器。

回复可在代码块外说明修改范围、风险和验证方法，但这些说明不得进入包头与包尾之间。

### 3.2 基本结构

````text
<<ZIPATCH_EXCEL_V1 boundary="ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_A1B2C3D4">>
---WORKBOOK
E:\测试\业务副本.xlsm
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_A1B2C3D4
---OP replace_code id="op001" kind="standard"
---COMPONENT
Module1
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_A1B2C3D4
---CODE
Option Explicit
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_A1B2C3D4
---END_OP
<</ZIPATCH_EXCEL_V1>>
````

### 3.3 结构要求

1. 首个非空行必须是包头，最后非空行必须是包尾。
2. 包头和包尾各自独占一行。
3. 包内首先声明一个 `WORKBOOK` 块，随后声明 OP。
4. 一个包只声明一个工作簿，不在 OP 内重复声明 `WORKBOOK`。
5. 每个 OP 以 `---OP ...` 开始，以 `---END_OP` 结束。
6. 每个 OP 都声明唯一 `id` 和规定的 `kind`。
7. 每个 OP 只使用当前操作定义允许的头参数和原文块。
8. 所有原文块使用包头声明的同一个 boundary 结束。
9. 包内不得插入 Markdown 围栏、说明段落、阅读报告或省略占位内容。
10. 包头前、包尾后不得在载荷中放置其他非空内容。

包头固定形式：

`<<ZIPATCH_EXCEL_V1 boundary="ZIPATCH_BOUNDARY_...">>`

包尾固定为：

`<</ZIPATCH_EXCEL_V1>>`

---

## 4. boundary 与 OP 标识

### 4.1 boundary

boundary 是所有原文块共用的结束标记，不是正文转义机制。

要求：

1. 以 `ZIPATCH_BOUNDARY_` 开头；
2. 总长度至少 32 个字符；
3. 仅包含 ASCII 字母、数字、下划线、短横线和点；
4. AI 生成时包含 14 位创建时间码 `YYYYMMDDHHMMSS`；
5. 全包统一；
6. 不得在任一原文块正文中作为独立一行出现；
7. 每次结束原文块时必须独占一行；
8. 不得为了处理正文中的引号或反斜杠而改变正文。

创建时间码是生成要求，不用作工作簿版本标识，也不证明原文新鲜程度。

合法示例：

`ZIPATCH_BOUNDARY_TASK_20261213195900_M7R4K9Q2`

### 4.2 OP id

每个 OP 必须声明非空、全包唯一的 `id`。

id 仅使用 ASCII 字母、数字、下划线和短横线。

推荐使用递增编号，可附语义后缀：

- `op001_add_helper`
- `op002_fix_validation`
- `op003_set_form_caption`

id 用于报告定位，不是执行依赖、变量或目标对象名称。

---

## 5. 工作簿、组件与工作表定位

### 5.1 WORKBOOK

`WORKBOOK` 必须填写目标已打开工作簿的真实完整绝对路径。

正确示例：

````text
---WORKBOOK
E:\测试\业务副本.xlsm
本包boundary
````

要求：

- 不加外层引号；
- 不进行字符串转义；
- 不使用相对路径、环境变量或通配符；
- 不用文件名替代完整路径；
- 不把阅读导出 TXT 的路径写成工作簿路径；
- 不猜测目标路径，也不默认当前活动工作簿就是目标。

`WORKBOOK` 指定目标，不授权执行器打开尚未打开的文件。

### 5.2 COMPONENT

`COMPONENT` 始终填写修改前的 VBComponent 名称。

要求：

- 从最新真实导出或当前对象信息取得；
- 不使用文件扩展名；
- 不使用组件导出文件路径；
- 不使用改名后的名称继续定位同包后续操作；
- 不根据代码内容猜测组件名称或类型。

### 5.3 工作表与工作簿文档模块

工作表组件使用 CodeName 定位，不使用工作表标签。

例如：

- CodeName：`SheetOrders`
- 标签：`订单明细`

此时 `COMPONENT` 应写 `SheetOrders`。

工作簿文档模块也使用真实组件名，不假定一定叫 `ThisWorkbook`。

`rename_sheet` 修改的是工作表标签，不是 CodeName。

### 5.4 kind

OP 头使用下列文本枚举：

| kind | 原生类型值 | 对象 |
| --- | --- | --- |
| `standard` | 1 | 标准模块 |
| `class` | 2 | 类模块 |
| `userform` | 3 | UserForm |
| `document` | 100 | 工作表或工作簿等宿主文档模块 |

例如：`kind="standard"`。

不得把显示名、数字字符串或自行定义的类型写成 kind。

---

## 6. OP 总览与允许字段

| OP | 头参数 | 必需原文块 | 可选原文块 |
| --- | --- | --- | --- |
| `add_component` | `id`、`kind` | `COMPONENT`、`CODE` | 仅 userform 可带 `PROPERTIES` |
| `replace_code` | `id`、`kind` | `COMPONENT`、`CODE` | 无 |
| `replace_exact` | `id`、`kind`、`count` | `COMPONENT`、`OLD`、`NEW` | 无 |
| `replace_between` | `id`、`kind` | `COMPONENT`、`START_MARKER`、`END_MARKER`、`CODE` | 无 |
| `rename_component` | `id`、`kind` | `COMPONENT`、`NEW_NAME` | 无 |
| `delete_component` | `id`、`kind` | `COMPONENT` | 无 |
| `rename_sheet` | `id`、`kind` | `COMPONENT`、`NEW_NAME` | 无 |
| `set_form_properties` | `id`、`kind` | `COMPONENT`、`PROPERTIES` | 无 |

要求：

1. 必需字段不得缺失。
2. 不重复声明同名头参数或同名原文块。
3. 不使用未知参数、未知原文块或其他 OP 的字段。
4. 组件名称、代码、锚点、属性及新名称写入原文块，不写进 OP 头。
5. 除表中明确列出的参数外，不添加执行顺序、重试、覆盖、解保护或恢复参数。

---

## 7. 通用原文块与换行规则

### 7.1 原文处理

原文块不采用 JSON 字符串或 Python 字符串转义。

代码中的引号、反斜杠、空格、缩进和源码符号按原文写入。

`PROPERTIES` 的内容本身是 JSON，因此其内部遵守 JSON 语法；这不代表其他原文块也使用 JSON 转义。

每个原文块最后一行到 boundary 之间的换行是分隔符，不应误当作额外代码内容。

### 7.2 空值

- `CODE` 允许为空；
- `NEW` 允许为空；
- `OLD` 不允许为空；
- `START_MARKER`、`END_MARKER` 不允许为空；
- `WORKBOOK`、`COMPONENT`、`NEW_NAME` 不允许为空；
- `PROPERTIES` 必须是非空严格 JSON 对象。

空 CODE 可以表示清空组件代码，但不表示删除组件、工作表、工作簿或窗体设计。

空 NEW 表示删除 OLD 命中的代码文本，但不表示删除组件。

### 7.3 尾换行与写入

写入代码转为 CRLF。

一个尾换行作为结束符处理，额外尾空行保留。

需要源码真实尾换行时，应在正文与 boundary 之间保留对应空行。

不得把本协议当作任意二进制或任意文件字节保真写入机制。AI 不应依赖换行表示差异制造定位条件，也不得擅自删除原文缩进、空格或正文字符。

### 7.4 示例记号

后文操作片段中的 `本包boundary` 是说明记号，不是合法实际边界。

实际生成必须替换为包头声明的完整 boundary。

完整示例的路径、组件和代码也只代表明确假设的样本，不能直接代替用户真实基线。

---

## 8. 各 OP 定义

### 8.1 add_component

新增组件，并提供最终初始代码；新增 UserForm 可同时提供允许的属性。

````text
---OP add_component id="op001_add_helper" kind="standard"
---COMPONENT
ReportHelper
本包boundary
---CODE
Option Explicit

Public Function HasText(ByVal value As String) As Boolean
    HasText = (Len(Trim$(value)) > 0)
End Function
本包boundary
---END_OP
````

规则：

1. 只允许 `standard`、`class`、`userform`。
2. 不允许新增 `document`。
3. 新名称必须满足组件命名规则，并被原生宿主接受。
4. 不支持覆盖已有同名组件。
5. 新增不能与同组件其他 OP 混用。
6. 新增应直接携带最终初始状态，不能先新增再用后续 OP 改名、改代码或设置属性。
7. 新增 UserForm 不等于导入完整窗体设计；本协议不提供控件树或二进制设计资源载荷。

### 8.2 replace_code

替换已有组件的完整代码。

````text
---OP replace_code id="op002_replace_module" kind="standard"
---COMPONENT
ReportHelper
本包boundary
---CODE
Option Explicit

Public Function HasText(ByVal value As String) As Boolean
    HasText = (Len(value) > 0)
End Function
本包boundary
---END_OP
````

规则：

1. 目标组件必须存在且类型匹配。
2. CODE 是最终完整组件代码，不是增量片段。
3. 应保留仍然需要的声明、过程及注释，不用省略号代替未修改部分。
4. CODE 允许为空，表示清空代码。
5. 同组件不能重复全文替换。
6. 同组件全文替换不能与局部替换混用。
7. 清空 UserForm 或 document 的代码不会删除其设计或宿主对象。

### 8.3 replace_exact

按原代码中的精确旧文本进行替换。

````text
---OP replace_exact id="op003_fix_condition" kind="standard" count="1"
---COMPONENT
ReportHelper
本包boundary
---OLD
    HasText = (Len(value) > 0)
本包boundary
---NEW
    HasText = (Len(Trim$(value)) > 0)
本包boundary
---END_OP
````

规则：

1. 目标组件必须存在且类型匹配。
2. `count` 必填，使用规范正整数，例如 `"1"`、`"2"`。
3. 不使用零、负数、小数、指数、前导加号或前导零。
4. OLD 非空，必须来自真实原代码。
5. 实际非重叠命中数必须恰好等于 count。
6. count 大于 1 时，各处非重叠命中均使用同一 NEW 替换。
7. NEW 允许为空。
8. 同组件多个局部替换均基于同一份修改前代码定位。
9. 与同组件其他局部替换的旧文本实际位置区间不得重叠。

不要用很短的公共词作为 OLD 后通过猜测 count 扩大修改范围。应提供足够上下文，确认所有命中都属于授权修改。

### 8.4 replace_between

替换从开始锚点到结束锚点的完整区间，包含两个锚点。

````text
---OP replace_between id="op004_replace_function" kind="standard"
---COMPONENT
ReportHelper
本包boundary
---START_MARKER
Public Function HasText(ByVal value As String) As Boolean
本包boundary
---END_MARKER
End Function
本包boundary
---CODE
Public Function HasText(ByVal value As String) As Boolean
    HasText = (Len(Trim$(value)) > 0)
End Function
本包boundary
---END_OP
````

规则：

1. 目标组件必须存在且类型匹配。
2. 两个锚点非空，按真实代码原文填写。
3. 开始锚点在组件原代码全文中必须恰好一处。
4. 结束锚点从开始锚点完整结束后搜索，在该有效范围内必须恰好一处。
5. 不要求结束锚点全文唯一，但不能在有效后置范围中存在多个候选。
6. 不自动选择第一处、最近一处或最远一处终点。
7. 替换区间包含开始和结束锚点。
8. 希望保留的锚点必须写回 CODE。
9. CODE 是完整新区间，允许为空。
10. 与同组件其他局部替换的旧区间不得重叠。

示例中的 `End Function` 只有在有效后置范围中唯一时才可使用。真实模块包含多个后续函数时，应改用唯一多行上下文或其他稳定终点。

### 8.5 rename_component

修改已有 VBComponent 的名称。

````text
---OP rename_component id="op005_rename_component" kind="standard"
---COMPONENT
ReportHelper
本包boundary
---NEW_NAME
ReportUtilities
本包boundary
---END_OP
````

组件名称要求：

1. 以字母开头；
2. 最多 31 个字符；
3. 仅使用字母、数字和下划线；
4. 还必须被原生宿主接受；
5. 不得与其他组件名称产生冲突。

规则：

- COMPONENT 写修改前名称。
- 不自动重构代码引用、宏绑定或外部引用。
- 不支持名称交换或依赖前序改名释放名称。
- 不使用改名后的名称定位同包其他 OP。
- 可在组合规则允许时与代码及窗体属性修改配合。
- 如果改名联动改变了原代码，应停止，不用旧预演代码覆盖最新宿主结果。

### 8.6 delete_component

删除已有标准模块、类模块或 UserForm。

````text
---OP delete_component id="op006_delete_unused" kind="standard"
---COMPONENT
UnusedHelper
本包boundary
---END_OP
````

规则：

1. 只允许 `standard`、`class`、`userform`。
2. 不允许删除 `document`。
3. 目标必须存在且类型匹配。
4. 删除 UserForm 包括整个设计和控件，不只是代码。
5. 删除不能与同组件其他 OP 混用。
6. 不支持先删除再新增同名组件。
7. 仅在用户明确要求删除时使用，不把清空代码自动升级为删除组件。
8. 删除不会自动修复其他代码、宏绑定或外部引用。

### 8.7 rename_sheet

修改普通工作表的标签。

````text
---OP rename_sheet id="op007_rename_sheet" kind="document"
---COMPONENT
SheetOrders
本包boundary
---NEW_NAME
订单明细
本包boundary
---END_OP
````

规则：

1. 只允许 `kind="document"`。
2. COMPONENT 必须对应普通工作表，不能指向工作簿模块。
3. COMPONENT 使用修改前的 CodeName，不使用旧标签。
4. NEW_NAME 是新标签，不是新 CodeName。
5. 标签最多 31 个字符。
6. 不包含 `[]:*?/\` 或控制字符。
7. 不以单引号开头或结尾。
8. 新标签还须通过原生宿主接受与冲突检查。
9. 工作表标签改名必须独立成包，包内只包含 rename_sheet。
10. 不与代码、组件改名、组件增删或窗体属性操作混用。

标签改名可能触发宿主联动。独立成包是为了避免旧代码成果覆盖联动后的状态，不代表程序保证自动修正所有引用。

### 8.8 set_form_properties

设置已有 UserForm 的允许属性。

````text
---OP set_form_properties id="op008_set_form_properties" kind="userform"
---COMPONENT
EntryForm
本包boundary
---PROPERTIES
{"Caption":"录入窗口","Width":480,"Height":320,"Enabled":true,"StartUpPosition":1}
本包boundary
---END_OP
````

规则：

1. 只允许 `kind="userform"`。
2. 目标必须是实际 UserForm。
3. PROPERTIES 必须是非空严格 JSON 对象。
4. 不允许重复 JSON 字段。
5. 不允许注释、尾逗号、NaN、Infinity 或未知属性。
6. 同窗体每个属性在一包中只能设置一次。
7. 不开放任意动态属性调用。
8. 可以与允许的组件改名和代码修改组合。
9. 如果属性设置联动改变了原代码，应停止，不用旧代码覆盖。

---

## 9. UserForm 属性契约

允许属性如下：

| 属性 | 类型与限制 |
| --- | --- |
| `Caption` | 字符串 |
| `Tag` | 字符串 |
| `Enabled` | 布尔值 |
| `ShowModal` | 布尔值 |
| `StartUpPosition` | 整数 0、1、2、3 |
| `Left` | 有限数字，单位为点 |
| `Top` | 有限数字，单位为点 |
| `Width` | 有限数字，单位为点，必须大于 0 |
| `Height` | 有限数字，单位为点，必须大于 0 |

要求：

- 字符串、布尔值与数字使用真实 JSON 类型，不互相替代。
- `"true"` 不是布尔值 true。
- `"480"` 不是数字 480。
- true、false 不得冒充整数或尺寸。
- 未知字段导致整包拒绝，不静默忽略。
- 位置按原生窗体坐标含义解释，不推测运行时屏幕布局。
- 不运行窗体来验证外观。
- 尺寸回读允许不超过半点的原生舍入。
- 其他属性按原类型和值核验。

设置这些属性不等于修改完整窗体设计，也不等于验证最终交互体验。

---

## 10. 全局组合、冲突与执行顺序

### 10.1 基线规则

同组件局部替换全部基于同一份修改前代码独立定位，然后一次组合最终全文。

后续 OP 不得依赖前序 OP 产生的代码、名称或其他中间结果。

OP 的书写顺序不应被解释为任意 COM 调用顺序，也不能绕过共同组件的组合规则。

### 10.2 代码互斥

同组件：

- 只能有一次全文替换；
- 全文替换不能与局部替换混用；
- 多个局部替换的旧区间不得重叠；
- 相邻区间不得共享锚点占用的实际字符位置；
- 比较的是实际旧位置，不是 OLD 或锚点字符串是否不同。

连续或相互影响的修改区域应合并为更大的一次替换，或者在已取得完整代码时使用 replace_code。

### 10.3 新增与删除

新增或删除不能与同组件其他 OP 混用。

禁止：

- 新增后继续局部修改；
- 新增后继续改名；
- 新增后另用 OP 设置窗体属性；
- 删除后重新使用同名；
- 删除同一组件后继续修改其代码。

新增直接提供最终初始状态；新增 UserForm 的允许属性放在该 add_component 的 PROPERTIES 中。

### 10.4 名称与属性

不支持：

- 两组件名称交换；
- 先删再复用同名；
- 依赖前序改名释放名称；
- 按本包改名后的名称继续定位；
- 同窗体同一属性重复设置。

代码可以与组件改名、窗体属性组合。

组合时先修改名称和属性，再写代码；如果名称或属性动作联动改变了原代码，应停止，并依据最新导出生成新包。

### 10.5 工作表标签改名

只要包中包含 rename_sheet，该包就只能包含 rename_sheet。

不要因为标签改名与某段代码“看似无关”，就把它们混在一起。

### 10.6 回读单元

每个实际修改代码的组件执行一次最终全文回读。

不逐 OP 发布中间代码，也不把局部替换各自成功等同于最终组件已经通过核验。

---

## 11. AI 生成前的资料与定位要求

### 11.1 必要资料

生成实际包前，应取得：

- 目标已打开工作簿的真实完整路径；
- 目标组件修改前名称及实际 kind；
- 局部替换所需的真实原代码；
- 全文替换所需保留的完整组件代码；
- 改名目标、窗体属性或删除范围的明确需求；
- 判断名称冲突和组合安全所需的相关对象信息。

资料不足时，应向用户索取缺失内容，不猜路径、组件、类型或锚点。

### 11.2 原代码新鲜度

以最新导出或当前确认的代码为基线。

如果用户或 Excel 宿主已改变代码、名称或属性，应重新取得基线。

阅读导出成功不等于导出了所有对象和全部信息。缺项、访问失败或未选择的组件，不能当作“对象不存在”或“代码为空”。

### 11.3 锚点质量

- 优先使用唯一过程声明、稳定结构和多行上下文。
- 不用空行、单独 `---`、常见短句或未经确认的 `End Sub`、`End Function` 作为定位依据。
- OLD 必须来自真实原文，不靠语义近似。
- 起点全文唯一，终点在起点完整结束后的范围唯一。
- 不擅自修剪原文空格或缩进。
- 定位不安全时扩大上下文，改用更大的替换，或索取完整代码。

使用 replace_code 也必须有足够资料保留未授权删除的内容，不能用全文替换掩盖资料不足。

---

## 12. 确认、取消与失败报告

### 12.1 确认与取消

执行前可以拒绝确认。

普通修改不提供修改中主动停止入口。不要承诺已经开始的 COM 调用可被立即打断。

连接或准备阶段的主动取消应显示为取消，不解释为程序崩溃。但取消不证明资源归还已经成功，也不自动撤销此前实际改变。

实际失败或协调界面失效时停止后续，不强制打断 COM 调用，不撤销前序改变。

### 12.2 失败定位

预演显示共同组件、属性目标和名称目标。

与 OP 有关的失败通过 id 定位；涉及组合冲突时应明确关联的 OP。

报告应尽可能包括：

- 工作簿路径；
- OP id 和类型；
- 修改前组件名称及 kind；
- 失败阶段；
- 失败原因；
- 已经发生的实际改变；
- 后续是否停止；
- 副本及资源归还状态。

工作簿级、备份级或连接级失败可能不属于单一 OP，不应伪造一个 OP id。

### 12.3 不夸大结果

必须区分：

- 预演通过与实际执行成功；
- 实际修改成功与程序保存成功；
- 代码回读一致与代码编译、业务验证；
- 副本生成与副本独立验收；
- 用户取消与真实清理失败；
- 修改停止与完全没有发生改变。

结果保存失败不重新执行 Excel 操作。

普通修改失败不会隐式启动整本恢复。

---

## 13. 独立整本恢复备份

本节说明页面“恢复备份”的独立流程，不定义包内 OP。不得向 ZIPATCH_EXCEL_V1 添加 restore、rollback 或其他恢复字段。

### 13.1 目标与来源

扫描已打开工作簿，选择目标，再从目标所在文件夹选择来源。

选择来源后，选择：

- 磁盘版本；
- 内存版本；
- 取消。

没有自动认证备份归属。最终确认必须人工核对目标和来源。

### 13.2 磁盘版本

使用来源最近保存的文件内容，不包含未保存修改。

不要求来源工作簿关闭。

### 13.3 内存版本

使用已打开来源的当前最新内容，通过 SaveCopyAs 取得独立临时材料。

不保存来源原文件。

正在输入的单元格须先确认输入，再准备内存版本。

材料取得后固定版本，不因来源随后编辑而替换材料。

### 13.4 准备阶段

准备失败可重试、返回版本选择或取消，保持当前目标和来源。

准备重试不授权重试正式目标关闭、替换及重开。

### 13.5 正式恢复

一次确认后，保存：

`原名_恢复前_YYYYMMDDHHMMSS.原扩展名`

正式流程：

准备来源的独立替换成果 → 关闭目标不保存 → 确认已关闭 → 替换原路径 → 不更新链接、禁用 VBA 宏和事件重开 → 恢复临时设置。

来源备份与恢复前副本都保留。

正式目标保护、关闭、替换及重开只执行一次；失败不整段重试，不自动换来源，不自动回滚。

### 13.6 条件与风险

- 目标只有一个窗口；
- 来源与目标扩展名一致；
- 来源和目标满足独立普通文件要求；
- 不支持共享硬链接、特殊密码流程或 Excel 4.0 宏样本；
- VBA 宏安全设置不禁用 Excel 4.0 宏；
- 不保证重开绝无提示、计算或连接行为。

失败分别报告关闭、替换和重开状态。

替换成功而重开失败时，磁盘已经改变，不能报告为“原文件未修改”。

---

## 14. AI 输出前自检

输出实际包前，逐项检查：

| 检查项 | 要求 |
| --- | --- |
| 协议选择 | 使用 ZIPATCH_EXCEL_V1，不混入 ZIPATCH_V3 |
| 输出载体 | 完整包放在一个 text 代码块，围栏长度足够 |
| 包头与包尾 | 完整、独占一行，载荷内无包外说明 |
| 工作簿数量 | 一个 WORKBOOK、一个当前已打开工作簿 |
| 工作簿路径 | 真实完整绝对路径，不加外层引号，不用导出 TXT 路径 |
| boundary | 合法、统一、至少 32 字符，AI 生成时含 14 位时间码 |
| boundary 冲突 | 任一正文中都不作为独立一行出现 |
| OP 边界 | 每个 OP 有开始和 END_OP |
| OP id | 非空、唯一、字符合法 |
| OP 头 | 只有当前 OP 允许的参数 |
| kind | 使用真实类型对应的文本枚举 |
| 原文块 | 必需块齐全，不重复、不添加未知块 |
| COMPONENT | 修改前真实组件名，不是路径或改名后名称 |
| document 定位 | 工作表使用 CodeName，工作簿模块使用真实名称 |
| 空值 | 仅允许的 CODE、NEW 使用空正文 |
| 代码完整性 | 无省略、占位或无意删除的未修改部分 |
| 原文真实性 | OLD、锚点和需保留代码来自真实基线 |
| count | 规范正整数，非重叠命中数准确 |
| 锚点 | 起点全文唯一，后置终点唯一 |
| 区间含义 | replace_between 的新区间显式写回需保留锚点 |
| 内容互斥 | 同组件局部替换旧位置不重叠 |
| 全文替换 | 不重复，不与局部替换混用 |
| 新增与删除 | 不与同组件其他 OP 混用，不新增或删除 document |
| 名称目标 | 合法、无冲突，不依赖名称交换或释放 |
| 组合定位 | 不依赖前序 OP 的中间代码或新名称 |
| 窗体属性 | 严格非空 JSON、白名单字段、正确原生类型 |
| 属性重复 | 同窗体每个属性只设置一次 |
| 工作表标签 | rename_sheet 单独成包，只对应普通工作表 |
| 操作权限 | 不含解保护、宏运行、任意 COM 或未开放能力 |
| 删除授权 | 仅在明确要求时删除组件 |
| 备份 | 不在包内指定备份路径，不承诺自动回滚 |
| 结果说明 | 区分内存修改、保存、编译和业务验证 |
| 实测状态 | 不把静态检查或示例当成真实环境验证 |

不能确认关键项时，不输出“可直接执行”的猜测包。

---

## 15. 完整修改包示例

### 15.1 假设基线

以下示例仅适用于这些明确假设：

- `E:\测试\业务副本.xlsm` 已打开并满足执行条件；
- 标准模块 `ValidationModule` 已存在；
- 其中 OLD 原文非重叠命中恰好一次；
- `TextHelper` 不存在，名称无冲突；
- `EntryForm` 是已存在且可访问的 UserForm；
- Caption 只在本包设置一次；
- 不涉及工作表标签改名。

这些假设不是对用户文件的事实判断。实际包必须使用真实资料重新生成。

### 15.2 示例载荷

````text
<<ZIPATCH_EXCEL_V1 boundary="ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2">>
---WORKBOOK
E:\测试\业务副本.xlsm
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---OP add_component id="op001_add_text_helper" kind="standard"
---COMPONENT
TextHelper
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---CODE
Option Explicit

Public Function HasText(ByVal value As String) As Boolean
    HasText = (Len(Trim$(value)) > 0)
End Function
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---END_OP
---OP replace_exact id="op002_fix_empty_check" kind="standard" count="1"
---COMPONENT
ValidationModule
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---OLD
    IsValid = (Len(value) > 0)
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---NEW
    IsValid = (Len(Trim$(value)) > 0)
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---END_OP
---OP set_form_properties id="op003_update_form_caption" kind="userform"
---COMPONENT
EntryForm
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---PROPERTIES
{"Caption":"录入窗口"}
ZIPATCH_BOUNDARY_EXAMPLE_20261213195900_M7R4K9Q2
---END_OP
<</ZIPATCH_EXCEL_V1>>
````

### 15.3 工作表标签改名独立示例

假设 `SheetOrders` 是普通工作表的真实 CodeName，且新标签合法、无冲突：

````text
<<ZIPATCH_EXCEL_V1 boundary="ZIPATCH_BOUNDARY_SHEET_20261213195900_R8M4Q7K2">>
---WORKBOOK
E:\测试\业务副本.xlsm
ZIPATCH_BOUNDARY_SHEET_20261213195900_R8M4Q7K2
---OP rename_sheet id="op001_rename_orders_sheet" kind="document"
---COMPONENT
SheetOrders
ZIPATCH_BOUNDARY_SHEET_20261213195900_R8M4Q7K2
---NEW_NAME
订单明细
ZIPATCH_BOUNDARY_SHEET_20261213195900_R8M4Q7K2
---END_OP
<</ZIPATCH_EXCEL_V1>>
````

---

## 16. 典型错误与修正方向

| 错误做法 | 正确方向 |
| --- | --- |
| 使用 PATH 指定模块 | 使用 COMPONENT 指定修改前组件名 |
| 将工作簿路径写成相对路径 | 使用已打开工作簿的真实完整绝对路径 |
| 用工作表标签定位 document | 使用真实 CodeName |
| 假定工作簿模块叫 ThisWorkbook | 读取真实组件名称 |
| 用 CONTENT 承载组件代码 | 使用当前 OP 定义的 CODE 或 NEW |
| 新增组件添加 if_exists | 不使用该参数，预先确认名称不存在 |
| 新增 UserForm 后再设置属性 | 在 add_component 中携带允许的 PROPERTIES |
| 全文替换只写修改的函数 | 提供最终完整组件代码，或改用安全局部替换 |
| 用常见 End Sub 猜测替换终点 | 使用满足后置唯一条件的真实锚点 |
| 按前序替换结果定位后续 OP | 全部基于同一修改前代码独立定位 |
| 将代码清空等同删除 UserForm | 清空仅改变代码；删除须明确使用 delete_component |
| 工作表标签改名与代码修改混包 | 单独生成仅包含 rename_sheet 的包 |
| 改名后假定所有引用已修正 | 明确核对引用，不承诺自动重构 |
| 属性使用字符串数字或布尔字符串 | 使用真实 JSON 数字和布尔值 |
| 修改失败后立即重放整包 | 先核对实际改变，重新取得基线 |
| 将副本生成成功称为已独立验收 | 如实区分生成与独立验收 |
| 将回读一致称为已编译、已保存 | 分别说明实际完成的验证和保存状态 |

---

## 17. 协议维护与交付验收

本文是协议说明，不赋予执行器新能力。

从 Markdown 更新，只改变协议页面的说明，不改变解析、预演或执行能力。

维护 Markdown 与源码内置正文时，应保持内容一致；不得一份宣称支持新功能，另一份仍描述旧契约。

协议修订验收应检查：

1. 操作和字段与现有实现一致；
2. 示例符合真实类型及组合限制；
3. 不把生成建议冒充解析器已经实施的校验；
4. 不把接口能力冒充 Office 实测结果；
5. 普通修改与独立恢复边界明确；
6. 文档中没有占位业务代码被误当作实际交付；
7. 页面能显示完整正文；
8. 需要更新 EXE 内置正文时，确已更新源码并重新构建。

最终目标是：AI 能根据真实资料生成完整、明确、可定位的 Excel 修改包，而不是生成看似详细、实际依赖猜测或未实现能力的指令。
