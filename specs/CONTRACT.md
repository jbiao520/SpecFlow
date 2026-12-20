# 本地 REST 契约与执行状态

这是目标行为。各组接口在对应 Spec 中实现。前置阶段只实现自己负责的部分。对象字段见 FORMAT.md。

## 通用约定

- 路径简写 `P = /api/projects/{projectId}`、`S = P/specs/{specId}`、`R = /api/runs/{runId}`、`T = R/steps/{stepId}`。ID 按路径段编码。读取返回 200，首次创建资源返回 201，其他写入返回 200。集合使用 `{"items":[...]}`。时间采用 UTC ISO 8601。
- 单对象直接返回 JSON。错误为 `{"code":"REVISION_CONFLICT","message":"数据已更新，请核对最新内容。","issues":[]}`。字段问题含 path、code、message，path 采用 JSON Pointer。400 表示无法解析，404 表示目标不存在，409 表示 ID、修订号或状态冲突，422 表示内容无效。失败不产生部分写入。
- 可变资源的 revision 从 1 开始，成功写入后递增。更新时携带上次读取的整数 revision，过期拒绝。写操作提交和推进状态在同一事务内完成。遇到网络中断先重新读取，不盲目重复提交。
- 默认只在回环地址提供服务。浏览器使用同源代理，对外部 Origin 的写请求返回 403，写入要求 application/json。命令行客户端可以不发送 Origin。首版信任本机操作者，用户操作与 Agent 操作按契约分工，不提供身份隔离。需要远程访问或不可信执行器时先重新设计授权。

## SF-001 · 项目

| 方法与路径 | 输入与返回 |
| --- | --- |
| GET /api/health | 返回 `{"status":"UP"}`，仅在持久层就绪后可用 |
| POST /api/projects | 提交完整 Project，返回项目字段和 revision |
| GET /api/projects | 返回项目摘要列表，至少含 id、name、revision |
| GET P | 返回项目字段和 revision |
| PUT P | 完整 Project 加 revision，ID 不可改。返回更新后的项目和 revision |

### 项目中的数据库设计

POST 与 PUT 直接使用 Project.databaseDesign。创建时缺省或 null 代表无文档。更新时为兼容旧客户端，缺省表示保留原文，显式 null 表示用户确认移除，非空对象整体替换。三字段按 FORMAT.md 校验，非法时返回 422 并定位如 /databaseDesign/markdown。写入与项目 revision 更新同事务完成，过期写入不能覆盖或删除。GET P 返回完整设计，无文档则省略，列表不返回正文。

项目设计和 ADR 资料随 S/review、S/context、R/context 与 Bundle 原样传递。审查后项目设计若有变化，发布必须返回 409。导入预览应显示文档标题和数据库类型，对非法字段报错且无写入。所有入口只处理文本，不执行其中的 SQL，也不连接文档所描述的数据库。

## SF-002 · 草稿与 Flow

草稿定义 DraftSpec 等于 FORMAT.md 中不带 version 的 Spec。草稿允许空正文、未覆盖的需求和缺少步骤。此时要能保存并继续编辑。必须保证 JSON 结构、枚举、ID 唯一性、项目归属和非空标题。断开的引用在编辑界面标红，发布前必须修复。

| 方法与路径 | 输入与返回 |
| --- | --- |
| POST P/specs | 接收 `{draft,uiAutoDisabled?}`，返回 `{draft,revision,latestVersion,uiAutoDisabled}`，未发布时 latestVersion 为 null |
| GET P/specs | 列出 id、title、revision、latestVersion 和可选 sourceVersion |
| GET S/draft | 返回草稿、revision、latestVersion、uiAutoDisabled。由 SF-006 导入时另含 sourceVersion，记录包内版本号，不属于草稿正文 |
| PUT S/draft | 接收 `{draft,revision,uiAutoDisabled?}`，返回更新后的草稿响应。一次保存包括所有区块、规则和 Flow |

每次调整步骤顺序都要按列表重建直接依赖。稳定 ID 与验收绑定随步骤一起移动。编辑已发布的任务也只更新草稿。

uiAutoDisabled 是独立布尔偏好。新建默认 false，更新缺省保留，导入无 UI 区块时设为 true。禁用与已有 UI 区块同时出现返回 422。偏好、区块和修订号同事务写入，冲突时两者都不变。

## SF-003 · 发布与 AI 上下文

| 方法与路径 | 输入与返回 |
| --- | --- |
| GET S/review | 返回 `{revision,projectRevision,issues,preview}`。preview 是合成的候选 Context，使用下一个版本号。有问题时仍允许预览并标记不可发布 |
| POST S/versions | 提交 `{revision,projectRevision}`，锁定并复核两个修订号、前置引用与全部发布条件。返回 `{version,revision,projectRevision}`，推进任务 revision，使重复请求失效 |
| GET S/versions | 按版本倒序返回 version、publishedAt 和来源 revision |
| GET S/context?version=1 | 返回原样冻结的 Context。省略 version 则取最新已发布版本。没有目标版本返回 404，绝不回退到草稿 |

除 FORMAT.md 的结构规则外，还必须检查跨项目引用、缺失目标、空 Flow、重复绑定或未覆盖验收项。服务端发布时重新检查，不能通过直接请求绕过。发布后修改项目共享规则、草稿或资料，都不改变已有快照。预览后若本任务或共享项目被修改，应重新审查。

审查和发布都按 FORMAT.md 组图，仅候选任务用拟发布内容，其他节点用最新发布版。缺目标、前置未发布或成环均阻塞，定位到 prerequisites，分别用 MISSING_SPEC、UNPUBLISHED_PREREQUISITE、DEPENDENCY_CYCLE。发布事务先锁项目、再锁任务并重读整图，直到版本写入后才释放。本任务草稿或项目修订失效返回 409，修订匹配但最新图非法返回 422。其他草稿的修改不改变图。

## SF-004 · 持久化队列与外部 Agent

一个 Run 绑定已发布版本与一个本地 workspaceId。Run 当前步骤就是一个可领取的工作单元，taskId 等于 runId。无需复制一份可独立推进的任务状态。用户明确提交一次，之后的领取、重新入队和恢复均沿用同一 Run。发布、导入、预览和 GET 不会入队。示例、Agent 行为和工作区约束见 [AGENT.md](AGENT.md)。

### 从提交到恢复

```mermaid
stateDiagram-v2
    [*] --> QUEUED: 用户提交
    QUEUED --> CLAIMED: 匹配并领取
    CLAIMED --> RUNNING: 核对工作区后开始
    CLAIMED --> RECOVERY_PENDING: 开始前失联且可恢复
    RUNNING --> RECOVERY_PENDING: 失联且可恢复
    RECOVERY_PENDING --> CLAIMED: 重新领取
    RUNNING --> QUEUED: 下一步或自动修复
    RUNNING --> WAITING_INPUT: 提问
    WAITING_INPUT --> QUEUED: 用户回答
    RUNNING --> WAITING_APPROVAL: 送审
    WAITING_APPROVAL --> QUEUED: 退回或还有后续步骤
    WAITING_APPROVAL --> COMPLETED: 批准末步
    RUNNING --> COMPLETED: 末步全部通过
    RUNNING --> PAUSED: 用户暂停或现场不明
    PAUSED --> QUEUED: 确认停写后用户恢复
    WAITING_INPUT --> CANCELLED: 用户取消
    WAITING_APPROVAL --> CANCELLED: 用户取消
    RUNNING --> CANCELLED: 用户取消
    CANCELLED --> [*]
    RUNNING --> FAILED: 预算耗尽
    FAILED --> QUEUED: 用户重试
    COMPLETED --> [*]
```

图中展示主要路径，领取后主动释放、暂停和到期等边界以下方操作表为准。只有 CLAIMED 与 RUNNING 持有租约。COMPLETED 与 CANCELLED 是终态。QUEUED 和 RECOVERY_PENDING 可领取。

### 项目配置、注册与提交

| 方法与路径 | 输入与返回 |
| --- | --- |
| POST P/workspaces | 用户登记全局唯一的逻辑工作区 `{workspaceId,name}`。只支持 LOCAL，绑定项目后不可换绑。绝对路径只放在 Agent 本机配置 |
| GET P/workspaces | 返回可选工作区的 workspaceId、name、类型、当前占用 Run、stopState，待停写确认时另含对应 generation |
| POST /api/agents/register | 每个进程实例用新的 agentId 注册 `{agentId,capabilities,workspaceIds,bindings,maxConcurrentTasks}`。相同内容重放只刷新在线时间。bindings 为每个所列工作区唯一的 {workspaceId,bindingId}，bindingId 为本机登记生成的 UUID。校验工作区存在与容量为正整数，首次在工作区行锁内固定绑定，后续不匹配返回 409 WORKSPACE_MISMATCH，整次注册回滚。返回心跳间隔和撤权检测间隔 |
| POST /api/agents/{agentId}/heartbeat | 空对象。刷新 lastSeenAt，不延长任何任务租约。GET /api/agents 返回 agentId、capabilities、workspaceIds、maxConcurrentTasks、在线状态、当前租约数量和最近在线时间 |
| GET /api/run-policy | 返回当前完整默认 policy。页面回显并提交确认过的四项值。直接调用者仍可省略或部分覆盖 |
| POST P/workspaces/{workspaceId}/confirm-stop | 已注册且绑定一致的参考进程提交 {agentId,runId,generation}。仅按下文规则解除已撤权代次的工作区保留，返回 {runId,generation,stopState} |
| POST S/runs | 用户提交 `{version,workspaceId,requestId,requiredCapabilities?,policy?}`，指定已发布版本与本项目工作区。requestId 为 1 至 128 字符的非空白字符串。创建 QUEUED 的 Run，固定第一步、所需能力和完整策略 |
| GET S/runs | 返回该任务的 Run 摘要，含 id、version、workspaceId、status、stepId、当前执行者、passedSteps、totalSteps、updatedAt |
| GET R | 返回 id、projectId、specId、version、workspaceId、requiredCapabilities、policy、revision、status、stepId、generation、执行者、租约到期时间、恢复与修复计数、阻塞原因、stopState、queueReason、passedSteps、totalSteps、currentResults、attempts、questions、decisions、events、updatedAt。保留所有失败、答案、证据、产物与检查点摘要 |
| GET R/context | 返回绑定的完整 Context，不读当前草稿或最新版本 |
| GET R/next | 仅诊断。返回 `{revision,status,step,reason}`，终态 step 为 null。没有领取或续租效果 |

同项目、任务和 requestId 重放相同输入返回已有 Run，不同输入返回 409。比较原请求的规范化内容，不因服务默认值变化而重新入队。能力集合按去重后的标识符匹配，省略取空。policy 允许覆盖服务默认值，见 AGENT.md。工作区不匹配或策略非法返回 422。无人在线仍可提交。workspaceId、agentId、claimId 和 commandId 遵循 FORMAT.md 的 ID 字符与长度约束。提交、注册和工作区登记为各自独立的创建操作，按上表字段提交。

### 原子领取与续租

1. 空闲 Agent 发送 POST /api/tasks/claim，正文 `{agentId,claimId}`。每次新请求生成唯一 claimId 和随机高熵令牌，令牌只在 X-Lease-Token 请求头传递。服务仅保存摘要。响应丢失用完全相同的请求重试，仍有效则返回原租约和最新状态，已失效或身份不符返回 409。一次只发一个在途领取请求。未知 agentId 返回 404。已注册但无匹配工作返回 204，无租约，下一轮换新 claimId。
2. 启动时、周期扫描和领取前回收已到期租约。只选 QUEUED、RECOVERY_PENDING，按 queuedAt、runId 先后。过滤离线、能力不足、工作区不符、已达容量和工作区被占用（含待停写确认）的候选。事务内串行核对容量、工作区、Run 当前状态，创建独占租约、递增该 Run 的 generation、置 CLAIMED 并记事件。多个请求不能领取同一 Run 或同一工作区。
3. 成功返回 `{taskId,runId,projectId,specId,version,workspaceId,stepId,status,revision,generation,leaseExpiresAt,mode,reason,checkpointId,policy}`。mode 为 FRESH、RESUME、RECOVERY 或 REPAIR。领取只取得处理权，尚未开始修改工作区。
4. 后续持租约的 Agent 写请求都带 agentId、generation 和 X-Lease-Token。事务内比较当前持有人、代次、令牌、步骤、状态和服务端时间。达到 expiresAt 即失效，即使尚未扫描。过期、撤销、错误持有人统一 409 LEASE_LOST，不能复活租约、修改历史或推进。令牌及摘要不得进入响应、日志、快照或交付物。
5. POST /api/tasks/{taskId}/renew 在 CLAIMED 或 RUNNING 时续到服务端当前时间加租期，只返回新到期时间。续租和进程心跳只更新存活字段，不推进业务 revision，不写业务事件。心跳成功不能代替续租。

### 撤权与本机停写

- stopState 从对应租约派生，NONE 表示无需等待，PENDING 表示已撤权但本机尚未确认停写，CONFIRMED 表示该代次停写已确认。用户暂停、取消或超时回收 RUNNING 时，服务立即拒绝旧租约请求并结束尝试，同时保留工作区为 PENDING。CLAIMED 尚未允许写入，无需等待。正常交接、送审、提问与错误释放前客户端先停写并确认子进程退出。
- PENDING 时不得分配该工作区的任何 Run，原 Run 也不能 resume 或 retry（409 STOP_PENDING）。服务重启不得清除此保护。客户端存活与停写判断分离。即使预算耗尽或 Run 已取消，也要完成停写确认。
- 本机进程按 AGENT.md 复核绑定并取得同一独占锁，确认无旧写入者，在持锁期间调用 confirm-stop。它是独立的工作区操作，不使用旧租约，不创建尝试，不改变 Run 的状态、证据或 revision。事务按工作区、Run、租约锁序核实注册绑定和匹配的已关闭代次。首次确认记录确认者和时间、释放保留，原代次重复确认只返回原结果。Run 读取最新代次的 stopState，无租约历史为 NONE，工作区读取当前保留的状态，未占用时为 NONE。错配或尚未撤权返回 409，绝不能解除新代次的占用。无法证明已停写时继续阻塞并显示核对目录、锁和进程的提示。

### 提交、交接与用户操作

下表均为 POST，成功返回更新后的 Run，检查点写入另返回 checkpointId 和 sequence。除注册、心跳、创建、领取、续租外，所有 Run 写请求都含 revision 和唯一 commandId。Agent 操作还要通过租约检查。用户操作由界面发起，不能借用租约代批。

| 路径 | 来源 | 其他输入 | 同事务的结果 |
| --- | --- | --- | --- |
| T/start | CLAIMED | 对应 stepId 在路径内 | 新建本步下一次尝试，记录执行者、代次、恢复来源，进入 RUNNING |
| R/checkpoints | RUNNING | stepId、attemptNo 及 AGENT.md 定义的进度 | 按当前 Run 和步骤分配递增序号，追加完整检查点，保持 RUNNING |
| T/submit | RUNNING | attemptNo、summary、artifacts、checks | 普通步全 PASS 则推进。含 FAIL 按修复预算处理。审批步送审后 WAITING_APPROVAL |
| R/questions | RUNNING | attemptNo、question、可选 options | 记录当前尝试的问题，进入 WAITING_INPUT |
| R/questions/{questionId}/answer | WAITING_INPUT，用户 | answer | 仅可答当前未决问题。追加答复，原步 QUEUED，模式 RESUME |
| T/decision | WAITING_APPROVAL，用户 | result 为 APPROVE 或 REJECT，comment 必填，退回可带 reworkFromStepId | 写决定和 MANUAL 结论。批准则推进，拒绝按下文重送或返工，置 QUEUED、REPAIR |
| /api/tasks/{taskId}/release | CLAIMED、RUNNING | reason、disposition | YIELD 用于有序退出，原步 QUEUED。UNSAFE 用于无法确认外部状态，转 PAUSED。ERROR 属异常，走恢复预算 |
| R/pause | QUEUED、RECOVERY_PENDING、CLAIMED、RUNNING，用户 | reason | 保存暂停原因和恢复信息，置 PAUSED，撤销活动租约 |
| R/resume | PAUSED，用户 | 确认已处理阻塞的 comment | 原步 QUEUED，模式 RESUME，必须重新领取 |
| R/retry | FAILED，用户 | comment | 重置当前步的自动预算，保留历史，原步 QUEUED，保留失败来源模式 |
| R/cancel | 任意非终态，用户 | 非空 reason | 保留原步骤、未决项和原因到历史，撤销活动租约，结束当前尝试，置 CANCELLED 并清空 stepId。不得再处理旧问题、批准、重试或恢复 |

- 退出 CLAIMED 或 RUNNING 的执行权时，关闭租约，按停写规则解除或暂时保留工作区占用。离开 RUNNING 时同时结束当前尝试。正常进入下一步时重置计数，置 QUEUED、FRESH。全部步骤通过且所有验收的当前结论都是 PASS 才置 COMPLETED 并清空 stepId。终态只读。每次重新入队刷新 queuedAt。等待、暂停、失败和两个终态均无活动租约。
- 到期或 ERROR 时，记录 LEASE_EXPIRED 或执行错误，已开始的尝试标记 INTERRUPTED，未开始不造尝试。若本步仍有自动恢复次数，消耗一次并置 RECOVERY_PENDING、RECOVERY，否则 FAILED 等待用户。到期表示失联，不能断言外部进程已经停止。YIELD 需先安全停止并保存可用进度，重新领取为 RESUME，不因换 Agent 跳步。
- 正常验收 FAIL 属于业务结果。完整保存后，若仍有自动修复次数，消耗一次并置 QUEUED、REPAIR，否则 FAILED。用户明确退回授权本次重送或返工，进入指定步骤时重置该步自动预算。暂停、问答和交接不会清零计数。业务修复与失联恢复分开统计。
- artifacts 是非空数组，每项至少含 `{ref,description}`，交接和送审副本字段见下文，summary、ref 与 description 非空。只展示引用，不按引用读文件或执行。普通步的 checks 必须恰好覆盖本步全部 AC，每条是 `{acceptanceId,result,evidence}`，result 为 PASS 或 FAIL，evidence 非空。缺项、重复、越界或空证据返回 422 且不推进。无法判定时先提问或暂停。
- 审批步提交 checks 必须为 [] 并附待审产物。MANUAL 仅由用户决定生成。问题与审批均释放租约，用户处理后由可用 Agent 拉取后续工作。退回不能抹掉前次报告。改动冻结范围须另发版本和另建 Run。
- GET R/checkpoints?stepId=… 按序返回当前 Run 指定步的记录。GET R/checkpoints/latest?stepId=… 返回该步当前有效范围内最近一次已提交的完整记录，无记录返回 404。不得跨步取最新值。已完成的尝试与检查点不可改写。
- 每次 Run 业务写入在一个事务内校验条件、写结果、更新状态和 revision、追加事件。按 Run 和 commandId 去重，核对操作、调用者、代次和请求内容。同一有效请求重试不重复执行。已释放租约的 Agent 不再有写权，响应丢失时用 GET R 中的 commandId、检查点或结果核实是否已提交。不同内容复用键、过期修订、跳步或状态冲突返回 409。不得因超时直接重做外部操作。

### 审批对象、重送与返工

1. 产物首次提交时，参考 Agent 在工作区内按 Run、步骤、尝试建立独立只写一次的交付副本。用于后续步骤或送审的 artifacts 除 ref、description 外必须带 snapshotRef（相对路径）和 sha256（文件内容的 64 个小写十六进制字符）。LED-001 送审时在 summary 中另附三月流水明细与收支结余。有文件交付的审批必须引用本次 Run 当前有效且已通过的前序副本，按 snapshotRef 和摘要逐项匹配。首步即审批或没有前序文件时由本次尝试固化用户给定的待审内容。服务只验证字段和关联，客户端核实字节。缺字段或非法引用返回 422，核实不符时暂停。界面展示当次摘要和副本引用，不用可变 ref 代替副本。
2. APPROVE 禁止带返工参数。REJECT 不带 reworkFromStepId 表示仅补充说明，原审批步重新入队，产物列表中的副本及摘要必须与被退回的那次一致，不得借机改文件。内容变更必须选择前面的 EXECUTION 步骤返工。选择的起点不得晚于需修改产物对应的执行步骤，无法确定时选最早相关执行步。非前序执行步等非法起点返回 422。若无可返工步骤且需要改变输入，取消后提交新 Run。
3. 返工事务把起点写入 DECISION 事件，当前步骤回到该起点，将本步及后续步骤的通过结论、可恢复检查点和有效产物同时失效。历史记录全部保留，尝试号和检查点序号继续递增。每步以最近一次覆盖它的返工事件 revision 为分界（没有则为 0），仅使用 START 修订号大于分界的尝试。检查点列表保留历史，领取及 latest 只选有效范围，返工首次领取无可恢复进度。外部操作仍须跨历史核对，不能因返工自动重复。
4. currentResults 按每个 AC 返回 acceptanceId、stepId、attemptNo、result、source 和证据引用。仅取有效范围内最新尝试，未验为 PENDING，仅当前待审步骤为 WAITING_APPROVAL，取消时未决项恢复为 PENDING 并保留取消时的历史状态，已判定为 PASS 或 FAIL。无当前尝试或来源时对应字段为 null。passedSteps 仅统计全部有效结论为 PASS 的步骤。按原顺序重新执行和重验，所有当前 AC 通过后方可完成。用户操作和回收并发时以 Run 锁和 revision 串行判定。

## SF-005 · 用户提交与审查

复用 SF-004 的工作区、Agent、队列和运行接口。GET R 的 queueReason 仅对 QUEUED、RECOVERY_PENDING 生效，其他状态为 null。按顺序取首个满足的原因，诊断只读，最终分配以领取事务为准。

1. 工作区待确认停写为 STOP_PENDING。
2. 无在线进程为 NO_AGENT，在线但均未绑定目标工作区为 WORKSPACE_MISMATCH。
3. 上述匹配进程均缺能力为 CAPABILITY_MISMATCH。
4. 工作区有活动租约为 WORKSPACE_BUSY，匹配者全部满载为 AT_CAPACITY。
5. 其余为 READY_TO_CLAIM。

复用 Run 的读取和用户操作接口。按冻结版本的需求 → 验收项 → 步骤 → 尝试聚合证据，未提交显示待验证，失败保留原报告。区分 Agent 报告与用户决定。跨版本禁止用最新草稿的文字解释旧证据。

## SF-006 · 迁移

| 方法与路径 | 输入与返回 |
| --- | --- |
| POST /api/imports/preview | 提交 Bundle，返回 `{projectId,projectName,specIds,specs,databaseDesign,issues}`。specs 为 {id,title,prerequisites,sourceVersion} 摘要数组，databaseDesign 仅含 title、engine，无文档为 null。非法字段可为空，issues 给出路径。完全只读 |
| POST /api/imports | 提交同一 Bundle，重做检查并在一个事务中创建项目和所有草稿。返回 `{projectId,specIds}`。重新选文件必须丢弃旧预览，确认提交预览时的同一份内容 |
| GET P/bundle | 返回当前项目与所有已发布任务的最新版本组成的 Bundle，按 FORMAT.md 的层级和 ID 规范化排序。草稿不进入包 |

导入检查整个包内的 ID、引用、前置环、格式版本、完整性和项目冲突。导出在同一项目锁内重读并校验所有最新发布版的完整依赖图，缺失、成环返回 409 和具体任务。所有任务都必须有发布版本，且版本里的共享项目内容一致并与当前项目相同。否则返回 409 并列出需发布的任务，不能拼装出从未审查过的版本。一个项目没有任何任务也无法导出。导入、预览和导出都不传输 Run 或执行脚本。
