# AGENTS.md

Guidance for coding agents working in the SourceLens repository. Review rules
live in `PR_WORKFLOW.md`; product specifications live in `docs/`.

## 项目概述

SourceLens 由三个运行单元组成：

- `backend/` — Django REST API、认证/权限、Assistant/Session/Run、数据源、AI Gateway、自动化与报告、任务调度
- `frontend/` — Vue 3 + Vite 前端（聊天、运行记录、共享问答、租户与平台管理台）
- `lensnode/` — 独立执行节点，经 WebSocket 连接控制面，运行 Deep Agents / Codex ACP、Skills、MCP、文档转换与数据源同步

其他目录：`docs/`（规格与运维文档）、`skills/`（`engineering-report` 参考 Skill 包）、`scripts/`（部署与检查脚本）、`docker/`（镜像与 nginx 配置）、`plugins/`（内置插件清单）。

## 常用命令

### Docker 本地开发

```bash
devctl up                          # 启动或切换单栈（推荐；源码热挂载）
scripts/test-dev.sh [test labels]  # 用实际挂载源码在容器内跑 Django 测试
devctl test TARGET -- python manage.py test ...
docker compose -f docker-compose.dev.yml up -d   # 直接使用 Compose
# Web: http://localhost:8000
# API docs: http://localhost:8000/swagger/
# Celery monitor (Flower): http://localhost:5555
```

热加载行为按服务区分：

| 服务 | 容器名 | 代码改动后 | 说明 |
|---|---|---|---|
| `backend-api` | `sourcelens-api-dev` | 自动重载 | 改动 Python 代码后 API 自动重启（Django runserver） |
| `backend-worker` | `sourcelens-worker-dev` | 必须重启 | Celery worker 不热加载 |
| `backend-scheduler` | `sourcelens-scheduler-dev` | 按需重启 | Celery Beat，调度/任务代码改动后重启 |
| `lensnode` | `sourcelens-lensnode-dev` | 必须重启 | 挂载的 `lensnode/lensnode` 是只读代码，不热加载 |

新增 migration 后需要重启 api 让 `sourcelens_init` 执行迁移：`docker restart sourcelens-api-dev`。worker / scheduler / lensnode 代码改动后用 `docker restart ...` 或 `devctl up` 重建。

`devctl` 约定：所有 worktree 共享 PostgreSQL、Redis、运行时数据和端口；切换源码不回滚数据库。`main` 指主 Git checkout 而不是某个分支名；主 checkout 持有 `.env.dev`、路由、运行时数据和前端依赖。依赖变化用 `devctl up --build`；`devctl down` / `devctl clean` 保留基础设施、数据与 worktree；`devctl status` / `devctl list` 显示实际挂载源码。

### 后端测试与代码质量

```bash
scripts/test-dev.sh lens.tests.test_api         # 容器内 Django runner（会校验实际挂载源码）
devctl test TARGET -- python manage.py test ... # 多 worktree 场景
python backend/manage.py test                   # 直接使用 manage.py（部分测试，需本地环境）
cd backend && pytest                            # 配置见 backend/pytest.ini
python -m unittest scripts.test_migration_policy scripts.test_deployment_config scripts.test_devctl scripts.test_release_notes
```

- Python 代码风格统一 120 列：`black` / `isort` 配置在根 `pyproject.toml`，`flake8` 配置在根 `pyproject.toml` 与 `backend/.flake8`。
- 迁移审查脚本：`python scripts/check_migration_policy.py --base <target> --head <head>`（PR 检查 workflow 也执行）。

### Django 管理命令

```bash
python backend/manage.py migrate
python backend/manage.py register_periodic_tasks   # 注册所有定时任务
python backend/manage.py createsuperuser
```

### 前端

```bash
cd frontend
npm install
npm run dev            # 开发服务器（Vite，端口 3000）
npm run build          # 生产构建
npm run test:unit      # node --test，frontend/tests
npm run lint:check     # 只读 ESLint（不修改文件）
npm run lint           # ESLint --fix
npm run test:e2e       # Playwright E2E
```

前端镜像由 `frontend/Dockerfile` 构建；根 `Dockerfile` 只构建后端镜像。CI 构建四个镜像：`sourcelens-backend`、`sourcelens-frontend`、`sourcelens-lensnode`、`sourcelens-lensnode-acp`。

### LensNode 依赖与测试

`lensnode/` 基于 `deepagents`（精确 pin）+ `langchain` 栈运行 agent loop。运行时契约由 lensnode 自己拥有：

- 必需中间件在 `lensnode/agent_runtime/assembly.py` 显式挂载：主 agent 与 general-purpose subagent 都显式加 `TodoListMiddleware`（`CapabilityBoundaryMiddleware` 的初始计划门禁依赖 `write_todos`）。
- 行为与工具规范由 `system_prompts.py::_agent_operating_guidance()` 注入；不要依赖上游 `BASE_AGENT_PROMPT` 或中间件默认 `system_prompt`。

升级 `deepagents`：放宽 `lensnode/pyproject.toml` 中 `langchain*` 上界 → `uv lock` / `uv sync` → 跑 `lensnode/tests/test_runtime_contract.py` 与全量测试。测试不在 CI 运行，需在 `lensnode/` 下手动执行 `.venv/bin/python -m pytest` 或 `uv run pytest`。

## 架构概览

### Django 应用结构（backend/）

每个 Django app 尽量自包含：拥有自己的 models、views、serializers、services、migrations、periodic_tasks 和 tests；跨 app 回归测试放在 `backend/tests/`。

主要 App：`accounts/`（认证、JWT、OAuth、租户成员与角色）、`lens/`（助手、会话、Run、数据源、自动化、报告、Skills/Plugins 管理）、`core/`（配置、URL、Celery、分页、中间件、启动初始化）。

共享基础设施（`backend/core/`）：

- `settings/` — Django 配置分片（base.py、database.py、celery.py、rest.py、swagger.py、accounts.py、cache.py 等）
- `urls.py` — 根路由，mount accounts、lens、agentcore API 与 Swagger
- `celery.py` — Celery app 配置，`autodiscover_tasks()` 加载各 app 的 `tasks.py`
- `periodic_registry.py` — 定时任务注册器，各 app 的 `periodic_tasks.register_periodic_tasks()` 写入 django_celery_beat
- `management/commands/sourcelens_init.py` — 容器启动初始化

### agentcore 包

agentcore 作为独立包安装并挂载为 Django app：

| 包 | 最低版本 | INSTALLED_APPS | 路由前缀 | 功能 |
|---|---|---|---|---|
| `agentcore-metering` | `0.4.0` | `agentcore_metering.adapters.django` | `/api/v1/admin/` | LLM 和决策模型管理、调用及用量追踪 |
| `agentcore-task` | `0.1.0` | `agentcore_task.adapters.django` | `/api/v1/tasks/` | 统一任务管理 |
| `agentcore-notifier` | `0.1.0` | `agentcore_notifier.adapters.django` | `/api/v1/admin/notifications/` | 飞书通知 |

### 定时任务机制（Celery Beat）

- Task 发现：`core/celery.py` 调用 `app.autodiscover_tasks()`。
- Periodic Task 注册：各 app 的 `periodic_tasks.register_periodic_tasks()` 通过 `register_periodic_tasks` 命令写入数据库；**现有记录不会被覆盖**，以保留运维人员在数据库中的自定义修改。
- 容器启动：`docker/entrypoint.sh` 在 api 容器（`gunicorn`/`wsgi-gunicorn`/`development` 命令）先运行 `python manage.py sourcelens_init`，按顺序执行 migrate → 确保超级用户 → 确保默认 LensNode → `register_periodic_tasks`（软失败不阻断启动）→ collectstatic，然后启动服务。默认 `gunicorn` 分支启动 **Uvicorn ASGI**（`ASGI_SERVER=daphne` 可切换 Daphne）；`wsgi-gunicorn` 才启动 gunicorn WSGI。celery-beat 容器使用 DatabaseScheduler 从数据库读取调度。

### API 层

- REST Framework + drf-spectacular（OpenAPI schema、Swagger UI、ReDoc）
- 认证：dj-rest-auth (JWT) + django-allauth (OAuth Google) + allauth headless API
- 国际化：Django i18n，中文（zh-hans）和英文（en），`LanguageCodeMappingMiddleware` 映射 Accept-Language
- 时区：所有数据存储为 UTC，前端负责用户本地时区转换

### 前端（frontend/）

- Vue 3 + Vite + Composition API + `<script setup>`
- Pinia、Vue Router、vue-i18n、Tailwind CSS
- E2E：Playwright（`playwright.config.cjs`）

## 编码规范

- **响应语言**：解释用中文，代码注释用英文。
- **GitHub 内容一律英文**：commit message、PR 标题与正文、issue、PR/review 评论等使用英文；与用户的对话问答用中文。
- **注释规则**：无行内注释，注释写在代码块上方；类和函数使用 docstring（triple quotes）。
- **行宽**：每行最多 120 字符（black / isort / flake8 统一 120）。
- **Import 结构**：三段式（stdlib → third-party → local app），段内按字母排序。
- **业务逻辑位置**：放在 models、serializers、services 中，views 只处理请求。
- **Django/DRF**：优先使用 CBV（复杂逻辑）和 DRF 内置功能，不手写原始 SQL。
- **调试用 print**：避免使用，用 logging 代替。

## 部署编排选择（三选一）

| 文件 | 场景 | project 名 | 起停方式 | 镜像 | 零停机 |
|---|---|---|---|---|---|
| `docker-compose.dev.yml` | 开发 | `sourcelens-dev` | 裸 `docker compose -f … up -d` | 源码构建 + 热挂载 | 否 |
| `docker-compose.standalone.yml` | 生产 · 简单单实例 | `sourcelens` | 裸 `docker compose -f … up -d` | 拉发布镜像（无源码挂载） | 否 |
| `docker-compose.yml` | 生产 · 零停机 | `sourcelens` | `scripts/install.sh`（蓝绿） | 拉发布镜像 | 是 |

**铁律：dev 与 prod 必须用不同的 compose project 名。** 每个 compose 文件都显式设顶层 `name:`（dev 为 `sourcelens-dev`，生产为 `sourcelens`），绝不依赖目录名默认值——否则共享同一 project 命名空间与同名 `postgresql`/`redis` 服务键，可能互顶重建容器。生产两份共享 `sourcelens`（同一单例库数据），只跑其一。隔离测试生产栈用 `COMPOSE_PROJECT_NAME=sourcelens-verify`。以上约束由 `scripts/test_deployment_config.py` 机械检查。

- 想 `docker compose up` 一把起、不要零停机 → `docker-compose.standalone.yml`（单 `backend-api` + `docker/nginx/default.standalone.conf`，无 profiles、无 upstream 运行时状态）。
- 要零停机 → 蓝绿方案；`docker-compose.yml` 不能用裸 `docker compose up -d` 起（API/UI 是 profiled 服务，nginx 依赖运行时 `upstream.conf`），必须用 `install.sh`。

## 零停机部署 (Blue/Green)

单生产主机、无 k8s/Swarm。API/UI 各有 blue、green 两份，同一时刻只有一个颜色在 nginx 流量路径上。升级时先起空闲色、健康门控、原子切换 nginx（`nginx -s reload`），观察后退役旧色；回滚是切回另一色。

改动部署脚本或 nginx 配置时，验证单飞锁、健康门控、切流失败回退、运行时状态落盘和旧版本回滚；切流前确保 worker/LensNode 与新旧 API 均兼容。

### 命令

- 安装 / 升级：`scripts/install.sh <tag>`（`--local [tag]` 用本地工作树构建，跳过远程拉取）。首装与升级同路径。CI（`.github/workflows/build_and_deploy.yml`）在服务器上引导并运行它。

```bash
# 首次安装 / 每次升级（仓库位于 oneprolabs/sourcelens）：
curl -fsSL https://raw.githubusercontent.com/oneprolabs/sourcelens/<tag>/scripts/install.sh \
    -o install.sh && chmod +x install.sh && ./install.sh <tag>
# 默认端口: HTTP 10080, HTTPS 10443
```

- 日常运维：`scripts/sourcelensctl.sh {status|restart-workers|rollback|rollback-full}`。与 install.sh 共享单飞锁与 `scripts/lib/deploy-common.sh`；`rollback` 不做 pull/build/migrate，只在目标色镜像仍在本地时可用。

### 关键约束

- **nginx 按整目录挂载**：`docker/nginx/conf.d/` 整个目录 bind-mount（`./docker/nginx/conf.d:/etc/nginx/conf.d`），不是单文件。切流原子改写 `upstream.conf`（换 inode）；单文件挂载会钉死旧 inode。由 `scripts/test_deployment_config.py` 检查挂载类型。
- **运行时状态不提交**：`.active_color`、`.rollback_version`、`docker/nginx/conf.d/upstream.conf` 由 install.sh 首次从 `docker/nginx/upstream.conf.default` 引导/切换时写入，`.gitignore` 已忽略，切勿提交或被 install 覆盖。`.rollback_version` 记录被退役旧色的镜像版本，供 `sourcelensctl.sh rollback` 重建旧镜像（非 `:latest`）。由 `scripts/test_deployment_config.py` 检查。
- **install.sh 是唯一支持的零停机起停入口**：blue/green 服务之间不写 `depends_on`（profiled 服务被非 profiled 服务引用会破坏不带 `--profile` 的 compose 校验），起停顺序由脚本命令式掌控；测试检查无服务依赖 profiled 服务。
- **lensnode 经 nginx 寻址**：`LENSNODE_SERVER_URL=http://nginx:80`，始终打到 active 色，切换时靠重连过渡。

### 迁移必须 expand/contract 安全

观察窗内旧色仍在对切换后的库表结构提供服务。同一发布里既删/改列或收紧约束、又上线不再使用它的代码，会打挂旧色。此类变更必须拆成两个发布：先加、双写/兼容，下个版本再删。迁移文件名、依赖与分支图由 `scripts/check_migration_policy.py` 检查。

## 安全与配置

- 不提交 `.env`、secrets、证书；从 `env.sample` 复制创建。
- 生产使用 PostgreSQL（推荐）；开发默认可用 SQLite（`DB_ENGINE`），Docker dev 栈使用 PostgreSQL。
- `docker/nginx/certs/` 和云厂商配置发布前需审查。
