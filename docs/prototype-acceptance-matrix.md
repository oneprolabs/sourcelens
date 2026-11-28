# 全站原型验收清单

更新：2026-11-24。原型来源：`https://hyperbdr.github.io/product-prototypes/products/sourcelens/prototypes/fullsite-prototype/`。在 ego-browser 任务空间 208 读取原型页面选择器：共 52 个页面 / 视图。以下路径来自当前前端路由；抽屉和页内视图标为所属页面，不虚构独立路由。证据中的 § 指 [原型差距记录](prototype-multitenancy-gap.md) 的章节，记录是历史局部验证，不代表页面全部状态已通过。

## 统计口径

每个页面只有在以下适用项均经当前版本核验且相关差异已解决或明确不适用，才标记为「验收通过」：

1. 对应角色及无权限状态；正常、空数据、少量、海量、加载、失败和重试（适用时）。
2. 明暗主题及桌面、移动端和 820/821px 等关键断点；对比原型主要布局、字号、间距、颜色、表格与弹层，保留真实数据与功能。
3. 可见操作的真实结果、保存 / 取消 / 冲突 / 失败，以及刷新后的状态；不把演示反馈当作已实现接口。
4. 使用 ego-browser 记录任务空间、角色、实际检查的状态与数据来源；运行适当的自动化测试及构建，注明未覆盖项。

状态「局部」表示已有实现和部分对照或验证，仍需逐项验收；「待核」表示目前证据不足。当前表格均为局部，**整页通过数 0 / 52**，这是严格验收计数，不等于开发完成度为零，也不能据此推算工作量或工期。此前约 65% 是粗略工程估计，不能由此清单精确验证。

[可视化进度看板](prototype-progress.html)为每页列出六项基础检查并展示已整理的证据。细项“已核验”只表示所列场景已检查，可能仍有差距；“待整理”表示尚未将证据归入该项，不能推断没有开展过。六项是便于追踪的基础范围，不能代替上面的整页验收条件。

看板可作为单文件离线打开。要查阅原始依据，请将本清单及 `prototype-multitenancy-gap.md` 与 HTML 放在同一目录；产品原型链接需联网。

修改页面、核验证据、交互脚本或本清单的整页状态后，更新 HTML 右上角生成时间并运行 `node docs/build-prototype-progress.mjs`。提交前运行 `node docs/build-prototype-progress.mjs --check`；该命令校验页面 ID、证据结构和生成内容，只读，存在差异时返回非零。

## 用户端（10）

| 原型 ID / 页面 | 本地入口 | 已有局部证据 | 状态 |
|---|---|---|---|
| login 登录 | `/login` | §124、352–353、366–368、576、666–667 | 局部 |
| reset 重置密码 | `/reset-password/:uid/:token`，找回密码由登录页进入 | §125、291、356、408、639、665、667 | 局部 |
| 404 错误页 | `/404` | §126、357、440、575、664 | 局部 |
| home 首页 | `/` | §127、453–454、527、535–536、540–542、545–546、548、555、561、705–707 | 局部 |
| chat 助手对话 | `/lens/chat`、`/lens/assistants/:slug/chat` | §134–135、293、453、603、605–611、644、692–700、708–709、736、789、797 | 局部 |
| history 会话历史 | `/lens/assistants/:slug/history` | §133、170、183、185–188、562–564、701 | 局部 |
| myshares 我的分享 | 对话工作台内 | §131、171–173、182–183、189–196、565–569、702–703 | 局部 |
| settings 设置弹窗 | 用户菜单 | §132、255、423、636、704 | 局部 |
| publist 公开问答列表 | `/lens/assistants/:slug/qa` | §129、174–175、612、615–619、670–672 | 局部 |
| pubqa 公开问答详情 | `/lens/qa/:token` | §130、176–180、612–614、617–621、668–669、671、673–674 | 局部 |

## 租户管理（22）

| 原型 ID / 页面 | 本地入口 | 已有局部证据 | 状态 |
|---|---|---|---|
| overview 管理概览 | `/management/overview` | §17、358–359、584、588–590、740–743 | 局部 |
| setup 配置向导 | `/management/setup` | §18–19、276–280、285–287、360–361、642、675–688 | 局部 |
| assistants 助手 | `/management/lens/assistants` | §20、23–26、81、254、601–602、641、727–739、789 | 局部 |
| runs 问答历史 | `/management/lens/runs` | §83、267–268、593、598–600、645、746–750、752–756 | 局部 |
| shares QA 榜单审核 | `/management/lens/shares` | §95–96、264–265、594–597、604、633、743–745 | 局部 |
| eval 评估数据集 | `/management/lens/evaluation` | §82、137、266、622、757、759 | 局部 |
| eval-ds 数据集详情 | `/management/lens/evaluation/datasets/:uuid` | §136–137、142–143、266、623、757–758、760–762 | 局部 |
| eval-report 评估报告 | `/management/lens/evaluation/runs/:uuid` | §136、138–141、266、624、658–663、757–758、763–765 | 局部 |
| envvars 环境变量 | `/management/lens/environment-variables` | §281–284、625、766、792–793 | 局部 |
| datasources 知识库 | `/management/lens/datasources` | §84–85、247–250、646、767–770、789、797 | 局部 |
| users 成员管理 | `/management/users` | §39–45、225–230、259、626、656–657、771–774 | 局部 |
| groups 组管理 | `/management/groups` | §193–194、223–224、231–232、236–237、256、628、775、793 | 局部 |
| tenantinfo 租户信息 | `/management/tenant` | §152、257、292、629、776 | 局部 |
| apikeys API Key | `/management/api-keys` | §31–32、155–161、236、238、258、332、350、630–632、722–726 | 局部 |
| llm-stats LLM 使用统计 | `/management/llm/stats` | §87、89、456、467、470、476、493、512、515–516、524、528–529、532、534、543、549、778–782、791 | 局部 |
| llm-usage LLM 使用明细 | `/management/llm/usage` | §87、89、467、470、473、476、493、501、511、513、524、526、532、777、781–783、787、789–790 | 局部 |
| llm-config 大模型配置 | `/management/llm/config` | §87–88、144–145、472、642、647–655、784–788、789 | 局部 |
| n-channels 通知渠道 | `/management/notifier/channels` | §65、246、294–297、640 | 局部 |
| a-rules 事件订阅 | `/management/alerts/rules` | §66、116、298–303、627、789 | 局部 |
| a-events 通知记录 | `/management/alerts/events` | §67、113–115、304–308、315–316、640 | 局部 |
| hub 能力市场 | `/management/lens/resources/marketplace` | §22、86、163、471、585–587、641 | 局部 |
| connectors 连接 | `/management/lens/resources/connections` | §19、86、471、591–592、641 | 局部 |

## 平台控制台（20）

| 原型 ID / 页面 | 本地入口 | 已有局部证据 | 状态 |
|---|---|---|---|
| p-overview 全局概览 | `/management/platform/overview` | §57、101、122–123、325–327、579、715–716 | 局部 |
| tenants 租户与代管 | `/management/platform/tenants` | §55、100、251–253、318–319、362–363、422、442–443、447–448、643、656–657、710–714 | 局部 |
| p-apikeys API Key 总览 | `/management/platform/api-keys` | §59、105–107、262、321、324、414、634、718–721、723 | 局部 |
| p-tstats 租户统计 | `/management/platform/tenant-stats` | §56、77–78、165–168、217–219、320、581–583、794–796 | 局部 |
| p-members 成员总览 | `/management/platform/members` | §58、102–103、215、263、322、579–580、656–657、717–718 | 局部 |
| shared-nodes 节点 | `/management/platform/nodes` | §60、373–392、416–418、420–421、424–430、442、444–446、449–452、457–458、481、485、491、495、497、579 | 局部 |
| nodeset 节点设置 | `/management/platform/node-settings` | §61、128、330、364、419、574 | 局部 |
| catalog-skill 技能 | `/management/platform/catalog/skills` | §62、146、150、239–240、331、432、434、436–439、637 | 局部 |
| catalog-mcp MCP Servers | `/management/platform/catalog/mcp` | §63、147、149、239–240、331、432、434–436、438–439、637 | 局部 |
| catalog-conn 连接器 | `/management/platform/catalog/connectors` | §64、110–111、245、333–334、432、434、438、441、637 | 局部 |
| llm-data 历史记录清理设置 | `/management/platform/llm/data-settings` | §93、455、570–571、638 | 局部 |
| task-stats 任务统计 | `/management/platform/tasks/stats` | §92、336–337、348–349、482、484、488、493、496、498、502、504、506–507 | 局部 |
| tasks 任务列表 | `/management/platform/tasks/list` | §91、338–340、484、486–487、490、493、496、498、502、504、506–508、514、517、525、537、550–553、556–559 | 局部 |
| task-set 任务设置 | `/management/platform/tasks/settings` | §90、335、431、475、572、638 | 局部 |
| n-stats 通知发送统计 | `/management/platform/notifications/stats` | §69、97、120、341–343、459–463、465–466、469、474、503、518、521、530–531、533、538–539、544、547、554、560、578 | 局部 |
| n-records 通知发送明细 | `/management/platform/notifications/records` | §70、99、119、311–313、346–347、477、492、499–500、505、509、519、578 | 局部 |
| n-set 通知设置 | `/management/platform/notifications/settings` | §71、98、314、573、638 | 局部 |
| a-msgs 消息发布 | `/management/platform/notifications/messages` | §68、117、121、309–310、370、640 | 局部 |
| lenset 全局配置 | `/management/platform/settings` | §94、153、472、489、510、520、522、530–531、538、577 | 局部 |
| p-audit 审计日志 | `/management/platform/audit` | §72–73、108–109、261、323、365、478–480、483、635 | 局部 |

## 横向验收与主要未闭合项

- 用户明确要求：点击二级菜单后收起其他导航分组。已有节点 / 租户路径实测（§373、384、389、428）；普通点击与搜索导航的自动化回归已覆盖（§468），其他角色和移动端完整浏览器链路仍需复核。
- Agent Token 用途备注：签发、编辑、清空与用户隔离已实现并专项验证（§423）；继续纳入设置弹窗及角色验收。
- 节点每租户并发：仍只读。§495 的崩溃补发已验证；§497 的准入后预处理租约修改因自动安全检查中止，尚未验证（中间版测试 19/20，其余回归未运行）。父子 Run 交接和已签发进程丢失后的名额回收仍未闭合。
- 节点批量重启和下线：原型是演示反馈，实际接口尚未实现（§428）。
- 跨租户权限与执行隔离：沿用原型差距记录 §7 的攻击矩阵逐项核验，不能由页面可见性推断后端隔离已经完成。
- 最终验收应在同一版本上复核所有适用页面及横向项，汇总真实结果；不同页面的复杂度不同，页面数比例不是工期比例。
