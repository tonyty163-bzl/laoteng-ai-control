# SYS-001 研发任务协同中枢架构草案

- 文档编号：SYS-001-ARCH
- 版本：0.1
- 状态：Draft，待架构与主理人评审
- 日期：2026-12-21
- 关联任务：YUN-10

## 1. 目标与非目标

### 目标

建立以 Linear 为任务事实来源、以受控执行器完成自动化、以 GitHub PR/CI 作为代码交付证据、以人工审批控制高风险动作的最小可用协同闭环。

### 本阶段非目标

- 不建设通用自主Agent平台或多智能体自由对话网络。
- 不让Agent直接访问数据库、生产会员数据、密钥库或任意网络。
- 不自动合并PR、不自动部署生产、不自动扩大权限。
- 不在SYS-001中创建CustomerNeed业务表；业务数据模型需独立数据架构评审。
- 不将岗位说明书误认为已部署的自动化能力。

## 2. 设计原则

1. Linear 是任务状态与优先级的唯一事实来源；中枢只保存执行投影、事件游标和审计证据。
2. GitHub 是代码、分支、PR、Review、CI结果的事实来源。
3. 每项任务必须有且仅有一个最终责任人；协作者可以多个；验收人不得与实现者相同。
4. 自动化采用至少一次投递 + 幂等处理，不承诺端到端 exactly-once。
5. 默认拒绝：未知任务类型、未注册Agent、未授权工具、缺少审批均不得执行。
6. 人工审批是状态机中的显式状态，不通过聊天文本或模型推断替代。
7. 外部系统调用均记录来源事件、调用主体、策略版本、结果和关联ID。

## 3. 最小架构

```text
Linear Webhook / Poller
        |
        v
  Intake + Signature/Schema Validation
        |
        v
  Event Inbox (dedupe / idempotency)
        |
        v
  Task Projection + State Machine
        |
        +--> Policy Router --> Assignment Registry
        |                         |
        |                         v
        |                  Execution Adapter
        |                         |
        |                  Tool Gateway / Allowlist
        |                         |
        |                  GitHub Branch / PR
        |
        +--> Approval Queue (human)
        |
        +--> Audit Event Store
        |
        v
  Linear Status/Comment Sync + GitHub Checks
```

建议采用模块化单体：FastAPI API + worker进程，共享PostgreSQL；Redis仅在需要分布式锁、限流或短期队列时引入。第一版可使用PostgreSQL inbox/outbox表与轮询worker，避免过早增加消息中间件。

## 4. 模块职责

| 模块 | 职责 | 不允许 |
|---|---|---|
| Intake | 接收Webhook/轮询快照，校验签名、字段与来源 | 直接执行任务 |
| Event Inbox | 保存原始事件摘要、外部ID、幂等键、处理状态 | 丢弃失败事件 |
| Task Projection | 将Linear任务映射为内部执行投影 | 覆盖Linear权威字段 |
| Policy Router | 按任务类型、标签、优先级、风险和依赖选岗位 | 由LLM单独决定权限 |
| Assignment Registry | 固定责任人、协作者、独立验收人 | 无负责人开跑 |
| Execution Adapter | 运行受限、可取消、可超时的Agent/脚本任务 | 任意shell/网络/生产访问 |
| Tool Gateway | 逐次校验工具、资源、参数、目的与授权 | 暴露通用凭证 |
| GitHub Adapter | 建分支、提交、开PR、读取CI与Review | 自动合并或部署 |
| Approval Queue | 等待主理人或指定审批人批准 | 自动批准自身产物 |
| Audit Store | 追加记录路由、执行、工具、审批和结果 | 允许Agent修改/删除审计记录 |

## 5. 任务生命周期

```text
RECEIVED
  -> TRIAGED
  -> ASSIGNED
  -> READY
  -> RUNNING
  -> HANDOFF
  -> REVIEW
  -> APPROVAL_REQUIRED (when policy says so)
  -> ACCEPTED
  -> CLOSED

Exceptional:
BLOCKED / RETRY_WAIT / CANCELED / FAILED
```

- Linear状态映射必须配置化，不在代码中假设用户工作区的状态名称恒定。
- RUNNING只表示执行器已领取并开始工作，不等于任务完成。
- HANDOFF要求提交结构化交接包。
- REVIEW必须包含交付物和验证证据。
- ACCEPTED由独立验收人确认；需要主理人批准的事项进入APPROVAL_REQUIRED。
- CLOSED仅在Linear权威任务完成且必要审批、CI、审计记录齐全后投影。

## 6. 路由策略

路由顺序：
1. 安全/合规/数据敏感性与禁止事项检查。
2. 任务类型映射到岗位能力域。
3. 检查前置依赖、工具权限、Agent可用性。
4. 指派唯一责任人和独立验收人。
5. 生成执行计划与预算（超时、最大重试、工具调用上限）。
6. 需要人工批准时先入审批队列，不启动受限动作。

LLM可提供任务分类建议和执行计划草案；最终路由由确定性规则校验。低置信度、未知类别、冲突标签、缺失验收人时进入人工分诊。

## 7. 安全与审批策略

### 默认禁止

- 读取或写入生产会员数据。
- 访问未列入白名单的外部系统或任意URL。
- 获取、打印或转发密钥。
- 修改权限、仓库可见性、分支保护或安全策略。
- 合并PR、发布版本、部署生产。
- 删除数据、关闭安全告警、绕过CI。

### 必须审批

- 生产部署、合并策略例外、权限变更、密钥/连接器授权变更。
- 涉及真实会员数据、隐私或安全红线的动作。
- 不可逆操作、高客单/法律合规风险或主理人指定事项。

### 保护性暂停

发生疑似数据泄露、越权访问、凭证暴露或生产安全风险时，执行已预先批准的隔离/暂停动作，然后升级主理人；不得等待模型推理完成才保护。

## 8. 可靠性

- Inbox以(provider, external_event_id)唯一约束去重。
- 任务执行以(issue_id, task_revision, execution_attempt)生成幂等键。
- Worker领取使用租约和心跳；租约过期可重新领取。
- 外部调用使用超时、指数退避和有限重试；不可重试错误进入dead-letter。
- Outbox确保执行结果与Linear同步最终一致。
- 取消任务需传播取消信号；无法取消的外部动作标记为需人工核查。
- Webhook与轮询可并存；定期对账修复遗漏事件。

## 9. MVP范围与验收

### MVP-1：可追踪的人工在环闭环

- Linear任务进入Inbox并幂等去重。
- 根据标签/任务类型生成路由建议。
- 登记唯一责任人、协作者、独立验收人。
- 生成执行任务记录与结构化交接包。
- 通过受控GitHub适配器创建分支/PR并读取CI状态。
- 人工审批队列与审计记录可查询。
- 失败重试、阻塞升级、取消可追踪。

### 暂不启用

- 自动合并、自动部署、生产数据访问。
- 未经过沙箱验证的任意代码执行。
- 无人值守的动态权限授予。

### 验收用例

1. 同一Webhook重复投递十次，只创建一个Inbox事件与一个执行实例。
2. 未知标签或无验收人时任务进入TRIAGED，不启动Agent。
3. 责任人不能成为自己的最终验收人。
4. Agent调用白名单外工具时被拒绝并记录审计事件。
5. CI失败后任务回到REVIEW/BLOCKED，不能被标记为ACCEPTED。
6. 需要审批的动作在批准前不可调用；拒绝后任务进入BLOCKED或CANCELED。
7. 任务取消后worker停止领取新步骤，未完成的外部动作进入核查队列。
8. 审计记录可关联Linear issue、GitHub PR、执行尝试和审批记录。

## 10. 待决策事项

- Linear Webhook是否可用及签名验证配置；若不可用，首版采用轮询。
- Agent执行环境：托管沙箱还是自建短生命周期容器；先做接口抽象，不在此文档假定已部署。
- PostgreSQL worker轮询频率、并发上限与租约时长需通过负载测试确定。
- 审批人映射、任务状态映射、标签词典由主理人/项目管理负责人确认。
- 审计保留周期和敏感字段脱敏规则需安全负责人评审。

## 11. 评审门禁

本文档为Draft。进入实现前必须完成：
- 架构负责人评审数据边界、模块边界与可靠性。
- 安全负责人评审工具白名单、审批策略和审计字段。
- 项目负责人确认Linear状态/标签/责任人映射。
- 主理人批准自动化边界与禁止动作。
