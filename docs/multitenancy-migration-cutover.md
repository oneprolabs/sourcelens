# 多租户分支迁移交接

Lens 在 `0070_multitenancy` 之后的节点管理、运行派发、协议保护与预处理三组，合并为 `0071_tenant_node_and_run_delivery`。新组直接列出 19 个原迁移的完整名称，保留三组的操作顺序、数据回填、数据库默认值、约束和触发器。远端基线已有的 `accounts/0009_multitenancy` 和 `lens/0070_multitenancy` 保持原样。令牌描述 `accounts/0010_agenttoken_description` 仍独立执行。

从节点管理到模型故障切换、通知已读的 21 个原迁移，操作定义集中在 `lens/0071_tenant_node_and_run_delivery.py`。迁移图仍分两步：`0071_tenant_node_and_run_delivery` 只执行运行派发等前 19 步；`0088_model_failover_and_alert_inbox` 引用后两项建表操作。`0088_model_failover_state`、`0089_admin_alert_inbox` 保留原名称和依赖，并引用同一份操作定义。仅执行过模型故障切换的库只补通知已读；两者都已执行的库不重复建表；两者都未执行的库走合并路径。确认所有仍需支持升级的数据库都应用了这两步后，再按 Django 的合并迁移切换流程移除旧入口。

切换前在目标库执行以下只读预检。下列三个已移除原文件的合并组，其原迁移必须全部未应用或全部已应用。这里用完整名称核对：`0088_model_failover_state` 和 `0088_protected_run_delivery` 是不同的迁移。

```bash
python manage.py shell <<'PY'
from importlib import import_module

from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

applied = MigrationRecorder(connection).applied_migrations()
for app, name, has_legacy_files in (
    ("accounts", "0009_multitenancy", False),
    ("lens", "0070_multitenancy", False),
    ("lens", "0071_tenant_node_and_run_delivery", False),
    ("lens", "0088_model_failover_and_alert_inbox", True),
):
    old = set(import_module(f"{app}.migrations.{name}").Migration.replaces)
    present = old.intersection(applied)
    print(f"{app}.{name}: {len(present)}/{len(old)}")
    if present and present != old:
        missing = ", ".join(key[1] for key in sorted(old - present))
        if not has_legacy_files:
            raise SystemExit(f"Partial migration group: {app}.{name}; missing: {missing}")
        print(f"  Will apply through the original migration path: {missing}")
PY
```

如果新 Lens 组合计为 6/19 或 16/19，先在上一版代码（例如提交 `893dfc41`）运行 `python manage.py migrate lens 0087_protected_run_delivery_and_preprocessing`，把上版三组补齐到 19/19，再切换。若旧组本身也只应用了一部分，先用保留原迁移文件且与当时库状态对应的版本补齐那一组。不要用 `--fake` 跳过数据操作或约束；新版迁移计划会拒绝部分应用的组合。

预检通过后执行 `python manage.py migrate --plan`，核对待执行的迁移：

| 当前状态 | 本分支待执行的迁移 |
| --- | --- |
| 主分支基线 `5a146721` | 初始多租户迁移、令牌描述、合并后的运行派发和模型／通知迁移 |
| 远端分支原基线 `ed349f74` | 令牌描述、合并后的运行派发和模型／通知迁移 |
| 上一版三个 Lens 组已完整应用，尚未应用模型故障切换 | 合并后的模型／通知迁移 |
| 已应用模型故障切换，未应用通知已读 | 仅 `0089_admin_alert_inbox` |
| 模型故障切换与通知已读均已应用 | 无待执行迁移 |

切换后用 `python manage.py migrate --check` 确认没有待应用迁移。协议保护迁移不可反向执行；回退应用镜像时保留数据库迁移。

2026-11-29 在隔离 PostgreSQL 和 SQLite 上验证了新建、从主线及旧分支升级、部分应用拦截，以及已完整应用后没有待执行迁移。最终表结构与上版三组分别执行的结果一致；协议保护触发器存在并能阻止凭证命名空间变更。共享开发库只读核对为 13/13、24/24、19/19，且模型故障切换已应用。

2026-11-30 提交前用 `893dfc41` 和 `ae4b952b` 的迁移文件在隔离 PostgreSQL 与 SQLite 重放。两种数据库的最终表结构和协议保护触发器与空库路径一致：19 步组只执行 6 或 16 步时阻止切换；已执行故障切换时只补通知已读；两个原迁移均已执行且没有合并标记时，只补记迁移记录。共享开发库的只读 `migrate --plan` 无待执行操作。

操作定义移至同一文件后，重新在 PostgreSQL 和 SQLite 重放上述路径，并比对从主线和远端旧基线升级的最终约束、索引和触发器。`makemigrations --check --dry-run` 无变更，定向 Django 迁移测试 7 项通过。

合并前测试清理移除了旧的独立批量 API 测试配置及六条用例：它们绕开现有租户路由，且使用不具备当前操作权限的测试身份。通知渠道与模型批量操作改由真实路由的租户回归覆盖；隔离 PostgreSQL 定向 **106 项**、SQLite Django **72 项**及 pytest **1 项**通过。前端移除了两条只匹配旧 CSS 字面值和类名的断言，视觉证据见 [原型验收矩阵](prototype-acceptance-matrix.md)。
