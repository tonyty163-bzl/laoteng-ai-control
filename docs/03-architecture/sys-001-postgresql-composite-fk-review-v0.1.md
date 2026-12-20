# SYS-001 PostgreSQL 复合外键 DDL 评审补充

- 文档编号：SYS-001-DATA-FK
- 版本：0.1
- 状态：Draft，仅供数据架构评审
- 日期：2026-12-21
- 关联任务：YUN-10
- 关联设计：`sys-001-postgresql-data-model-v0.1.md`、`sys-001-postgresql-migration-review-checklist-v0.1.md`

> 本文给出跨任务引用约束的可审查SQL形态，不是可直接执行的完整迁移。表名、字段类型、约束命名、删除策略及迁移顺序仍需评审；不得直接应用到共享或生产数据库。

## 1. Execution 的复合候选键

`execution.id` 是主键，但要让其他表用复合外键同时校验任务归属，必须显式建立匹配的唯一候选键：

```sql
ALTER TABLE execution
  ADD CONSTRAINT uq_execution_task_id_id
  UNIQUE (task_id, id);
```

PostgreSQL要求被引用列集合与唯一约束/唯一索引匹配。仅有 `PRIMARY KEY (id)` 不足以支持下面的复合外键。

## 2. 当前执行指针必须属于同一任务

先建立 `execution.task_id -> task_projection.id`，再添加：

```sql
ALTER TABLE task_projection
  ADD CONSTRAINT fk_task_current_execution_same_task
  FOREIGN KEY (id, current_execution_id)
  REFERENCES execution (task_id, id)
  ON DELETE RESTRICT;
```

前提：
- `task_projection.id` 与 `execution.task_id` 类型相同。
- `execution` 已有 `UNIQUE (task_id, id)`。
- `current_execution_id` 可空。默认 `MATCH SIMPLE` 下，复合外键任一引用列为NULL时不检查该行；这里 `id` 是非空主键，因此只有 `current_execution_id` 为NULL时跳过检查，符合“尚无当前执行”的语义。
- 插入execution后，在同一事务中更新对应task_projection.current_execution_id；不能把另一任务的execution ID写入。

这形成循环引用，但可通过分阶段建表解决：先创建task_projection，再创建execution及其task外键和复合唯一键，最后ALTER TABLE添加上述复合外键。具体迁移依赖顺序需由数据架构负责人确认。

## 3. Approval 的执行实例也必须属于同一任务

```sql
ALTER TABLE approval
  ADD CONSTRAINT fk_approval_execution_same_task
  FOREIGN KEY (task_id, execution_id)
  REFERENCES execution (task_id, id)
  ON DELETE RESTRICT;
```

前提与语义：
- `approval.task_id` 必须非空并保留其指向 `task_projection.id` 的普通外键。
- `approval.execution_id` 可空；默认 `MATCH SIMPLE` 允许尚未关联具体execution的审批请求。
- 当 `execution_id` 非空时，复合外键强制execution.task_id等于approval.task_id。
- 如果业务要求“某类审批必须绑定execution”，需增加按action_type/decision阶段定义的CHECK或应用状态机规则；不能仅靠这个可空复合外键推断。

## 4. 最小负向验证矩阵

在隔离的临时PostgreSQL中验证，不连接任何真实业务数据：

| 场景 | 预期 |
|---|---|
| task A 的 current_execution_id 指向 task B 的 execution | INSERT/UPDATE被外键拒绝 |
| task A 的 approval.execution_id 指向 task B 的 execution | INSERT/UPDATE被外键拒绝 |
| task A 的 current_execution_id 为NULL | 允许 |
| task A 的 approval.execution_id 为NULL | 允许（如业务规则未要求绑定执行） |
| 删除仍被当前指针或审批引用的execution | 被 RESTRICT 拒绝 |
| execution 缺少 `UNIQUE(task_id,id)` 却尝试创建复合外键 | PostgreSQL拒绝创建约束 |

测试还应覆盖同一事务内创建execution并更新当前指针，以及回滚时两项变更一起回滚。

## 5. 评审与实施门禁

- [ ] 数据架构负责人确认候选键、复合外键、MATCH SIMPLE与删除策略。
- [ ] QA负责人确认上述负向/正向测试在临时PostgreSQL执行。
- [ ] 安全负责人确认审批记录的生命周期与执行实例关联策略。
- [ ] Alembic迁移PR必须展示实际约束DDL、升级/降级及回滚测试。
- [ ] 所有必要签核完成前，本补充保持Draft，不生成或应用业务迁移。
