# ADR-002：统一运行时目录和 Run 契约

状态：已接受 · 2026-12-22。取代 [ADR-001](001-pluggable-agent-runtimes.md) 中的历史兼容方案和切换开关。ACP 认证、模型来源与工具授权边界继续适用。

助手只保存一个运行时连接和选定的模型来源。服务端通过连接解析 `runtime_id`，连接管理通过服务端类型目录列出可配置插件。内置 Deep Agents 和 Codex ACP 都是真实连接，拥有固定 UUID；新助手默认选择 Deep Agents，模型覆盖与来源切换放在高级设置。命名连接由租户管理，不接受启动命令、第三方包地址和登录凭据。LensNode 的已安装工厂和当前连接上报的能力决定某条连接能否实际运行。

`runtime_id` 指引擎，如 `codex`，ACP 指传输方式。新增引擎需要登记受信任的类型以及节点端工厂和能力，不增加 Django 派发、评估或前端的引擎分支。TestPlanIt 使用内部 `testplanit-automation` 标识，经过相同的匹配与启动复核；只有批准的自动化配置可以选中它，连接目录不开放此类型。

平台网关按「助手覆盖 → 本次对话选择 → 连接默认 → 租户默认」解析模型。执行环境的基础配置可以选择本租户启用的共享聊天模型作为连接默认值，也可以跟随租户默认模型。聊天页允许用户只为当前会话选择模型；平台模型写入会话 `model_ref`，Codex 个人订阅模型写入会话 `subscription_model_id`，两套目录和选择互相隔离，清空后回退到连接默认。Codex 个人订阅只展示已授权节点通过 ACP 报告的模型；节点重新确认模型可用后才发送问题，选择已失效时返回错误。

LensNode 在 hello 中报告 `agent_runtimes_v2`。每个条目用 `runtime_id`、`api_version: 2`、`revision` 和 `supports` 描述经过验证的任务、策略、附件能力和模型来源组合。节点重连须重新报告；未版本化的 ACP 标签不能参与匹配。构建版本应随适配器或引擎变更而更新。

普通会话、个人订阅、外部只读、自动化和评估 Case 都在 `RunExecution.runtime_snapshot.agent_runtime` 使用同一结构：

| 字段 | 冻结内容 |
| --- | --- |
| `runtime_id`, `api_version`, `revision` | 实际执行的引擎、契约和发布版本 |
| `task`, `profile`, `features`, `model_mode` | 实际任务、执行策略、所需能力和模型来源 |
| `connection_ref`, `connection_version`, `target_node_uuid` | 连接的 UUID 和配置版本、选定节点 |
| `subscription_authorization` | 仅个人订阅：本次绑定的授权引用，无凭据 |
| `subscription_model_id` | 仅个人订阅：显式选择或 Codex 已报告的默认模型 |

派发传送同一个 `agent_runtime`，节点在启动前复核该组合。模型引用、配置散列和决策模型留在同一 Run 快照；平台网关只允许快照中的模型，继续检查租户授权。模型配置散列是诊断信息，模型凭据由授权系统管理，不写进快照。个人订阅只能在已绑定的专用节点执行，不走平台网关。连接或助手配置变更只影响新 Run。重试保留原连接、目标、版本和模型，仍须满足当前连接策略和访问权限。评估批次先固定连接和模型，首个 Case 固定运行时修订；自动调度的批次可用同修订的其他节点，每个 Case 冻结自己的实际目标。

合并后的迁移 `lens.0078_runtime_connections` 把已有助手映射到内置连接，移除旧运行时选择字段，并添加个人订阅和模型选择字段。历史 Run 与评估快照保留用于查阅，缺少 v2 合同的历史工作不能重新派发、恢复或重试。本阶段取消兼容路径及部署开关。首次上线需要排空或取消旧任务、停写并成套更新 API、前端、Worker、Scheduler 和 LensNode。跨版本恢复需要数据库备份和匹配的整套组件，不能原地回切旧镜像。操作步骤见 [ACP 运维文档](../acp-chat.md#runtime-contract-upgrade-and-rollback)。
