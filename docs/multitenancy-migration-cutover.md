# 多租户迁移交接

正式升级以 `main` 已发布的迁移为基线（核对版本 `5a146721`）。主线迁移文件保持原样。本分支新增两条迁移，先执行 Accounts，再执行 Lens：

| 应用 | 主线末端 | 新迁移 | 保留的原迁移记录 |
| --- | --- | --- | --- |
| Accounts | `0008_agent_token` | `0009_multitenancy` | 14 条，含令牌描述 |
| Lens | `0069_evaluation_revisions_and_reliability` | `0070_multitenancy` | 46 条，含节点与运行派发、协议保护、模型故障切换、通知已读和会话清理租户字段 |

新文件保留数据回填、数据库默认值、约束、触发器及其操作顺序。Django 5.1 根据 `replaces` 中完整的原迁移名称判断合并迁移是否已应用；例如 `0088_model_failover_state` 和 `0088_protected_run_delivery` 是两条不同的记录。

切换前在候选版本上对目标库执行以下只读预检。主线数据库应为 `0/14` 和 `0/46`；已经完整迁移过的分支数据库应为 `14/14` 和 `46/46`。检查也允许 Accounts 已完成而 Lens 尚未开始，例如两条新迁移之间中断后重试。

```bash
python manage.py shell <<'PY'
from importlib import import_module

from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

applied = set(MigrationRecorder(connection).applied_migrations())
problems = []
counts = {}
for app, name in (("accounts", "0009_multitenancy"), ("lens", "0070_multitenancy")):
    originals = set(import_module(f"{app}.migrations.{name}").Migration.replaces)
    present = originals & applied
    counts[app] = len(present)
    print(f"{app}.{name}: {len(present)}/{len(originals)}")
    if present != originals and (present or (app, name) in applied):
        missing = ", ".join(key[1] for key in sorted(originals - present))
        problems.append(f"{app}.{name} is incomplete; missing: {missing}")

if counts["lens"] and counts["accounts"] == 0:
    problems.append("Lens has migration history but Accounts has none")
if problems:
    raise SystemExit("\n".join(problems))
PY
```

如果预检发现未合并分支的中间状态，保留数据库备份，先用与当前迁移记录匹配、仍有旧迁移入口的分支快照补齐，再切换到本版。若更早的合并组也只执行了一部分，须先用保留该组原迁移文件的版本补齐该组。确认最终记录含旧 `accounts/0010_agenttoken_description` 和 Lens 的 `0090_session_cleanup_tenant_uuid`。不要使用 `--fake`。新版已经移除旧入口，Django 可能将部分应用的叶子迁移从图中移除，因此不能仅凭空的 `migrate --plan` 判定可升级。

预检通过后执行 `python manage.py migrate --plan` 核对计划，再运行 `python manage.py migrate`。从主线应看到上表两条迁移；原迁移均已应用时没有待执行的结构变更，Django 只在需要时补记合并标识。完成后用 `python manage.py migrate --check` 确认没有待应用迁移。协议保护操作不可反向执行；回退应用镜像时保留数据库迁移。

合并前测试清理移除了旧的独立批量 API 测试配置及六条用例：它们绕开现有租户路由，且使用不具备当前操作权限的测试身份。通知渠道与模型批量操作改由真实路由的租户回归覆盖；隔离 PostgreSQL 定向 **106 项**、SQLite Django **72 项**及 pytest **1 项**通过。前端移除了两条只匹配旧 CSS 字面值和类名的断言，视觉证据见 [原型验收矩阵](prototype-acceptance-matrix.md)。
