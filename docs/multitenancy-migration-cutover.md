# 多租户分支迁移交接

Lens 本轮 19 个迁移合成 3 组。每组的 `replaces` 留有完整的旧文件名，Django 据此识别已经应用的迁移。已有的 `accounts/0009_multitenancy`、`lens/0070_multitenancy` 和独立的 `accounts/0010_agenttoken_description` 保持原样。

| 合并迁移 | 旧范围 | 保留的关键行为 |
| --- | --- | --- |
| `0071_tenant_node_management` | 0071–0076 | 私有节点审批状态回填、回退保护及租户并发约束 |
| `0077_run_admission_and_dispatch` | 0077–0086 | 派发及停止证据、租户名额和数据库默认值 |
| `0087_protected_run_delivery_and_preprocessing` | 0087–0089 | 协议保护触发器、持久交付及预处理租约 |

切换前以**完整迁移名**核对目标库的 `django_migrations`，因为旧的 `0070_multitenancy` 也有同编号的历史名称。每组旧迁移应当全部未应用，或全部已应用。下面的检查只读取当前配置指向的数据库，在部分应用时会退出并列出缺失项。

```bash
python manage.py shell <<'PY'
from importlib import import_module

from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

applied = MigrationRecorder(connection).applied_migrations()
for name in (
    "0071_tenant_node_management",
    "0077_run_admission_and_dispatch",
    "0087_protected_run_delivery_and_preprocessing",
):
    old = set(import_module(f"lens.migrations.{name}").Migration.replaces)
    present = old.intersection(applied)
    print(f"{name}: {len(present)}/{len(old)}")
    if present and present != old:
        missing = ", ".join(key[1] for key in sorted(old - present))
        raise SystemExit(f"Partial migration group: {name}; missing: {missing}")
PY
```

如果某组仅应用了一部分，先用保留原迁移文件的版本完成该组，再切换到合并版本。不要用 `--fake` 跳过数据操作或约束。

切换前用 `python manage.py migrate --plan` 检查计划：主分支旧库会执行多租户迁移及三个新组；已完整应用到旧 0086 的库只执行最后一组 Lens 迁移；原先已完整应用到旧 0089 的库无新增操作。切换后用 `python manage.py migrate --check` 确认没有待应用迁移。协议保护迁移不可反向执行；回退应用镜像时保留数据库迁移。

2026-11-26 在隔离 PostgreSQL 中验证了新建、从主分支升级、从旧 0086 升级三条路径，最终表结构都与原 19 个迁移逐步执行的结果一致；切换已完整应用旧 0089 的数据库时无待执行迁移。SQLite 新建也通过。以旧 0088 为例验证了预检能拦截只应用 2/3 的最后一组。共享开发库同期只读核对为 **6/6、10/10、0/3**，未执行迁移；其他环境需各自预检。

合并前测试清理移除了旧的独立批量 API 测试配置及六条用例：它们绕开现有租户路由，且使用不具备当前操作权限的测试身份。通知渠道与模型批量操作改由真实路由的租户回归覆盖；隔离 PostgreSQL 定向 **106 项**、SQLite Django **72 项**及 pytest **1 项**通过。前端移除了两条只匹配旧 CSS 字面值和类名的断言，视觉证据见 [原型验收矩阵](prototype-acceptance-matrix.md)。
