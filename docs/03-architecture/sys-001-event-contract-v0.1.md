# SYS-001 任务事件与交接契约

- 文档编号：SYS-001-CONTRACT
- 版本：0.1
- 状态：Draft，待评审
- 日期：2026-12-21
- 关联任务：YUN-10

## 1. 事件信封

所有内部事件采用统一信封。字段是契约草案，正式实现前需由数据架构评审。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| event_id | UUID | 是 | 内部唯一事件ID |
| event_type | string | 是 | 例如 issue.created、issue.updated、execution.started |
| source | enum | 是 | linear、github、worker、approval |
| source_event_id | string | 条件 | 外部事件ID，用于去重 |
| occurred_at | timestamp | 是 | 来源发生时间 |
| received_at | timestamp | 是 | 中枢接收时间 |
| correlation_id | UUID | 是 | 跨系统追踪ID |
| causation_id | UUID/null | 否 | 触发本事件的上游事件 |
| actor_type | enum | 是 | user、agent、service |
| actor_id | string | 是 | 用户/Agent/服务身份 |
| schema_version | string | 是 | 事件契约版本 |
| payload | object | 是 | 事件类型专属数据摘要 |

不得将访问令牌、密钥、完整会员隐私内容写入事件payload。

## 2. Inbox处理状态

| 状态 | 含义 |
|---|---|
| RECEIVED | 已持久化，尚未处理 |
| PROCESSING | 已被worker租约领取 |
| PROCESSED | 处理完成 |
| RETRY_WAIT | 可重试失败，等待退避 |
| DEAD_LETTER | 不可重试或超过最大重试，待人工处置 |
| IGNORED | 经策略判定无需处理，必须记录原因 |

幂等约束：同一来源的source_event_id只能成功入箱一次；无外部事件ID时使用规范化payload摘要与时间窗口组合键，并标记低可信去重策略。

## 3. Task Projection最小字段

| 字段 | 说明 |
|---|---|
| linear_issue_id | Linear issue稳定ID |
| identifier | 例如YUN-10 |
| source_revision | 来源更新时间/版本 |
| task_type | 规范化任务类型 |
| priority | 来源优先级映射 |
| risk_tier | 由规则计算，不由模型自行提升权限 |
| status | 中枢执行状态 |
| owner_id | 唯一最终责任人 |
| collaborator_ids | 协作人员/Agent |
| reviewer_id | 独立验收人 |
| policy_version | 路由与权限策略版本 |
| current_execution_id | 当前执行实例 |
| last_event_id | 最近处理事件 |
| created_at / updated_at | 中枢记录时间 |

Linear标题、描述、优先级和工作流状态始终以Linear为准；中枢字段仅作为执行投影。

## 4. 标准交接包

每次Agent/岗位交接必须包含：

- task_id：Linear issue ID/identifier。
- from_role / from_actor：交出方岗位与主体。
- to_role / to_actor：接收方岗位与主体。
- outcome：已完成内容及可验证结果。
- artifacts：PR、commit、文档、测试报告等链接。
- unresolved：未解决问题、风险、阻塞。
- next_action：下一步明确动作。
- validation：验证命令、CI run或验收标准。
- policy_version：执行时策略版本。
- created_at：交接时间。

缺少artifacts或validation时，交接不得标记为READY_FOR_REVIEW。

## 5. 审批记录

审批必须记录：
- approval_id、task_id、action_type。
- requested_by、requested_at。
- approver_id、decision（PENDING/APPROVED/REJECTED/NEEDS_CHANGES/EXPIRED/REVOKED）。
- decision_reason、decided_at。
- policy_version、evidence_refs。
- expires_at（如审批有时效）；审批人权限撤销须在执行前复核并可将审批标记为REVOKED。

审批绑定具体动作和证据摘要；代码、权限范围或发布目标发生变化时，原审批失效并重新申请。审批不得由同一执行Agent自批。

## 6. 审计事件最小字段

- audit_id、occurred_at、correlation_id。
- actor_type、actor_id、role。
- action、resource_type、resource_id。
- tool_name、tool_scope、purpose。
- policy_decision（allow/deny/require_approval）。
- input_digest、result_digest（避免保存敏感原文）。
- approval_id（如适用）、external_refs。
- outcome、error_code。

审计采用追加写入；执行Agent无更新/删除权限。敏感输入只保留摘要或脱敏值。

## 7. 错误分类

| 类别 | 例子 | 处理 |
|---|---|---|
| TRANSIENT | 网络超时、限流、暂时性5xx | 有限重试、指数退避 |
| PERMANENT | 参数无效、资源不存在 | DEAD_LETTER并告警 |
| POLICY_DENIED | 工具不在白名单、目的不符 | 拒绝，不重试，审计 |
| APPROVAL_REQUIRED | 高风险动作缺少批准 | 进入审批队列 |
| CONFLICT | 来源版本落后、状态冲突 | 拉取最新来源并重新计算 |
| CANCELED | 任务取消/执行撤回 | 停止后续步骤，核查已发起外部动作 |

## 8. 数据最小化与保留

- 仅同步任务执行所需字段；默认不复制完整issue评论和附件内容。
- 不在事件、日志、交接包中存储秘密、访问令牌或真实会员健康/隐私资料。
- GitHub与Linear只保存必要外部引用和内容摘要。
- 保留期限由安全负责人评审后配置；到期清理必须保留必要的不可变审计摘要。

## 9. 实现约束补充（评审项）

以下约束是实现验收条件，不代表数据库结构已经创建：

1. Inbox对有外部事件ID的记录建立唯一约束 `UNIQUE(source, source_event_id)`；`source_event_id`为空时不得依赖该约束，须使用独立的fallback_dedupe_key，并将其唯一性范围与算法版本写入记录。
2. 每个入箱事件生成内部UUID `event_id`，并对其建立唯一约束；重复投递返回已存在事件，不得创建第二个执行实例。
3. 无稳定外部事件ID时，payload摘要+时间窗口只能作为降级去重策略；必须记录 `dedupe_method`、算法版本和可信级别，且不得把它描述为严格幂等保证。
4. Worker领取采用原子条件更新/行锁与租约令牌；只有持有当前租约令牌的worker可提交处理结果。过期worker不得覆盖新worker的结果。
5. Task Projection按来源revision或更新时间做单调更新；较旧事件只能记录为已观察/忽略，不得回滚较新投影。相同revision冲突时重新读取Linear权威数据。
6. Outbox发送采用独立唯一幂等键；外部调用超时且结果未知时，先按幂等键查询/对账，不可盲目重复执行非幂等动作。
7. 审批必须绑定 `action_type`、目标资源、参数摘要、证据摘要、策略版本及有效期。任何绑定字段变化、审批过期、审批人权限撤销或策略版本不兼容，均视为未批准并重新申请。
8. 对审批设置明确默认值：无有效审批记录、审批状态不明或审批服务不可用时一律拒绝受控动作（fail closed）。
9. 事件payload、日志、审计摘要的字段白名单由数据/安全评审批准；不允许把完整Linear描述、评论或附件默认复制进事件存储。
10. 数据库唯一约束、事务边界、隔离级别、索引和保留策略须在实现前形成迁移设计并经数据架构评审；本契约不预设已完成这些实现。

