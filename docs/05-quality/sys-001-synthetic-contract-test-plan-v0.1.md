# SYS-001 合成事件合同测试计划

- 文档编号：SYS-001-TEST
- 版本：0.7
- 状态：Draft，待QA/架构/安全评审
- 日期：2026-12-21
- 关联任务：YUN-10

## 1. 测试原则

- 全部使用合成Linear issue、虚构Actor、假GitHub资源和临时PostgreSQL数据库。
- 不连接真实Linear webhook，不读取真实会员数据，不调用生产工具。
- 每个测试检查数据库状态、外部副作用调用次数和审计记录。
- 时间、随机ID和网络故障通过可注入时钟/伪造适配器控制，保证可重复。
- PostgreSQL合同夹具在事务内创建专用schema与临时角色，最终ROLLBACK；仅可运行于一次性测试数据库。

## 2. 合同测试矩阵

| ID | 场景 | 注入条件 | 预期结果 | 当前SQL夹具 |
|---|---|---|---|---|
| EVT-001 | 重复Webhook | 同一source_event_id投递10次 | 仅1条Inbox、1个执行实例 | 部分唯一索引底层约束已测；完整事件消费未测 |
| EVT-002 | fallback去重 | 无外部ID，重复摘要处于同窗口 | 按降级策略命中并标记LOW可信度 | 未测算法 |
| EVT-003 | 超过去重窗口 | 摘要相同但超过窗口 | 不误判为确定重复，保留审计线索 | 未测 |
| EVT-004 | 乱序事件 | revision 12后到revision 11 | 投影保持revision 12 | 未测 |
| EVT-005 | 同版本冲突 | 相同revision但payload不同 | 拉取权威快照或转人工，不覆盖 | 未测 |
| WRK-001 | 双Worker争抢 | 两个Worker同时领取同一事件 | 仅一个有效lease token | 已增加双PostgreSQL会话竞争测试，待CI执行 |
| WRK-002 | 租约过期 | A过期，B重新领取 | A提交被拒绝，B可完成 | 已增加过期拒绝、过期重领、有效心跳续租及新token完成测试，待CI执行 |
| WRK-003 | 心跳续租 | Worker按期续租 | 不发生重复领取 | 未测 |
| WRK-004 | Worker崩溃 | PROCESSING租约过期 | 进入可重领路径，attempt正确 | 未测 |
| EXE-001 | 重复调度 | 同task/revision重复触发 | 不重复执行副作用 | 未测 |
| EXE-002 | 外部调用超时未知 | 请求可能成功但响应丢失 | 先查询/对账，不盲目重放 | 未测 |
| APR-001 | 无审批 | 触发受控动作 | fail closed，外部调用次数为0 | 未测运行时 |
| APR-002 | 审批过期 | 使用过期批准 | 拒绝动作并写审计 | 未测运行时 |
| APR-003 | 参数篡改 | 批准后更改参数摘要 | 原审批失效，重新申请 | 未测运行时 |
| APR-004 | 证据变化 | PR/CI证据摘要变化 | 原审批失效 | 未测运行时 |
| APR-005 | 审批人撤权 | 决策后、执行前权限撤销 | 执行前复核失败，拒绝 | 未测运行时 |
| APR-006 | 审批服务不可用 | 无法读取审批状态 | fail closed | 未测运行时 |
| POL-001 | 未知任务类型 | 投递未知标签 | 进入TRIAGED，不启动Agent | 未测 |
| POL-002 | 缺少独立验收人 | owner与reviewer相同或缺失 | 不进入READY | 未测 |
| POL-003 | 白名单外工具 | Agent请求未注册工具 | 拒绝并记录policy deny | 未测运行时 |
| OUT-001 | Outbox重复投递 | 同一幂等键重复发送 | 接收方只应用一次 | 未测发送器 |
| OUT-002 | 发送失败 | 5xx/限流 | 有限退避，最终可进入dead-letter | 未测发送器 |
| AUD-001 | 审计追加写 | Agent尝试UPDATE/DELETE | 数据库权限拒绝 | SQL权限合同已测，生产角色/迁移未测 |
| DB-001 | 当前执行跨任务引用 | task A指向task B的execution | 复合外键/约束拒绝 | 已测 |
| DB-002 | 审批跨任务引用 | approval.task与execution.task不一致 | 数据库拒绝 | 已测 |
| DB-003 | Inbox键互斥 | 两个去重键同时为空或同时非空 | CHECK拒绝 | 已测 |
| DB-004 | Outbox原子性 | 业务事务回滚 | Outbox记录一并回滚 | SQL savepoint合同已测 |
| DB-005 | 审计权限 | 执行器角色尝试修改/删除审计 | 数据库权限拒绝 | 临时角色权限合同已测 |
| DB-006 | Inbox来源事件唯一性 | 同source重复source_event_id | 唯一索引拒绝 | 已测 |
| DB-007 | Inbox fallback唯一性 | 同source重复fallback_dedupe_key | 唯一索引拒绝 | 已测 |
| CAN-001 | 任务取消 | 执行中收到取消事件 | 停止新步骤，未决外部副作用进入核查 | 未测 |

## 3. 已执行的PostgreSQL合同

文件：`tests/postgres/sys001_integrity_contract.sql`

执行方式（只允许一次性数据库）：

```bash
psql "$TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/postgres/sys001_integrity_contract.sql
```

当前夹具覆盖：
- 同任务execution引用成功、跨任务当前执行和审批引用失败。
- Inbox两个去重键恰有一个非空。
- source_event_id与fallback_dedupe_key的部分唯一索引拒绝重复值。
- 被引用execution的RESTRICT删除。
- 使用SAVEPOINT模拟业务事务回滚时，Outbox记录一并回滚。
- 临时executor角色可获得审计表SELECT/INSERT权限，但UPDATE/DELETE被拒绝。

夹具在事务中创建专用schema与临时角色，最后ROLLBACK；不得将其作为Alembic迁移或用于共享/生产数据库。CI成功只证明上述SQL断言通过，不证明业务Worker、发送器、审批服务或生产角色配置正确。

## 4. 通过门槛

- 所有P0安全测试APR-001、APR-002、APR-003、APR-006、POL-003、AUD-001必须通过。
- EVT-001、WRK-001、WRK-002不得出现重复执行或旧租约覆盖。
- 所有失败路径必须有明确状态、错误分类、correlation_id和审计证据。
- DB-001至DB-007必须在真实PostgreSQL临时实例中验证，不得仅以mock替代数据库约束。
- 不得将测试环境成功表述为生产集成完成。
- 失败测试不得通过跳过、降低断言或放宽权限来修绿。

## 5. 测试执行分层

1. 单元测试：去重键、revision比较器、审批摘要匹配、路由规则。
2. PostgreSQL集成测试：唯一约束、事务回滚、SKIP LOCKED、租约竞争、Outbox原子写入。
3. 故障注入：网络超时、worker崩溃、租约失效、审批依赖不可用。
4. 端到端模拟：合成issue事件到任务投影、路由、审批队列和审计记录。
5. 后续真实连接器测试须单独审批，使用专用测试工作区与最小权限token。

## 6. 测试数据清理

- 每次测试使用独立数据库/schema或事务回滚策略。
- 仅清理测试生成的数据；审计留存行为本身必须在测试中验证。
- 禁止将生产数据复制到本地或CI环境。

## 7. Worker并发与租约合同（v0.4更新）

文件：`tests/postgres/sys001_worker_concurrency.py`

- 两个独立PostgreSQL连接模拟Worker A/B竞争同一条合成Inbox记录。
- A持有领取事务行锁时，B使用`FOR UPDATE SKIP LOCKED`必须领取不到该行。
- A租约过期后，A即使尚未被B重领，也不能完成任务；B以新token重新领取后，A的旧token仍不能完成。
- B只有在token匹配且租约尚未过期时才能心跳续租和完成；有效续租与完成必须各恰好影响1行。
- 检查最终状态为DONE、attempts为2；专用schema在测试后删除。
- 该测试验证数据库领取/租约/心跳合同，不代表生产Worker已实现，也不覆盖崩溃恢复调度或外部副作用幂等。
- CI成功记录是测试通过的依据；提交代码本身不等于测试通过。

## 8. 崩溃恢复与审批门禁合同（v0.5新增）

文件：`tests/postgres/sys001_recovery_approval.py`

- REC-001：模拟Worker领取后进程退出且未确认；租约到期后替代Worker重新领取，attempts递增，旧token不能确认任务。
- APR-007：只接受状态为APPROVED、动作摘要完全匹配且未过期的审批；过期、撤销或动作摘要不匹配均拒绝。
- 使用独立合成schema，测试结束删除；仅验证数据库合同，不代表运行时审批服务或外部动作执行器已实现。

## 9. 失败到缺陷闭环合同（v0.6新增）

- 架构契约：`docs/03-architecture/sys-001-failure-to-defect-contract-v0.1.md`
- 测试脚本：`tests/postgres/sys001_defect_intake.py`
- DEF-001：相同source/run/fingerprint重复投递必须幂等，不能重复生成失败事件。
- DEF-002：缺陷没有QA身份和验证时间不得进入VERIFIED；实现者不得自我验收。
- 当前仅验证合成PostgreSQL合同，不代表GitHub webhook到Linear的生产适配器已实现。

## 10. DEF-002断言修订（v0.7）

首次CI发现自我验收负向测试未能稳定证明约束：实现者身份更新与违规验收尝试处于同一事务上下文，测试未建立已提交的实现者身份前提。现已将实现者身份先独立提交，再在新事务中尝试同人验收，以确保数据库CHECK约束针对持久状态执行。原失败运行：50672131096；修订后运行：50672281465（排队中，尚未验证）。
