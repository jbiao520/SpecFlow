# 外部 Agent 执行协议

适用 SF-004 至 SF-006。HTTP 路径和状态转换以 [CONTRACT.md](CONTRACT.md) 为准。这里定义独立进程的行为、交接格式与故障处理。服务负责保存和协调，用户在受信任的本机启动 Agent 一次。此后每个任务无需另开聊天或手工挑选 Run。

## 一个完整场景

用户把已发布的 SF-001 v1 提交到工作区 dev-local。外部进程 A 领取 S-01，完成后提交测试证据。S-02 入队。A 在 S-02 保存检查点 2 后崩溃。服务重启后从文件库找回租约。租约过期，B 在本机核实停写并确认后自动领取同一 Run 的 S-02，读到第 2 个检查点、上次尝试、冻结输入和工作区现状，核实产物后继续。恢复后提交的报告关联新的尝试。S-01 仍只有一次成功记录。

## 进程与配置

- 交付可独立启动的参考客户端和可替换执行适配器。服务不启动进程。启动配置由本机用户提供，包括回环服务地址、允许的项目与工作区路径映射、能力、容量、固定执行器和轮询间隔。首版默认并发为 1。只登记已验证属于允许项目的 workspaceId 及其本机 bindingId。
- 每个进程启动时生成新 agentId。注册成功后按默认 30 秒间隔上报存活，连续 90 秒未收到则在列表显示离线。离线提示不立即转移执行权，回收只看实际租约。无在线客户端时保留队列。
- 进程有空位才 pull。默认空队列等 10 秒再请求，加少量随机延迟。服务不可达时有上限地退避，默认最长 60 秒。工作期间由独立任务按租约策略续租。在到期前留出停止执行器的余量，不因模型调用阻塞。客户端根据各次请求的发送时刻和租期保守估算剩余时间。无法确认租约仍有效就停止写入并核实状态。
- 执行器由用户在 Agent 本地显式配置。参考客户端至少支持固定进程适配器。执行器工作目录为经验证的工作区根目录。通过标准输入传只含当前任务所需数据的 JSON，通过标准输出逐行接收 checkpoint、question、submit 或 error 事件。主进程处理协议与租约，执行器不接触租约令牌。命令与参数只从本地配置读取，不拼接任务正文。提供无需模型和网络的记账示例执行器（能力 LEDGER）用于验收。允许用户换为能处理同一协议的 AI 执行器。
- 执行器事件为 `{type,payload}`，payload 按对应接口的业务字段填写。Agent 补齐 revision、commandId、stepId、attemptNo、agentId、generation，按顺序落库。终止事件先暂存，确认执行器和写入子进程正常退出、文件已固化后才交接。未停写时禁止提交终止事件或主动释放租约。checkpoint 可以多次，question、submit、error 结束本次执行。缺失终止事件、异常退出或格式错误按 ERROR 处理。无法判断外部操作结果时先停写，按 UNSAFE 交还用户。
- 适配器启动时从标准输入读一条 JSON，含 context、runId、step、attemptNo、mode、checkpoint（可为 null）、history（本步尝试、问答、审批与证据）、priorOutputs、instructionsFromUser 和 workspaceId。每行 checkpoint 持久化后，Agent 通过同一输入流回送 `{"saved":true,"sequence":2}` 这样的确认。需要依赖这次记录的外部动作必须等确认后才开始。进程退出前先核实最后一次写入。LED-001 测试模式可在指定位置提问、停在断点或等待退回，确保浏览器测试能稳定复现。
- 运行期间只在显式授权的本地工作区执行。首版不调度跨主机写入，不允许任务内容指定执行程序、上传项目或授权外部服务。发布定义、Bundle、检查点、日志及子进程输入均不得带令牌或凭据。

### 工作区登记与交接输入

- 本机所有参考进程共用同一受信任的登记文件，按服务实例、项目、workspaceId 在跨进程锁内登记规范化真实路径、目录的设备与文件身份（或平台等价标识）和随机持久 bindingId。首次登记在用户配置时完成，不在首个检查点才创建。禁止同 ID 更换目录、不同 ID 重用同一目录、别名绕过和父子可写根目录重叠。目录被替换、登记遗失或身份不可核实时拒绝注册或报告 UNSAFE，不自动重绑。绝对路径与设备信息不发送。服务仅固定不透明的 bindingId。
- 每次获取执行权和确认停写前，在独占锁下重新核对本机登记和实际目录。锁放在工作区外的共享登记目录，取决于已核实的目录身份。保证登记和锁在不同进程及应用重启后指向同一对象。无法支持该保障的平台拒绝启动可写执行器。
- priorOutputs 按步骤顺序列出前序有效已通过尝试的 stepId、attemptNo、summary、artifacts 和相关答复。instructionsFromUser 按事件顺序列出影响本次工作的答复、退回意见及 resume、retry 说明，含事件 revision 和来源步骤。来自 GET R 的历史可用于核实，不能把已失效结论当作当前输入。前序输出与本步 checkpoint 分开交付，不能猜测文件名或要求执行器持有 API 令牌。
- 对后续要用或送审的文件，父进程在持有锁和有效租约时将执行器报告的文件固化到工作区下独立的 `.specflow/artifacts/{runId}/{stepId}/{attemptNo}/`，临时文件写完再以禁止覆盖的方式就位，记录 snapshotRef 和 sha256。遇到已存在的副本先比对，内容不同则停下。禁止执行器修改已固化区域。审批优先复用已核实的副本，补充说明只能引用原副本。文件缺失或摘要变化报告 UNSAFE。LED-001 的 S-01 记录自测结果，S-02 从 priorOutputs 引用 summary.py 副本，在 summary 中列出三月的工资、午餐、地铁和收支结余，页面无需读取本地文件。服务不托管副本。


### 默认执行策略

| 字段 | 默认 | 约束 |
| --- | --- | --- |
| leaseSeconds | 120 | 正整数，按服务端时间判断有效期 |
| renewEverySeconds | 30 | 正整数，小于租期的一半 |
| maxRecoveryAttempts | 3 | 非负整数，每步初次尝试之外的自动异常恢复预算 |
| maxRepairAttempts | 2 | 非负整数，每步收到有效 FAIL 后的自动修复预算 |

这些是可调整的初始值。用户创建 Run 时覆盖的字段与默认值合并后随 Run 固定。将预算设为 0 表示第一次对应失败即等待人工重试。进程存活心跳与每份任务续租是两件独立的事。

## 请求示例

用户在页面选中版本与工作区，确认执行。等价请求为 POST /api/projects/specflow/specs/SF-001/runs。

```json
{
  "version": 1,
  "workspaceId": "dev-local",
  "requestId": "trial-01",
  "requiredCapabilities": ["JAVA", "MAVEN"],
  "policy": {"maxRecoveryAttempts": 3}
}
```

已注册的 B 发送 POST /api/tasks/claim，正文为 `{"agentId":"agent-b","claimId":"pull-018"}`，另带本次生成的独立令牌请求头。恢复响应示意如下。

```json
{
  "taskId": "c40611d8-b6af-4362-ac0a-4d553a5d6db2",
  "runId": "c40611d8-b6af-4362-ac0a-4d553a5d6db2",
  "projectId": "specflow",
  "specId": "SF-001",
  "version": 1,
  "workspaceId": "dev-local",
  "stepId": "S-02",
  "status": "CLAIMED",
  "revision": 10,
  "generation": 3,
  "leaseExpiresAt": "2026-12-20T10:02:00Z",
  "mode": "RECOVERY",
  "reason": "LEASE_EXPIRED",
  "checkpointId": "398caba3-98ae-407c-a798-667f53083752",
  "policy": {"leaseSeconds":120,"renewEverySeconds":30,"maxRecoveryAttempts":3,"maxRepairAttempts":2}
}
```

Agent 随后读 GET R/context、GET R 与当前步骤的检查点。只有确认可安全继续后才 T/start，再把工作交给可写执行器。每次开始均写新尝试编号。前一尝试的持久化数据保留供本次参考。

## 检查点与交接

每个检查点是一份自足的全量记录。完成一个有价值的子任务、进入高成本操作前、可验证的外部操作完成后、提问和有序退出前保存。当没有变化时只续租。以下是 checkpoint 事件的 payload 示例。

```json
{
  "progress": {
    "completed": ["项目读写接口与迁移已实现"],
    "inProgress": "并发更新测试",
    "pending": ["验证过期修订返回 409", "文件库重启测试"]
  },
  "workspace": {
    "workspaceId": "dev-local",
    "baseRevision": null,
    "files": [{"path":"backend/pom.xml","observation":"已声明 H2 依赖"}]
  },
  "artifacts": [{"ref":"backend/pom.xml","description":"已修改的构建定义"}],
  "handoff": {
    "summary": "上次执行到项目修订号冲突测试",
    "decisions": ["ADR-0002"],
    "failedApproaches": [],
    "knownIssues": ["尚未复跑重启测试"],
    "nextAction": "先检查现有测试，再补充并发断言"
  },
  "operations": [
    {"operationId":"project-migration-v1","state":"VERIFIED","evidence":"隔离测试库迁移历史与预期一致"}
  ]
}
```

- 顶层五个对象或数组均必填，集合可为空。handoff.summary、nextAction 和 workspaceId 必填。baseRevision 可为空，支持没有 Git 的工作区。路径相对于工作区，拒绝绝对路径、越界路径与逃逸的符号链接。文件观察值应足以核实关键产物，可附内容摘要。
- 检查点由服务附 checkpointId、runId、stepId、attemptNo、generation、sequence 和 savedAt。sequence 在同一 Run 同一步骤内跨尝试和显式返工递增，从 1 开始。只返回事务已提交的记录。拒绝跨工作区和非当前尝试的写入。重复 commandId 不生成新序号。
- 需要避免重复的外部操作先记录 INTENT，再执行并核实，保存 VERIFIED 与 evidence。操作标识由 Run、Step 与稳定的 operationId 共同确定，跨重试复用。接手时按操作标识检查所有历史 INTENT，包括已失效尝试。父进程可在持锁且租约有效时调用本机配置的只读核实器，输入 operationId、意图、历史证据与用户处理说明，返回 VERIFIED、NOT_APPLIED 或 UNKNOWN 及依据。VERIFIED 复用，NOT_APPLIED 才允许按原标识执行，缺核实器且无法独立查证、失败或 UNKNOWN 均以 UNSAFE 暂停，不启动可写执行器。核实器不能由正文指定。检查点不能代替验收，也不保证外部操作恰好执行一次。

## 恢复与防止并发写入

1. **核对归属。** 验证 Run、冻结版本、当前步骤、工作区、能力和租约代次。读取最近问题与答复、退回意见、业务失败及之前的产物。即使没有检查点，也从当前未通过的步骤开始检查，禁止自动清理文件或回滚用户改动。
2. **取得本地独占权。** 所有参考客户端按工作区规范化真实路径使用同一把跨进程文件锁。启动执行器前取得并重新确认租约，执行器及其写入子进程退出后才释放。父进程异常退出时确保写入子进程同样持锁或受可靠的生命周期管理。无法确定旧执行器已停止、锁冲突持续或路径已换绑时，禁止启动新写入，报告 UNSAFE。服务令牌只能阻止旧 API 请求。
3. **对照现场。** 核对基线、文件、未提交修改、上一次检查点后可能发生的操作和实际测试结果。已验证的工作直接复用。可安全重复的未完操作才重试。工作区缺失、内容冲突或外部结果不明时转 PAUSED 并列出差异。用户处理后再恢复。
4. **继续并交接。** 用冻结输入、当前步骤、检查点与核实结果构造执行器输入。等待用户时结束本次执行并释放锁，继续领取其他工作。遇到 409 LEASE_LOST 立即停止执行器和写入，不能从 GET R 取得新代次冒充新持有人。提交响应丢失只查询 commandId 及结果，不能据此重做任务。
5. **区分恢复边界。** 持久化覆盖已经提交的业务结果和检查点。不能恢复进程内存、未提交的模型会话或丢失的文件。离线 Agent 重启后通过普通轮询恢复，无须知道之前的 Run ID。

### 撤权、退出和接手

- 默认每 2 秒通过 GET R 独立核对状态、持有人和代次，注册响应给出 stopCheckSeconds。该检查不代替续租。默认单次检查超时 2 秒，续租请求也设置短超时，最迟在本地保守到期时间前留够终止子进程的余量。若剩余时间不足则不启动。无法确认执行权、观察到撤权或 LEASE_LOST 时立即停止派发写入、终止写入进程树，保持独占锁直到确认退出。服务撤权立即生效，本机停写存在检测和退出延迟。
- 所有在线参考进程即使没有领取容量，也定期读取所登记工作区的待停写记录。原进程停写后或另一进程接手前，验证目录身份并取得旧写入者必须持有的同一把锁，核实无残余写入进程后，持锁调用 confirm-stop。释放锁后再正常轮询。不持旧令牌冒充新租约。服务重启、网络恢复和确认响应丢失时可重查，旧确认不能释放新占用。锁仍被持有时保留 PENDING 并给出本机排查信息。
- 用户明确退回返工时，从所选执行步骤开始新尝试，不以旧通过记录跳过重验。只补充说明时禁止改动已送审内容。取消后只允许停写确认和读取。任何失败退出都不能以成功事件结束当前尝试。
