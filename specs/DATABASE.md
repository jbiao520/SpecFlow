# SpecFlow 数据库表设计

**目标库为 H2 2.x，首版共 14 张业务表。** 本文是开发基线，描述目标结构。当前仓库尚未建立应用库或 Flyway 迁移。SQL 块按顺序组成可在空的隔离库验证的参考 DDL，不允许产品因打开或导入一份设计文档而执行其中的 SQL。

## 读图与实现顺序

```mermaid
erDiagram
    sf_project ||--o| sf_database_design : "可选文档"
    sf_project ||--o{ sf_spec : "包含"
    sf_spec ||--o{ sf_spec_version : "发布"
    sf_spec_version ||--o{ sf_run : "执行"
    sf_project ||--o{ sf_workspace : "登记"
    sf_workspace ||--o{ sf_run : "绑定"
    sf_run ||--o{ sf_lease : "历次领取"
    sf_agent ||--o{ sf_lease : "持有"
    sf_lease ||--o| sf_step_attempt : "开始"
    sf_step_attempt ||--o{ sf_checkpoint : "交接"
    sf_run ||--o{ sf_step_attempt : "尝试"
    sf_run ||--o{ sf_run_event : "状态历史"
    sf_step_attempt ||--o{ sf_verification : "验收证据"
    sf_step_attempt ||--o{ sf_question : "澄清问题"
    sf_step_attempt ||--o| sf_decision : "人工决定"
```

| 阶段 | 对象 | 典型读取 |
| --- | --- | --- |
| SF-001 | sf_project、sf_database_design | 项目列表只读摘要，详情按项目 ID 读取可选设计 |
| SF-002 | sf_spec | 按项目查草稿，项目内 ID 唯一 |
| SF-003 | sf_spec_version | 按项目、任务、版本读快照，省略版本取最大版本号 |
| SF-004 S-01 | sf_workspace、sf_run、sf_run_event | 工作区、运行队列与事件 |
| SF-004 S-02 | sf_agent、sf_lease | 匹配、独占领取、续期和超时回收 |
| SF-004 S-03 | sf_step_attempt、sf_checkpoint | 尝试、进度与交接 |
| SF-004 S-04 | sf_verification、sf_question、sf_decision | 验收、用户问题与人工决定 |
| SF-005 | 复用已建表 | 按冻结版的需求和验收 ID 聚合，不用最新草稿解释旧结果 |
| SF-006 | sf_spec 补充 source_version | 记录导入来源，导出使用本地发布版本 |

使用 Flyway 每阶段新增迁移，禁止修改已应用脚本。下方为最终形态。SF-002 可预留可空的 source_version，或到 SF-006 再用 ALTER TABLE 增加。Flyway 自身的历史表不计入业务表。

### 存储约定

- 业务 ID 为大小写敏感的 VARCHAR(64)，格式见 FORMAT.md。Run 和问题 ID 由服务生成 UUID。版本、修订号、尝试编号从 1 开始。所有时间由服务写入 UTC。除明确可空列外均为必填，外键不级联删除。
- 以 CLOB 保存 Unicode 正文及序列化 JSON。带 _json 后缀的字段按 FORMAT.md、CONTRACT.md 和 AGENT.md 的数组或对象格式写入，空集合存 []。服务校验 JSON、枚举、必填内容与跨引用，数据库检查主外键、唯一性和关键状态组合。
- 任务内容按整体读写。区块、规则、需求、验收标准、步骤、依赖均保存在 draft_json 和发布快照内。它们的 ID 只在对应定义内有意义。运行期的步骤、验收 ID 对照绑定版本校验，不能外键关联可变草稿。
- 产物只留引用、说明和内容摘要，文件副本保留在本机。架构 ADR 是随仓库维护的 Markdown，作为项目资料进入上下文。sf_decision 专门保存用户对一次尝试的审批，不能用来取代 ADR。

## 1. 项目和数据库设计

sf_project 保存共享背景、规则和资料。sf_database_design 与项目共用主键，没有行表示该项目没有数据库文档。engine 描述用户项目的目标数据库，例如 PostgreSQL，与运行 SpecFlow 自己的 H2 无关。markdown 保留表格、关系图、字段定义、SQL 和迁移说明。

```sql
CREATE TABLE sf_project (
    project_id VARCHAR(64) PRIMARY KEY,
    name VARCHAR NOT NULL CHECK (CHAR_LENGTH(TRIM(name)) > 0),
    context_md CLOB NOT NULL,
    rules_json CLOB NOT NULL,
    references_json CLOB NOT NULL,
    revision BIGINT DEFAULT 1 NOT NULL CHECK (revision > 0),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE TABLE sf_database_design (
    project_id VARCHAR(64) PRIMARY KEY REFERENCES sf_project(project_id),
    title VARCHAR NOT NULL CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    engine VARCHAR NOT NULL CHECK (CHAR_LENGTH(TRIM(engine)) > 0),
    markdown CLOB NOT NULL
);
```

读取详情用 LEFT JOIN。任何文档变更先按项目 ID 和预期 revision 条件更新父表并递增 revision，再在同一事务更新子表。影响行数为零时区分 404 和 409。用户明确移除文档仅删除当前子行，旧快照不受影响。

## 2. 草稿和发布版本

sf_spec 每个任务一行。draft_json 保存完整 DraftSpec，title 是同事务维护的列表投影，必须等于正文标题。ui_auto_disabled 只存编辑偏好，和草稿同事务更新，不进入快照。source_version 仅标注直接导入来源，不作为本地版本计数起点。sf_spec_version 的两个修订号记录审查时的输入，context_json 是含项目数据库设计和参考资料的完整 Context。

```sql
CREATE TABLE sf_spec (
    project_id VARCHAR(64) NOT NULL REFERENCES sf_project(project_id),
    spec_id VARCHAR(64) NOT NULL,
    title VARCHAR NOT NULL CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    draft_json CLOB NOT NULL,
    ui_auto_disabled BOOLEAN DEFAULT FALSE NOT NULL,
    revision BIGINT DEFAULT 1 NOT NULL CHECK (revision > 0),
    source_version INTEGER CHECK (source_version > 0),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (project_id, spec_id)
);

CREATE TABLE sf_spec_version (
    project_id VARCHAR(64) NOT NULL,
    spec_id VARCHAR(64) NOT NULL,
    version_no INTEGER NOT NULL CHECK (version_no > 0),
    draft_revision BIGINT NOT NULL CHECK (draft_revision > 0),
    project_revision BIGINT NOT NULL CHECK (project_revision > 0),
    context_json CLOB NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (project_id, spec_id, version_no),
    FOREIGN KEY (project_id, spec_id) REFERENCES sf_spec(project_id, spec_id),
    UNIQUE (project_id, spec_id, draft_revision)
);
```

发布按项目、任务顺序锁定并核对修订号，以本任务候选和其他任务最新发布版重新校验整张依赖图和完整性，取同任务最大版本加一，写快照并递增草稿修订号。任一失败全部回滚。版本行只追加。通过主键前缀查最新版本，无须另一处维护 latestVersion。导出也锁项目并按 FORMAT.md 的层级和 ID 校验排序。导入先在内存检查整包，再在一个事务内写项目、可选设计和全部草稿。

## 3. 工作区、执行队列与断点

### 3.1 任务与工作区

一条 sf_run 就是一个可轮询任务。当前步骤由 step_id 指定，仅 COMPLETED、CANCELLED 置空。request_json 保存规范化的原始提交参数供幂等比较，policy_json 为合并默认值后的固定策略。工作区归属由组合外键保证。sf_workspace 在首次注册时原子写入不透明且唯一的 binding_id，真实目录和文件身份只保留在本机共用登记中。

```sql
CREATE TABLE sf_workspace (
    workspace_id VARCHAR(64) PRIMARY KEY,
    project_id VARCHAR(64) NOT NULL REFERENCES sf_project(project_id),
    name VARCHAR NOT NULL,
    binding_id UUID UNIQUE,
    UNIQUE (project_id, workspace_id)
);

CREATE TABLE sf_run (
    run_id UUID PRIMARY KEY,
    project_id VARCHAR(64) NOT NULL,
    spec_id VARCHAR(64) NOT NULL,
    version_no INTEGER NOT NULL,
    workspace_id VARCHAR(64) NOT NULL,
    request_id VARCHAR(128) NOT NULL,
    request_json CLOB NOT NULL,
    required_capabilities_json CLOB NOT NULL,
    policy_json CLOB NOT NULL,
    status VARCHAR(24) NOT NULL CHECK (status IN
        ('QUEUED','RECOVERY_PENDING','CLAIMED','RUNNING','WAITING_INPUT',
         'WAITING_APPROVAL','PAUSED','FAILED','COMPLETED','CANCELLED')),
    step_id VARCHAR(64),
    execution_mode VARCHAR(16) NOT NULL CHECK (execution_mode IN
        ('FRESH','RESUME','RECOVERY','REPAIR')),
    reason CLOB,
    queued_at TIMESTAMP WITH TIME ZONE NOT NULL,
    generation BIGINT DEFAULT 0 NOT NULL CHECK (generation >= 0),
    recovery_count INTEGER DEFAULT 0 NOT NULL CHECK (recovery_count >= 0),
    repair_count INTEGER DEFAULT 0 NOT NULL CHECK (repair_count >= 0),
    revision BIGINT DEFAULT 1 NOT NULL CHECK (revision > 0),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    FOREIGN KEY (project_id, spec_id, version_no)
        REFERENCES sf_spec_version(project_id, spec_id, version_no),
    FOREIGN KEY (project_id, workspace_id) REFERENCES sf_workspace(project_id, workspace_id),
    UNIQUE (project_id, spec_id, request_id),
    UNIQUE (run_id, workspace_id),
    CHECK ((status IN ('COMPLETED','CANCELLED')) = (step_id IS NULL))
);
CREATE INDEX ix_run_recent ON sf_run(project_id, spec_id, updated_at DESC);
CREATE INDEX ix_run_queue ON sf_run(status, queued_at, run_id);
```

### 3.2 进程与租约

sf_agent 按进程实例记录能力、工作区白名单、容量和在线时间。sf_lease 每次领取一行，主键中的 generation 单调递增，不因换步骤或重试归零。occupied_workspace_id 唯一。活动租约和关闭后待确认停写的租约均保留占用，其他关闭记录置空。已关闭记录不能续租，PENDING 不计入活动租约数。token_digest 只保存高熵令牌的摘要。

```sql
CREATE TABLE sf_agent (
    agent_id VARCHAR(64) PRIMARY KEY,
    capabilities_json CLOB NOT NULL,
    workspace_ids_json CLOB NOT NULL,
    max_concurrent_tasks INTEGER NOT NULL CHECK (max_concurrent_tasks > 0),
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE TABLE sf_lease (
    run_id UUID NOT NULL,
    generation BIGINT NOT NULL CHECK (generation > 0),
    agent_id VARCHAR(64) NOT NULL REFERENCES sf_agent(agent_id),
    claim_id VARCHAR(64) NOT NULL UNIQUE,
    step_id VARCHAR(64) NOT NULL,
    token_digest VARCHAR(128) NOT NULL,
    workspace_id VARCHAR(64) NOT NULL,
    occupied_workspace_id VARCHAR(64) UNIQUE,
    stop_state VARCHAR(12) DEFAULT 'NONE' NOT NULL CHECK (stop_state IN ('NONE','PENDING','CONFIRMED')),
    stop_confirmed_by VARCHAR(64) REFERENCES sf_agent(agent_id),
    stop_confirmed_at TIMESTAMP WITH TIME ZONE,
    claimed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    closed_at TIMESTAMP WITH TIME ZONE,
    close_reason VARCHAR(32),
    PRIMARY KEY (run_id, generation),
    UNIQUE (run_id, generation, step_id),
    FOREIGN KEY (run_id, workspace_id) REFERENCES sf_run(run_id, workspace_id),
    CHECK (expires_at > claimed_at),
    CHECK ((closed_at IS NULL AND close_reason IS NULL AND stop_state = 'NONE')
        OR (closed_at IS NOT NULL AND close_reason IS NOT NULL)),
    CHECK ((closed_at IS NULL OR stop_state = 'PENDING') = (occupied_workspace_id IS NOT NULL)),
    CHECK (occupied_workspace_id IS NULL OR occupied_workspace_id = workspace_id),
    CHECK ((stop_state = 'CONFIRMED' AND stop_confirmed_at IS NOT NULL AND stop_confirmed_by IS NOT NULL)
        OR (stop_state <> 'CONFIRMED' AND stop_confirmed_at IS NULL AND stop_confirmed_by IS NULL))
);
CREATE INDEX ix_lease_expiry ON sf_lease(closed_at, expires_at);
CREATE INDEX ix_lease_agent ON sf_lease(agent_id, closed_at);
```

领取按 agent、workspace、run、lease 顺序锁定涉及的行，锁后重读资格、状态和容量，在同一事务插入租约、更新 Run 并追加事件。并发冲突后重新选择候选或返回空。续租和回收均锁定 Run 与当前租约，按锁后服务端时间核对到期点，过期不可续。启动、周期和领取前的回收使用同一操作，只允许一个事务关闭该代次并计数。心跳只更新 last_seen_at。历史令牌摘要不得随业务记录输出。

从 RUNNING 强制撤权（暂停、取消、到期）时，关闭租约并置 PENDING，保持占用。其他关闭直接清空占用。confirm-stop 依次锁定工作区、Run 和租约，核实已注册进程的绑定以及指定 run_id、generation 的 PENDING 状态。只将匹配行改成 CONFIRMED，登记确认人和时间，清空占用。确认不改变 Run 的终态或修订号，历史可从租约重建。启动扫描不自动解除 PENDING。

### 3.3 尝试与检查点

```sql
CREATE TABLE sf_step_attempt (
    run_id UUID NOT NULL,
    step_id VARCHAR(64) NOT NULL,
    attempt_no INTEGER NOT NULL CHECK (attempt_no > 0),
    generation BIGINT NOT NULL CHECK (generation > 0),
    start_revision BIGINT NOT NULL CHECK (start_revision > 0),
    restored_sequence BIGINT,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    ended_at TIMESTAMP WITH TIME ZONE,
    outcome VARCHAR(24) CHECK (outcome IN
        ('SUBMITTED','INTERRUPTED','QUESTION','PAUSED','YIELDED','CANCELLED')),
    summary CLOB,
    artifacts_json CLOB,
    PRIMARY KEY (run_id, step_id, attempt_no),
    UNIQUE (run_id, generation),
    UNIQUE (run_id, start_revision),
    FOREIGN KEY (run_id, generation, step_id) REFERENCES sf_lease(run_id, generation, step_id),
    CHECK ((ended_at IS NULL) = (outcome IS NULL)),
    CHECK ((outcome IS NOT NULL AND outcome = 'SUBMITTED'
            AND summary IS NOT NULL AND artifacts_json IS NOT NULL)
        OR ((outcome IS NULL OR outcome <> 'SUBMITTED')
            AND summary IS NULL AND artifacts_json IS NULL))
);

CREATE TABLE sf_checkpoint (
    checkpoint_id UUID PRIMARY KEY,
    run_id UUID NOT NULL,
    step_id VARCHAR(64) NOT NULL,
    attempt_no INTEGER NOT NULL,
    sequence_no BIGINT NOT NULL CHECK (sequence_no > 0),
    payload_json CLOB NOT NULL,
    saved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    UNIQUE (run_id, step_id, sequence_no),
    FOREIGN KEY (run_id, step_id, attempt_no)
        REFERENCES sf_step_attempt(run_id, step_id, attempt_no)
);

ALTER TABLE sf_step_attempt ADD CONSTRAINT fk_restored_checkpoint
    FOREIGN KEY (run_id, step_id, restored_sequence)
    REFERENCES sf_checkpoint(run_id, step_id, sequence_no);
```

只在 start 时分配尝试号。一次领取最多一个尝试，执行者通过租约关联。结束时写 outcome 和 ended_at，送审也算 SUBMITTED，实际结果见验收和决定表。失联只关闭已开始的尝试。下次 start 另记尝试，start_revision 对应 START 事件的修订号，restored_sequence 指向同一步当前有效范围内的恢复来源，未恢复则为空。

payload_json 保存 AGENT.md 的全量进度、交接说明、工作区观察与外部操作。按 Run 锁在同一步骤内分配 sequence_no，通过尝试的 start_revision 排除失效记录后按序号倒读首行即最新有效检查点。保存时核对未结束尝试、代次及工作区。每次只追加，事件内关联 checkpointId。即便检查点后已有外部写入，恢复者仍要核实现场。

## 4. 验收、问答与审批

sf_verification 每次尝试每个 AC 至多一条，source_type 区分 Agent 自报与用户确认。sf_question 的 question_text 和 options_json 保留提问现场。sf_decision 每次审批尝试最多一份意见，退回后需新尝试。actor 是本机操作者的记录标签，不能视为已验证的身份。

```sql
CREATE TABLE sf_verification (
    run_id UUID NOT NULL,
    step_id VARCHAR(64) NOT NULL,
    attempt_no INTEGER NOT NULL,
    acceptance_id VARCHAR(64) NOT NULL,
    result VARCHAR(4) NOT NULL CHECK (result IN ('PASS','FAIL')),
    source_type VARCHAR(8) NOT NULL CHECK (source_type IN ('AGENT','USER')),
    evidence CLOB NOT NULL,
    checked_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (run_id, step_id, attempt_no, acceptance_id),
    FOREIGN KEY (run_id, step_id, attempt_no)
        REFERENCES sf_step_attempt(run_id, step_id, attempt_no)
);

CREATE TABLE sf_question (
    question_id UUID PRIMARY KEY,
    run_id UUID NOT NULL,
    step_id VARCHAR(64) NOT NULL,
    attempt_no INTEGER NOT NULL,
    question_text CLOB NOT NULL,
    options_json CLOB NOT NULL,
    asked_at TIMESTAMP WITH TIME ZONE NOT NULL,
    answer_text CLOB,
    answered_by VARCHAR,
    answered_at TIMESTAMP WITH TIME ZONE,
    FOREIGN KEY (run_id, step_id, attempt_no)
        REFERENCES sf_step_attempt(run_id, step_id, attempt_no),
    CHECK ((answer_text IS NULL AND answered_at IS NULL AND answered_by IS NULL)
        OR (answer_text IS NOT NULL AND answered_at IS NOT NULL AND answered_by IS NOT NULL))
);
CREATE INDEX ix_question_timeline ON sf_question(run_id, asked_at);

CREATE TABLE sf_decision (
    run_id UUID NOT NULL,
    step_id VARCHAR(64) NOT NULL,
    attempt_no INTEGER NOT NULL,
    result VARCHAR(8) NOT NULL CHECK (result IN ('APPROVE','REJECT')),
    comment_text CLOB NOT NULL,
    actor VARCHAR NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (run_id, step_id, attempt_no),
    FOREIGN KEY (run_id, step_id, attempt_no)
        REFERENCES sf_step_attempt(run_id, step_id, attempt_no)
);
```

服务在 Run 锁内保证同一时刻最多一个待答问题，回答必须匹配问题、Run 和当前尝试。审批决定与每个 MANUAL 的 USER 验收结论一起落库。退回目标在同事务的 DECISION 事件 details_json.reworkFromStepId 中留存，送审副本引用和摘要存 artifacts_json。APPROVE 对应 PASS，REJECT 对应 FAIL，意见为证据。按步骤有效范围内的最新尝试计算当前结果，正在重试而未提交时显示待验证，历史失败仍可展开。

## 5. 事件与一致性

sf_run_event 按 Run 修订号排序。创建对应 revision 1，每个成功改变 Run 的请求追加一条事件。event_type 记录 ENQUEUE、CLAIM、START、CHECKPOINT、SUBMIT、ASK、ANSWER、DECISION、PAUSE、RESUME、RETRY、RELEASE、CANCEL 或 LEASE_EXPIRED。心跳和续租不追加业务事件。command_id 和 command_digest 用于业务命令去重，系统事件可为空。摘要覆盖调用方、步骤、代次、操作与有效请求参数，不含令牌。details_json 保存前后状态、步骤与尝试编号、关联问题 ID、答复引用、退回目标、恢复和重试说明或暂停与取消原因。报告正文留在业务表。sf_run_event 在 SF-004 S-01 建立，最后一条 ALTER 在 S-03 建立尝试表后执行。START 事件在事务内先于尝试写入。

```sql
CREATE TABLE sf_run_event (
    run_id UUID NOT NULL REFERENCES sf_run(run_id),
    revision BIGINT NOT NULL CHECK (revision > 0),
    event_type VARCHAR(24) NOT NULL,
    command_id VARCHAR(64),
    command_digest VARCHAR(128),
    actor VARCHAR NOT NULL,
    details_json CLOB NOT NULL,
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (run_id, revision),
    UNIQUE (run_id, command_id),
    CHECK ((command_id IS NULL) = (command_digest IS NULL))
);

ALTER TABLE sf_step_attempt ADD CONSTRAINT fk_attempt_start_event
    FOREIGN KEY (run_id, start_revision) REFERENCES sf_run_event(run_id, revision);
```

一个业务状态写请求在同一事务内核对 revision 和合法状态，写业务记录、推进状态、递增修订号并追加事件。冲突全部回滚。读取 next 不产生事件。详情页按 Run 分别批量读取尝试、验收、问题、决定和事件，避免多个一对多集合相乘。

基于冻结 Flow 的步骤顺序，从每个含返工起点的 DECISION 事件为起点至末步更新失效分界。默认 0，取覆盖该步的最大事件 revision。仅 start_revision 大于分界的尝试可提供当前结论、上游产物或恢复位置。失效不改旧行，编号、外部操作核实和历史查询覆盖所有尝试。CANCEL 记原状态、步骤、原因和未决对象，关闭执行中尝试，不伪造回答或审批。

## 迁移与回归清单

- 全新文件库从零迁移到目标版本。旧库放入样例数据后逐级升级。两种路径检查表、列、约束和索引，保留升级前数据。
- 两个项目可使用相同任务 ID。跨项目引用、引用不存在的发布版本、重复请求键和同一尝试重复验收必须被拒绝。
- 中文 Markdown 含表格、关系图、代码块、空行和长文本时逐字读回。发布后修改、移除文档，验证旧 Run 的内容不变。无数据库的项目无需子表记录。
- 验证同一工作区不能同时被领取、释放后可再次领取、同代次不可启动两次、跨步骤恢复引用被拒绝。重启后只能领取未被占用或已回收的工作。
- 关闭后 PENDING 阻止另一 Run 领取，服务重启仍保持，确认后释放。重复确认旧代次不能解除新占用。绑定不一致时注册回滚。CANCELLED 不得残留当前步骤。
- 明确返工后从事件重建当前结论，旧 PASS、产物与检查点仍可查但不能参与完成判定。草稿禁用偏好与正文原子更新且不进入版本。
- 两客户端用相同 revision 提交，仅一次写入。审批、失败重试和重启后能按 revision 重建历史。导入最后一项失败时项目和设计子行均不残留。
- 设计与迁移若有差异，随同一步更新本文和测试，标明引入差异的 ADR 或沿用依据。涉及删除或破坏性变更时先按项目规则取得决定。
