# SYS-001 PostgreSQL 数据模型草案

- 文档编号：SYS-001-DATA
- 版本：0.1
- 状态：Draft，待数据架构/安全评审
- 日期：2026-12-21
- 关联任务：YUN-10

> 本文是逻辑模型与DDL评审草案，不是已执行的Alembic迁移。仅承载任务协同元数据，不承载会员健康档案或CustomerNeed业务数据。

## 1. 设计边界

- PostgreSQL为第一版持久化存储；Linear仍是任务标题、描述、优先级和工作流状态的权威来源。
- Inbox仅保存经白名单筛选的payload摘要，不复制完整评论、附件或隐私资料。
- Task Projection是可重建投影；Approval、Audit为受控记录。
- Outbox与本地状态变更在同一数据库事务提交；网络调用必须在事务外执行。
- 时间统一使用timestamptz，主键使用UUID；JSONB仅用于有版本的受限摘要和策略快照。

## 2. 核心表与约束

| 表 | 作用 | 关键约束 |
|---|---|---|
| event_inbox | 接收事件、去重、重试 | event_id唯一；source+source_event_id唯一（非空时） |
| task_projection | Linear任务执行投影 | linear_issue_id唯一；来源revision单调 |
| execution | 受控执行尝试 | task+revision+attempt唯一；幂等键唯一 |
| approval | 特定动作审批 | 绑定目标、参数、证据、策略版本及有效期 |
| audit_event | 追加式审计 | 执行器角色无UPDATE/DELETE权限 |
| event_outbox | 待发送外部事件 | idempotency_key唯一 |

## 3. 字段草案

### event_inbox
- event_id UUID主键；source、event_type、schema_version必填。
- source_event_id可空；fallback_dedupe_key可空；两者必须恰有一个非空。
- dedupe_method、dedupe_algorithm_version、dedupe_confidence必填。
- occurred_at、received_at、correlation_id、causation_id。
- payload_digest必填；payload_summary为受限JSONB，默认空对象。
- status仅允许RECEIVED、PROCESSING、PROCESSED、RETRY_WAIT、DEAD_LETTER、IGNORED。
- attempt_count非负；next_attempt_at、lease_token、lease_expires_at、processed_at、last_error_code。
- 对(source, source_event_id)及(source, fallback_dedupe_key)建立部分唯一索引，仅索引对应字段非空的行；另加CHECK确保二选一。

### task_projection
- id UUID主键；linear_issue_id唯一；identifier、source_revision、task_type、risk_tier、execution_status必填。
- source_updated_at、priority、owner_id、reviewer_id、collaborator_ids JSONB。
- policy_version及config_snapshot保存执行时配置快照。
- current_execution_id、last_event_id、created_at、updated_at。
- owner_id与reviewer_id不得相同；缺少责任人或独立验收人时不得进入READY。

### execution
- id UUID主键；task_id外键；task_revision、attempt、idempotency_key唯一。
- status、worker_id、lease_token、lease_expires_at、started_at、finished_at。
- input_digest、result_digest、error_code、created_at。
- 对(task_id, task_revision, attempt)建立唯一约束。

### approval
- id UUID主键；task_id外键；execution_id可空外键。
- action_type、target_digest、parameters_digest、evidence_digest、policy_version。
- requested_by、requested_at、approver_id、decision、decision_reason、decided_at、expires_at。
- decision仅允许PENDING、APPROVED、REJECTED、NEEDS_CHANGES、EXPIRED、REVOKED。
- 每次动作前复核审批人当前权限、有效期、撤销状态，以及动作/目标/参数/证据/策略摘要完全匹配。

### audit_event
- id UUID主键；occurred_at、correlation_id、actor_type、actor_id、action、resource_type、resource_id必填。
- tool_name、tool_scope、purpose、policy_decision、input_digest、result_digest、approval_id、external_refs、outcome、error_code。
- 通过数据库角色权限或触发器实现追加写；执行器数据库角色不得拥有UPDATE/DELETE权限。

### event_outbox
- id UUID主键；destination、event_type、idempotency_key唯一、correlation_id、payload_summary。
- status仅允许PENDING、SENDING、SENT、RETRY_WAIT、DEAD_LETTER。
- attempt_count、next_attempt_at、lease_token、lease_expires_at、created_at、sent_at、last_error_code。

### event_inbox 约束示例（评审用，非迁移）

```sql
CHECK ((source_event_id IS NOT NULL AND fallback_dedupe_key IS NULL)
    OR (source_event_id IS NULL AND fallback_dedupe_key IS NOT NULL));

CREATE UNIQUE INDEX uq_inbox_source_event
  ON event_inbox (source, source_event_id)
  WHERE source_event_id IS NOT NULL;

CREATE UNIQUE INDEX uq_inbox_fallback_key
  ON event_inbox (source, fallback_dedupe_key)
  WHERE fallback_dedupe_key IS NOT NULL;
```

上述CHECK与两个部分唯一索引需作为同一迁移评审；fallback键的生成算法、窗口和版本必须固定并写入记录。该示例未定义具体字段类型、表创建顺序或完整迁移。

## 4. 关键实现说明与待评审项

1. PostgreSQL唯一约束允许多行NULL；source_event_id与fallback_dedupe_key必须二选一，并通过CHECK约束和部分唯一索引落实。
2. Linear来源revision未必总可比较。适配层需定义比较器；不可比较或冲突时重新拉取Linear权威issue，不能按接收时间覆盖。
3. Worker领取使用短事务、FOR UPDATE SKIP LOCKED或等价原子更新；完成/续租时比较lease_token，过期worker不得提交结果。
4. 审批有效性不能只看APPROVED；还须复核有效期、撤销状态、审批人权限及全部绑定摘要。
5. 审计追加写需由数据库权限保障；审计保留和归档策略另行评审。
6. task_projection.current_execution_id的外键可在execution建表后追加，避免循环建表依赖。
7. 本文不包含Agent凭证、连接器令牌、会员资料、CustomerNeed或业务授权记录。

### task_projection 与 execution 外键顺序

先创建 `execution.task_id -> task_projection.id` 外键；两表创建完成后，再通过后续ALTER TABLE为 `task_projection.current_execution_id -> execution.id` 添加可空外键。更新当前执行指针时，应在同一事务内校验该execution属于同一task，避免跨任务引用。可通过复合唯一键/外键或事务内约束触发器落实，具体方案由数据架构评审确定。

## 5. 实现前决策清单

- [ ] 确认Linear revision比较策略。
- [ ] 确认Inbox去重键二选一约束与fallback窗口。
- [ ] 确认worker lease时长、心跳周期和最大执行时长。
- [ ] 确认审批人身份源、权限撤销检查与审批有效期。
- [ ] 确认审计保留期限、访问角色和归档机制。
- [ ] 数据架构、安全负责人和主理人评审通过后，方可转为Alembic迁移。