# SYS-001 PostgreSQL 迁移前评审清单

- 文档编号：SYS-001-MIGRATION-REVIEW
- 版本：0.1
- 状态：Draft，迁移实施前必须逐项签核
- 日期：2026-12-21
- 关联任务：YUN-10
- 关联设计：`sys-001-postgresql-data-model-v0.1.md`、`sys-001-event-contract-v0.1.md`

> 本清单是设计审查门禁，不是SQL迁移，也不表示任何业务表已经创建。未完成签核前，不得生成或应用业务Alembic迁移。

## 1. 六表结构与完整性

| 表 | 主键/唯一性 | 必须的CHECK/外键 | 评审结论 |
|---|---|---|---|
| event_inbox | UUID PK；(source, source_event_id)部分唯一；(source, fallback_dedupe_key)部分唯一 | source_event_id与fallback_dedupe_key恰有一个非空；attempt_count非负；状态枚举约束 | 待数据架构签核 |
| task_projection | UUID PK；linear_issue_id唯一 | owner_id与reviewer_id不得相同；revision非空；状态枚举约束 | 待产品/数据签核 |
| execution | UUID PK；(task_id, task_revision, attempt)唯一；idempotency_key唯一 | task_id FK；attempt正数；状态约束；租约字段成对约束 | 待数据架构签核 |
| approval | UUID PK | task_id FK；execution_id可空FK；decision枚举；有效期与决策时间一致性 | 待安全/数据签核 |
| audit_event | UUID PK | 追加写角色权限；敏感字段白名单；禁止执行角色UPDATE/DELETE | 待安全签核 |
| event_outbox | UUID PK；idempotency_key唯一 | 状态约束；attempt_count非负；租约字段成对约束 | 待数据架构签核 |

## 2. 外键与跨行约束

- [ ] `execution.task_id -> task_projection.id` 使用真实外键。
- [ ] 创建两表后，再添加 `task_projection.current_execution_id -> execution.id` 可空外键，避免循环建表依赖。
- [ ] 必须保证current_execution对应同一task。推荐为execution增加唯一键 `(task_id, id)`，并以 `(task_projection.id, task_projection.current_execution_id) -> (execution.task_id, execution.id)` 复合外键实现；确认PostgreSQL约束定义、NULL语义及迁移顺序后再落DDL。
- [ ] approval.execution_id若非空，必须属于approval.task_id对应的同一任务；采用复合外键或等效数据库约束，不只依赖应用层校验。
- [ ] last_event_id若引用event_inbox，需定义删除策略；建议审计关联记录不级联删除。

## 3. Inbox / Worker 竞争与幂等

- [ ] Inbox入箱使用单事务：校验后的事件摘要、去重键、接收时间和初始状态原子写入。
- [ ] 外部事件ID优先；fallback键必须包含规范化算法版本和窗口策略，低可信度明确记录。
- [ ] Worker领取采用短事务及`FOR UPDATE SKIP LOCKED`或等价原子更新。
- [ ] lease_token使用每次领取独立随机值；完成、失败、续租均比较当前token与lease_expires_at。
- [ ] 旧worker即使恢复运行，也不得覆盖新租约持有者的结果。
- [ ] attempt递增、状态迁移和执行记录创建须原子化，定义唯一冲突时的返回行为。
- [ ] 明确最大尝试次数、退避上限、dead-letter重放权限和人工重放审计。

## 4. Outbox 与外部副作用

- [ ] 业务状态变更与Outbox记录在同一PostgreSQL事务提交。
- [ ] 外部网络请求不放在数据库事务内。
- [ ] Outbox worker使用租约与幂等键；发送超时但结果未知时，先按接收端幂等键查询/对账。
- [ ] 为不可幂等外部动作建立人工核查路径，不允许盲目重试。
- [ ] 明确SENT状态的确认语义、重试窗口、dead-letter告警和补偿流程。

## 5. 审批与审计安全

- [ ] 审批绑定动作类型、目标摘要、参数摘要、证据摘要、策略版本和有效期。
- [ ] 每次受控动作执行前复核审批状态、审批人当前权限、撤销状态和所有绑定摘要。
- [ ] 审批服务不可用、状态不明、审批过期或权限撤销时fail closed。
- [ ] 审批决策与执行之间定义TOCTOU防护：批准校验和动作发起需通过短时授权凭证/原子状态检查绑定，避免检查后被撤销仍执行。
- [ ] audit_event执行角色只有INSERT权限；读取权限按职责分离；归档/保留策略独立审批。
- [ ] 审计记录不得保存访问令牌、完整敏感payload或会员健康资料。

## 6. 事务、索引与运维

- [ ] 明确事务隔离级别；逐个说明需要行锁、唯一约束或乐观revision控制的竞争点。
- [ ] 对Inbox待处理扫描、Outbox待发送扫描、任务状态/更新时间、执行租约过期建立经查询计划验证的索引。
- [ ] 索引需考虑部分索引与状态分布，避免为每个字段盲目建索引。
- [ ] 所有时间字段使用timestamptz，应用层统一UTC。
- [ ] UUID生成策略、数据库扩展依赖、迁移回滚策略与锁表风险需记录。
- [ ] 明确数据保留、归档、备份恢复目标及审计不可变性验证。
- [ ] 连接池上限、worker并发、statement/lock timeout、连接失败退避有配置边界。

## 7. Alembic 实施顺序建议（签核后）

1. 建立枚举/约束策略（优先CHECK约束，避免难以演进的数据库ENUM，除非评审决定）。
2. 创建task_projection与event_inbox基础表及索引。
3. 创建execution并添加task外键和唯一约束。
4. 创建approval、audit_event、event_outbox。
5. 添加current_execution复合外键及跨任务一致性约束。
6. 创建worker扫描所需部分索引。
7. 为审计角色建立最小权限；应用角色与迁移角色分离。
8. 在空白临时PostgreSQL中执行upgrade/downgrade与重复迁移验证。

每一步必须在迁移PR中提供SQL/迁移审查、测试结果和回滚说明。不得在评审未完成时对共享或生产数据库执行。

## 8. 必须通过的合成数据库测试

- [ ] 同一外部事件重复写入，只保留一个Inbox记录。
- [ ] fallback键与外部ID互斥约束拒绝非法组合。
- [ ] 两个Worker并发领取同一事件，只有一个获得有效租约。
- [ ] 租约过期后旧token无法完成或续租。
- [ ] current_execution_id指向其他task的execution时数据库拒绝。
- [ ] approval.execution_id与task_id不匹配时数据库拒绝。
- [ ] 审批过期、撤销、审批人撤权或审批服务不可用时外部动作调用次数为零。
- [ ] 业务事务回滚时对应Outbox记录一并回滚。
- [ ] Outbox发送超时重试不会造成重复外部副作用。
- [ ] 执行器数据库角色无法UPDATE/DELETE audit_event。
- [ ] upgrade/downgrade在空白临时数据库可重复执行，且无生产连接配置。

## 9. 签核记录

| 职责 | 必须确认的事项 | 状态 |
|---|---|---|
| 数据架构负责人 | 表结构、外键、索引、事务、迁移顺序 | 待签核 |
| 安全负责人 | 审批、审计、字段白名单、角色权限 | 待签核 |
| QA负责人 | 合成测试覆盖、负向测试、回滚验证 | 待签核 |
| 项目/运营负责人 | Linear字段映射、状态映射、重放/人工处理流程 | 待签核 |
| 主理人 | 自动化边界、风险接受、迁移启动授权 | 待签核 |

**准入规则：** 所有职责完成签核，且对应测试在临时数据库通过后，才允许创建Alembic业务迁移PR。任何签核缺失均保持Draft。
