# 架构决策记录

采用 Martin Fowler 的 [Architecture Decision Record](https://martinfowler.com/bliki/ArchitectureDecisionRecord.html) 写法。在本仓库中，每项重要决定用一份简短 Markdown 说明原因，随实现一起维护。通常一页足够，细节链接到设计文档、实验或测试。

## 决策索引

| 编号与决定 | 状态 | 影响范围 |
| --- | --- | --- |
| [0001 用完整快照隔离发布版本](0001-freeze-published-context.md) | proposed | SF-003、SF-004、SF-006 |
| [0002 项目持有可选的数据库设计文档](0002-project-database-design.md) | proposed | SF-001、SF-003、SF-006 |
| [0003 外部 Agent 拉取队列与恢复](0003-pull-based-recovery.md) | proposed | SF-004、SF-005、SF-006 |
| [0004 按最新发布图检查依赖与导出](0004-published-dependencies.md) | proposed | SF-003、SF-006 |
| [0005 在本机统一登记工作区身份](0005-local-workspace-binding.md) | proposed | SF-004、SF-005 |
| [0006 撤权后保留工作区直到确认停写](0006-stop-confirmation.md) | proposed | SF-004、SF-005 |
| [0007 使用按尝试保留的本机副本交接与送审](0007-review-artifacts.md) | proposed | SF-004、SF-005 |
| [0008 用明确返工起点划分有效验收范围](0008-rework-evidence.md) | proposed | SF-004、SF-005、SF-006 |
| [0009 在草稿中单独保存 UI 自动生成偏好](0009-draft-ui-preference.md) | proposed | SF-002、SF-003、SF-006 |

## AI 的执行约定

1. **开工先读。** 在执行与恢复时查阅相关 ADR 和冻结输入。已采纳的决定约束相应范围。工作区比快照更新时，核对差异，若与本次授权冲突则提出问题。提案用于说明设计依据，不能充当用户批准。
2. **做决定时写。** 技术栈、存储模型、版本或一致性策略、公共接口兼容性、信任边界、部署方式发生有长期影响的取舍时，在落地前或同一步中留下 ADR。已有决定覆盖时引用其编号。纯重命名、照既定方案实现和局部修复不必新建。每个 Run 仍须留下审查结果。
3. **一个文件一个决定。** 在 specs/adr/ 复制 TEMPLATE.md，编号取已有最大值加一，至少四位，后接简短英文主题。例如 0010-run-concurrency.md。同步更新上表。先写决定，再写背景和利弊。只记录真正考虑过的方案及收到的意见，不能捏造咨询或认可。
4. **确认状态。** 讨论中用 proposed。团队或用户明确采纳并生效后转 accepted，在文件中注明实际依据与日期。AI 可按已授权规格实现常规工作，无须为每条提案另设审批关卡。命中 ASK 或偏离已采纳决定时，先取得用户决定。
5. **更改方向时保留历史。** 另写新 ADR 并链接旧文件。新决定生效时，旧文件只将状态改为 superseded，补上指向新文件的相对链接并同步索引。禁止重写已采纳的正文、删除或复用编号。提案尚未生效时不撤销旧决定。
6. **交付时核对。** 在 Run 中记录步骤、ADR 编号和路径、状态、受影响的接口或表、验证证据。无新增决定时说明沿用了什么或为什么不涉及架构。涉及表结构时同步 DATABASE.md、迁移与测试。通过 API 执行时在 summary 和 artifacts 中提交相同信息，应用中的审批记录不代替仓库 ADR。
