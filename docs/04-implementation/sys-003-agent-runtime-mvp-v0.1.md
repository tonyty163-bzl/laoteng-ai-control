# SYS-003 多 Agent 运行时 MVP v0.1

## 当前交付定位

这是一个 Sandbox-first 的最小运行时，用来验证 Agent Registry、能力路由、任务依赖、执行器接口、产物交接、独立 QA 与审计事件。它不是生产 Agent 平台，也不代表已经连接真实模型。

## 第一条协作链路

`Product Agent → Engineering Agent → QA Agent → Engineering Agent（修复）→ QA Agent（回归）`

- 产品 Agent 输出需求与验收标准。
- 研发 Agent 消费产品产物并输出实现产物。
- QA Agent 是独立执行主体，首次验收故意发现缺失项。
- 缺陷反馈回到研发任务，研发再次执行。
- QA Agent 独立回归并给出最终通过结果。
- 所有任务派发、成功/失败、产物交接与 QA 判定都记录为事件。

## 本地运行

在仓库根目录执行：

```bash
python -m unittest discover -s tests -p "test_agent_runtime.py" -v
python -m agents.runtime.demo
```

GitHub Actions 使用 Python 3.12 自动运行同一组测试和演示。

## 核心边界

- 仅使用 Python 标准库；不调用模型供应商，不访问网络。
- `AgentRegistry` 管理 Agent 身份、角色、能力、工具白名单、版本和启停状态。
- `Orchestrator` 只通过 Executor 接口执行 Agent；业务代码不允许 Agent 直连数据库。
- 当前 `InMemoryLedger` 仅供一次性演示和测试，不能作为持久化方案。
- 当前工具白名单仅为元数据，尚未实现真实工具调用网关；后续必须在网关侧二次校验。
- QA 自我验收由运行时拒绝；正式验收还需绑定策略版本、证据摘要和审批记录。
- 不含真实 Linear/GitHub webhook、持久化队列、worker lease、模型 API、凭证管理或 Web UI。
- 不连接会员数据、生产数据库或任何生产系统，不执行自动合并和部署。

## 后续接入顺序

1. 独立评审 SYS-001 的数据模型、安全边界和 QA 合同。
2. 为当前接口增加持久化 Ledger / Inbox-Outbox adapter，并通过临时 PostgreSQL 合同测试。
3. 增加受控 Tool Gateway、策略检查、审批和不可变审计。
4. 增加真实模型 Provider Executor（密钥只由受控运行环境注入，不写入仓库）。
5. 接入 Linear/GitHub 沙箱事件与结果回传。
6. 再开放人工审批后的受限代码修改与 PR 创建能力。

## 验收口径

当前 Sandbox MVP 通过标准：
- 能按能力唯一解析 Agent。
- 任务依赖未完成时不能执行。
- 成功产物只能交给声明了依赖的下游任务。
- QA Agent 与实现 Agent 身份不同。
- 端到端演示必须出现首次 QA 失败、研发返工、QA 回归通过。
- CI 能重复运行上述测试。

任何演示输出必须明确标注 Sandbox，不得描述为真实模型 Agent 执行。
