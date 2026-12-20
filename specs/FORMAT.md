# SpecFlow v1 数据格式

本文件定义逻辑模型。仓库里用 Markdown 和 JSON 维护它，应用通过 JSON 传递它。文件名、Markdown 表格、离线记录模板和打包脚本都是应用上线前的编写方式，Web 编辑器不必解析 Markdown 表格。

## 一份完整的输入

以本地记账软件「随手记账」为例。用户想知道三月收支相抵后结余多少，也想从当月账单里找到一笔午餐支出。两份任务共用同一组虚构流水。

| 任务 | 用户关心的问题 | 验收重点 |
| --- | --- | --- |
| LED-001 月度收支汇总 | 三月收入 5000 元，支出 27.50 元，结余是否为 4972.50 元？ | 按记账日期归月，金额按分计算，用户核对结果 |
| LED-002 账单查询页 | 在三月搜「午餐」，会不会混入四月的午餐？ | 只筛选当月明细，查看详情再返回时保留查询 |

### LED-001 月度收支汇总

这是 SF-002 至 SF-006 共用的最小样例。可从空目录开发，输入已包含在规格中，无需数据库、网络或已有代码。下表便于人工核算，执行时以 JSON 内的流水为准。

| 记账日期 | 备注 | 收入（元） | 支出（元） | 计入三月 |
| --- | --- | ---: | ---: | --- |
| 2026-02-28 | 早餐 | | 8.00 | 否 |
| 2026-03-01 | 工资 | 5000.00 | | 是 |
| 2026-03-06 | 午餐 | | 23.50 | 是 |
| 2026-03-31 | 地铁 | | 4.00 | 是 |
| 2026-04-01 | 午餐 | | 18.00 | 否 |

```json
{
  "format": "specflow.context/v1",
  "project": {
    "id": "ledger",
    "name": "随手记账",
    "context": "开发单人本地记账软件，按月核对收支和查询账单。",
    "rules": [{"id":"P-01","level":"MUST","text":"金额以人民币整数分存储和计算，展示时换算为元并保留两位小数。"}],
    "references": []
  },
  "spec": {
    "id": "LED-001",
    "version": 1,
    "title": "月度收支汇总",
    "prerequisites": [],
    "sections": [
      {"id":"overview","title":"概述","markdown":"按记账日期汇总指定自然月的收入、支出和结余。"},
      {"id":"design","title":"设计","markdown":"用 Python 3 标准库实现 summarize(entries, month)。month 为 YYYY-MM，每笔为 (记账日期, 方向, 金额分, 备注)，日期为 YYYY-MM-DD，金额为正整数。返回 (收入分, 支出分, 结余分)。仅处理合法输入。"},
      {"id":"fixtures","title":"测试流水","markdown":"2026-02-28 OUT 800 早餐\n2026-03-01 IN 500000 工资\n2026-03-06 OUT 2350 午餐\n2026-03-31 OUT 400 地铁\n2026-04-01 OUT 1800 午餐"},
      {"id":"deliverables","title":"交付物","markdown":"summary.py 包含汇总函数和可直接运行的自测。提交源码副本、测试结果和三月收支摘要。"}
    ],
    "rules": [],
    "requirements": [
      {"id":"REQ-01","priority":"MUST","text":"仅累计当月 IN 收入和 OUT 支出，结余为收入减支出。无流水时三项均为零。"},
      {"id":"REQ-02","priority":"MUST","text":"向用户展示三月收入、支出、结余及计入的流水，请用户核对。"}
    ],
    "acceptanceCriteria": [
      {"id":"AC-01","requirementIds":["REQ-01"],"method":"TEST","text":"对同一组测试流水运行自测，2026-03 返回 (500000, 2750, 497250)，2026-04 返回 (0, 1800, -1800)，2026-05 返回 (0, 0, 0)。"},
      {"id":"AC-02","requirementIds":["REQ-02"],"method":"MANUAL","text":"用户确认三月仅含工资、午餐和地铁，收入 5000.00 元、支出 27.50 元、结余 4972.50 元。"}
    ],
    "flow": {"steps":[
      {"id":"S-01","type":"EXECUTION","title":"实现汇总","dependsOn":[],"instructions":"实现汇总函数，运行自测并记录三个自然月的实际结果。","deliverables":"summary.py","requirementIds":["REQ-01"],"acceptanceIds":["AC-01"],"rules":[]},
      {"id":"S-02","type":"APPROVAL","title":"用户确认","dependsOn":["S-01"],"instructions":"引用上一步的源码副本，附三月明细和收支摘要，请用户确认。","deliverables":"三月对账单","requirementIds":["REQ-02"],"acceptanceIds":["AC-02"],"rules":[]}
    ]}
  }
}
```

### LED-002 账单查询页

在同一项目新建第二份草稿，前置任务填 `LED-001`。概述写「做一个按备注搜索、可查看详情的账单查询页」。将上面的五笔流水复制到本任务的「测试流水」区块。前置引用只标明依赖，不会自动附带前置任务的上下文。[界面设计](UI.md#led-002-账单查询页与详情)给出线框和交互。将两张线框和交互说明保存到本任务的「UI 设计」区块。

| 步骤 | 需求 | 验收标准 |
| --- | --- | --- |
| S-01 开发查询页（EXECUTION） | REQ-01 在选定月份按备注搜索，月度汇总始终覆盖整月 | AC-01（TEST）选 2026-03 搜「午餐」，只显示 3 月 6 日支出 23.50 元，整月支出仍为 27.50 元。搜「早餐」显示空状态，清空后恢复三笔 |
| S-02 核对详情（VALIDATION） | REQ-02 从结果查看日期、方向、金额和备注，返回时保留月份和关键词 | AC-02（INSPECT）打开午餐详情，核对四个字段，再返回列表，仍选中三月、关键词为「午餐」且只有一条结果 |

S-01 交付账单列表、详情页和可复跑的交互测试，S-02 依赖 S-01 并交付走查记录。先发布 LED-001，再发布 LED-002。两份规格的需求、验收和步骤 ID 各自独立。

## 对象和稳定标识

- Project 包含 id、name、context（Markdown 字符串）、rules、references 和可选的 databaseDesign。每份参考资料是 `{name,content}`，内容按文本原样保存。架构可以写在 context 或任务区块内。引用文件路径不会触发读取。
- Spec ID 在项目内唯一。version 是从 1 递增的整数，只在发布时分配。prerequisites 是同项目其他 Spec ID 的有序列表，供执行者核对前置能力，首版不自动启动或调度其他 Spec。不得引用自身、缺失的 Spec、重复引用或形成环。草稿可暂存未解决的引用。审查与发布以本次候选版和同项目其他任务的最新已发布版组成依赖图，前置须先发布。导入时对包内完整定义校验，导入后仍按前置顺序发布。
- 区块 ID、需求 ID、验收 ID、步骤 ID 在各自集合内唯一且稳定。规则 ID 在所属层内唯一，显示时带来源。各类 ID 用 1 至 64 个英文字母、数字、短横线或下划线，首字符为字母或数字。引用大小写敏感。调整顺序不重新编号。对外展示可用 SF-001/AC-01 消除歧义。
- sections 按数组顺序展示。overview 和 deliverables 是发布必需的非空区块，其他区块按任务增删。需求的 priority 取 MUST、SHOULD、COULD，仅决定优先顺序。所有列入发布版本的需求都应覆盖，移出范围请在草稿中明确处理。
- 规则 level 取 MUST、ASK、PREFER。项目、任务、步骤规则分别保留，按范围从大到小一起阅读。首版以项目作为最高层。跨项目的个人规则留待后续。
- 每条验收项至少关联一条需求。每条需求至少有一条验收项。每项恰好归属一个步骤，保证执行时知道何时提交证据。步骤的 requirementIds 是其所验收需求的并集，按首次出现排序。
- 每步必须有标题、指令、预期产物和至少一项验收。首步 dependsOn 为 []，后续为仅含直接前一步 ID 的数组。EXECUTION 产出工作成果，VALIDATION 检查已有成果，两者只可使用 TEST 或 INSPECT。APPROVAL 只允许 MANUAL。执行者提交待审产物，由用户决定通过或退回。
- 规则、需求、验收项的 text 必须有实际内容。未填写的集合用 []，不用 null。ID、引用、枚举、必需项和顺序关系都由服务端校验。文本矛盾由用户和 Agent 评估，结构检查不承诺理解自然语言。

## 任务的 UI 设计文档

一份 Spec 可有零或一份 UI 设计。复用 `spec.sections` 中 ID 为 `ui-design` 的区块，默认标题「UI 设计」，`markdown` 保存用户可编辑的全文。首次生成时排在概述后，后续按保存顺序显示。区块存在表示已有设计。缺少区块既可能是普通任务，也可能是用户明确关闭了自动生成。草稿编辑偏好 uiAutoDisabled 由接口在定义外保存，不进入发布、Run 或 Bundle。按 ID 定位，改标题不改变身份。

正文遵循 [UI 文档标准](UI.md)，主要页面的文字线框使用标为 `text` 的 Markdown 围栏代码块。保留缩进、空格、换行和代码围栏。生成建议和差异预览不单独写入定义，保存时只写用户当前选用的内容。草稿修订、发布快照、Run 上下文和 Bundle 沿用现有区块规则，无需额外文件或数据库表。

编辑器新建任务默认允许自动判断。明确关闭后 uiAutoDisabled 为 true，确认移除区块后与正文一次保存，跨刷新和编辑保持关闭。手动启用清除此偏好。已有设计时不得同时禁用。导入无区块的任务默认关闭自动生成，用户可手动启用。离线编写涉及界面的 SF 任务也应提供独立设计。

仓库的 `UI.md` 是 SpecFlow 项目共享资料。单个用户任务的设计跟随该任务，不能用项目资料替换。导入已有区块时保留原文，缺少区块时也不自动补写。

## 项目的数据库设计文档

一个项目首版支持零或一份设计。上面的汇总函数只用内存中的流水。需要保存账单时，可在 Project 对象中加入如下字段，供两份任务共享。

```json
{
  "databaseDesign": {
    "title": "记账流水表设计",
    "engine": "H2 2.x",
    "markdown": "# 记账流水\n\n## ledger_entry\n\n每行记录一笔收支。\n\n| 字段 | 定义 | 用途 |\n| --- | --- | --- |\n| id | BIGINT PRIMARY KEY | 流水 ID |\n| entry_date | DATE NOT NULL | 记账日期 |\n| direction | VARCHAR(3) NOT NULL CHECK (direction IN ('IN','OUT')) | 收入或支出 |\n| amount_fen | BIGINT NOT NULL CHECK (amount_fen > 0) | 金额（分） |\n| note | VARCHAR NOT NULL | 备注 |\n"
  }
}
```

存在时三项必须均为非空白字符串。title 是文档标题，engine 是目标项目的数据库及可选版本，markdown 保存全文。建议含表及职责、字段与类型、空值与默认值、主外键、唯一约束、索引、关系图、迁移和验证方式。允许 SQL、Mermaid 代码块，不要求执行或渲染代码。首版按文档管理，暂不解析为逐字段对象。

无文档的 Context 与 Bundle 省略该字段，导入也接受 null 并按缺省处理。对已有对象更新的缺省与移除语义见 CONTRACT.md。预览、发布、历史 Run 和迁移包携带完整内容，不能只给路径或实时链接。文档变化属于项目变化，发布前需要重新审查。数据库文档、ADR 等项目资料也是导出一致性比较的对象。

## 运行期数据与定义的边界

Spec 只描述任务和步骤。用户提交时另选本地工作区、所需能力和执行策略，与版本一起固定在 Run 上。发布不会启动 Agent，导入不会自动排队。项目、Bundle 和已冻结 Context 都不能包含实际 Agent 注册信息、绝对路径配置、租约令牌、执行日志、检查点或用户审批。AGENT.md 的协议与示例作为设计资料随 SpecFlow 项目导出。已发布版本的读取地址不能代替有效租约。

## 仓库文件与产品字段的映射

| 仓库来源 | 生成的字段 |
| --- | --- |
| project.json 中的 project，加上 PROJECT.md | project 的基本字段、规则和 context |
| DATABASE.md | project.databaseDesign，标题为 SpecFlow 数据库表设计，engine 为 H2 2.x，markdown 为完整原文 |
| FORMAT.md、CONTRACT.md、AGENT.md、UI.md、adr/README.md、adr/TEMPLATE.md、各编号 ADR | 按表列顺序内嵌到 project.references，编号文件按编号递增。name 保留相对路径，content 为原文 |
| project.json 的 specs 数组 | 执行顺序、ID、基线版本、前置任务 |
| SF-xxx.md 的一级标题 | `# ID 标题`，标题部分写入 spec.title |
| 概述、可选的 UI 设计、背景、目标、非目标、设计、交付物、参考资料 | sections，ID 依次为 overview、ui-design、background、goals、non-goals、design、deliverables、references |
| 规则表 | rules，列为 id、level、text |
| 需求表 | requirements，列为 id、priority、text |
| 验收标准表 | acceptanceCriteria，列为 id、requirementIds、method、text |
| Flow 表 | flow.steps，列为 id、type、title、acceptanceIds、instructions、deliverables。根据顺序和验收引用生成 dependsOn 与 requirementIds。仓库基线没有额外的步骤规则，rules 为 [] |

仓库中每份任务使用同一组必需二级标题。「UI 设计」可选，存在时放在概述后并提供至少一段非空 text 线框。反引号或波浪号围栏内的二级标题按正文保留。表格每行一条记录，多 ID 用英文逗号分隔，单元格内不用竖线或换行。长说明写进设计区块。表内 ID 不依赖行号。产品允许自定义区块和步骤规则，离线源文件只使用其子集。

project.json 仅允许 project 与 specs。project 仅允许 id、name、rules，规则仅允许 id、level、text。每个任务索引项仅允许 id、version、prerequisites。未知字段报出位置并拒绝打包。正文和资料仍须人工核对，不得夹带本机运行信息。

## 两种交付格式

- `specflow.context/v1` 只含 format、project 和一份 spec。离线的 `context` 命令与已发布版本的上下文 API 使用同一数据结构。revision、执行日志、令牌、机器路径配置和草稿状态均不混入上下文。
- `specflow.bundle/v1` 含 format、一个 project 和 specs 数组。每个元素是上例中 spec 对象的同型数据，包含其版本。一个包只能表示同一份项目快照下的一组规格。单份示例可通过将 spec 放入单元素 specs 数组并更换 format 构造。
- 包只包含可移植定义。导入目标为新项目时保留 ID、定义内部顺序、内容和直接来源版本号，建立未发布草稿。由用户在目标项目发布并获得本地版本号。禁止用导入伪造已通过的 Run 或审批。
- 仅最外层 specs 规范化排序。无前置任务层级为 0，其他任务为所有直接前置最大层级加一。按层级升序，同层按大小写敏感的 ASCII ID 升序。导入接受任意排列，校验整图后统一排序。导出和比对采用同一规则。
- 完整性比对使用 JSON 值和定义内部数组顺序，忽略对象属性顺序、格式化缩进。跨项目重新发布时可忽略本地重新分配的版本号，需保留直接来源。例，源 v7 导入 A 后 sourceVersion 为 7，A 本地发布 v1 再导入 B，B 的 sourceVersion 为 1。文本内部空白和换行有意义。
