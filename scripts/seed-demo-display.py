#!/usr/bin/env python3
"""Populate only the current SourceLens Docker development stack with demo records."""

import json
import subprocess
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from secrets import token_urlsafe
from uuid import NAMESPACE_URL, uuid5

CONTAINER = "sourcelens-api-dev"
PREFIX = "display-demo-"
DOMAIN = "sourcelens-demo.invalid"
MARK = "【演示】"
TEAMS = (
    ("nebula", "星云研发中心", 36, 27, "active"),
    ("harbor", "海港客户支持", 14, 9, "active"),
    ("lotus", "青荷交付团队", 8, 5, "active"),
    ("cedar", "雪松产品工作室", 4, 3, "active"),
    ("aurora", "极光移动团队", 4, 3, "active"),
    ("compass", "罗盘运营中心", 4, 3, "active"),
    ("orchard", "果园设计实验室", 3, 2, "active"),
    ("beacon", "灯塔运维平台", 3, 2, "active"),
    ("atlas", "图谱数据团队", 3, 2, "active"),
    ("banyan", "榕树商务团队", 3, 2, "active"),
    ("agave", "龙舌兰物流中心", 4, 3, "active"),
    ("quartz", "石英采购中心", 3, 2, "active"),
    ("reef", "珊瑚质量保障", 3, 3, "active"),
    ("fern", "蕨类架构工作室", 3, 2, "active"),
    ("valley", "峡谷基础设施", 4, 3, "active"),
    ("brook", "溪流培训中心", 3, 2, "active"),
    ("dune", "沙丘市场研究", 3, 2, "active"),
    ("pine", "青松财务共享", 3, 2, "active"),
    ("willow", "柳岸内容运营", 3, 2, "active"),
    ("bridge", "云桥出海运营、产品交付与客户知识协作联合工作空间", 3, 2, "active"),
    ("amber", "琥珀项目组", 3, 2, "suspended"),
    ("glacier", "冰川仓储试点", 2, 1, "suspended"),
    ("tide", "潮汐新业务试点", 2, 0, "pending"),
    ("moss", "苔原文档试点", 1, 0, "pending"),
    ("horizon", "远山国际客户体验", 3, 2, "active"),
    ("sprout", "新芽空工作空间", 0, 0, "active"),
)
TOPICS = (
    "研发知识库",
    "发布排查",
    "产品文档",
    "客户问题",
    "流程指南",
    "值班交接",
    "项目复盘",
    "数据字典",
    "合规问答",
    "入职导航",
    "运营日报",
    "接口规范",
)
PEOPLE = (
    "陈小满",
    "林栖",
    "许知远",
    "叶四月",
    "韩之夏",
    "段明溪",
    "周行舟",
    "罗远山",
    "吴星河",
    "唐青禾",
    "何雨澄",
    "邵云舒",
)
SOURCES = (
    ("产品手册", "active", "synced"),
    ("交付验收资料", "active", "synced"),
    ("客户常见问题", "active", "waiting"),
    ("旧版操作指南", "disabled", "waiting"),
    ("接口与错误码", "active", "failed"),
)


def run_on_host():
    """Require the named Compose project and the current worktree mount."""

    info = json.loads(subprocess.check_output(["docker", "inspect", CONTAINER], text=True))[0]
    labels = info["Config"]["Labels"]
    backend = Path(__file__).resolve().parents[1] / "backend"
    source = next((m["Source"] for m in info["Mounts"] if m["Destination"] == "/opt/backend"), None)
    if (
        not info["State"]["Running"]
        or labels.get("com.docker.compose.project") != "sourcelens-dev"
        or labels.get("com.docker.compose.service") != "backend-api"
        or not source
        or Path(source).resolve() != backend
    ):
        sys.exit("Run ./devctl up from this worktree before seeding the shared development stack.")
    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "-w",
            "/opt/backend",
            CONTAINER,
            "python",
            "-c",
            'import os, sys; os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings"); '
            'exec(compile(sys.stdin.buffer.read(), "seed-demo-display.py", "exec"), {"__name__": "in_dev"})',
        ],
        input=Path(__file__).read_bytes(),
        check=True,
    )


def seed():
    """Create uniquely named display records atomically without replacing existing data."""

    import django

    django.setup()
    from agentcore_metering.adapters.django.models import LLMUsage
    from agentcore_task.adapters.django.models import TaskExecution
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.contrib.auth.hashers import make_password
    from django.contrib.auth.models import Group
    from django.db import transaction
    from django.utils import timezone

    from accounts.models import Profile, Tenant, TenantGroup, TenantMembership
    from lens.evaluation.models import EvaluationCase, EvaluationDataset, EvaluationResult, EvaluationRun
    from lens.evaluation.revisions import record_dataset_revision
    from lens.evaluation.scoring import DEFAULT_METRICS, EVALUATION_SCORING_VERSION, aggregate_results
    from lens.models import (
        Assistant,
        AssistantAccess,
        AssistantDataSourceBinding,
        DataSource,
        DataSourceItem,
        LLMUsageScope,
        Message,
        Run,
        RunStep,
        RunTraceEvent,
        Session,
        SharedQA,
    )

    db = settings.DATABASES["default"]
    if db["ENGINE"] != "django.db.backends.postgresql" or db["HOST"] != "postgresql":
        sys.exit("The development API must point to its Compose PostgreSQL service before seeding.")

    users = get_user_model().objects
    now = timezone.now()
    changes = []
    counts = {}
    share_ids = []

    def ensure(model, defaults=None, **key):
        instance, added = model.objects.get_or_create(defaults=defaults, **key)
        if added:
            changes.append(model.__name__)
        return instance, added

    def ensure_owned(instance, tenant):
        if instance.tenant_id != tenant.pk:
            raise ValueError(f"Display fixture identity belongs to a different tenant: {instance!s}")

    def record_demo_usage(tenant, key, timestamp, values):
        """Preserve the timestamps and immutable scope of previously seeded rows."""
        usage, added = ensure(LLMUsage, values, id=uuid5(NAMESPACE_URL, f"{DOMAIN}/{tenant.slug}/{key}"))
        if added:
            LLMUsage.objects.filter(pk=usage.pk).update(created_at=timestamp)
            ensure(LLMUsageScope, tenant=tenant, usage=usage)
        elif not LLMUsageScope.objects.filter(usage=usage, tenant=tenant).exists():
            raise ValueError(f"Display fixture metering identity is already in use: {usage.pk}")

    def create_model_usage(tenant, members, size):
        """Record fictional, tenant-scoped metering without calling a model."""
        models = (
            "demo-knowledge-qa-v2",
            "demo-customer-support-lite",
            "demo-cross-region-customer-support-and-product-documentation-extended-context-v2026-11-28",
        )
        for index in range(size):
            timestamp = now - timedelta(hours=2 + index * 3)
            prompt = 478 + index * 41
            completion = 170 + index * 13 if index % 4 else 0
            streaming = bool(completion and index % 2)
            started = timestamp - timedelta(milliseconds=840 + index * 115)
            record_demo_usage(
                tenant,
                f"model-usage/{index + 1}",
                timestamp,
                {
                    "user": members[index % min(4, len(members))],
                    "model": models[(index + 2) % len(models)],
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "total_tokens": prompt + completion,
                    "cost": (None, Decimal("0.0031"), Decimal("0.0000"), Decimal("0.0275"))[index % 4],
                    "cost_currency": "EUR" if index % 4 == 3 else "USD",
                    "success": bool(completion),
                    "started_at": started,
                    "is_streaming": streaming,
                    "first_chunk_at": started + timedelta(milliseconds=320) if streaming else None,
                },
            )

    def create_model_failover(tenant, member, examples):
        """Write offline samples with the same metadata as recorded failovers."""
        names = ("demo-failover-primary", "demo-failover-backup")
        refs = [str(uuid5(NAMESPACE_URL, f"{DOMAIN}/{tenant.slug}/{name}")) for name in names]
        for scenario, (reason, recovered) in enumerate(examples):
            prefix = f"model-failover/{scenario}"
            call_id = uuid5(NAMESPACE_URL, f"{DOMAIN}/{tenant.slug}/{prefix}").hex
            for index, name in enumerate(names):
                timestamp = now - timedelta(minutes=20 + scenario * 8, seconds=8 * (1 - index))
                success = recovered if index else reason == "empty_response"
                duration = 6.4 if index else 3.2
                record_demo_usage(tenant, f"{prefix}/{index}", timestamp, {
                    "user": member,
                    "model": name,
                    "success": success,
                    "prompt_tokens": 480,
                    "completion_tokens": 120 if index and success else 0,
                    "total_tokens": 600 if index and success else 480,
                    "started_at": timestamp - timedelta(seconds=duration),
                    "metadata": {
                        "model_call_id": call_id,
                        "primary_model_ref": refs[0],
                        "selected_model_ref": refs[index],
                        "fallback_attempt": index,
                        "fallback_reason": reason if index else None,
                    },
                })

    def create_file_catalog(source):
        """Seed a local manifest so the demo exercises the real file catalog API."""
        if source.source_type != "upload" or source.lensnode_id is not None:
            return

        key = f"datasources/{source.uuid}/items/display-demo-handbook"
        root = Path(settings.MEDIA_ROOT) / key
        files = (
            ("README.md", "synced", "success"),
            ("docs/getting-started.md", "synced", "success"),
            ("docs/api/authentication-and-service-account-rotation-guide.md", "synced", "success"),
            ("docs/api/error-codes.md", "failed", "not_converted"),
            ("docs/deploy.md", "missing", "not_converted"),
            ("docs/quick-reference.md", "synced", "skipped"),
        )

        def write_sample(path, content):
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                with destination.open("x", encoding="utf-8") as stream:
                    stream.write(content)
            except FileExistsError:
                pass

        for path, sync, conversion in files:
            if sync == "synced":
                write_sample(path, f"# {Path(path).stem}\n\nFictional SourceLens display example.\n")
                write_sample(f"{path}.sourcelens/meta.json", json.dumps({"conversion": {"status": conversion}}))
        write_sample("manifest.json", json.dumps({
            "items": [{"local_path": path, "status": sync} for path, sync, _ in files],
        }))
        ensure(DataSourceItem, {"name": "演示手册", "source_type": "upload"}, datasource=source, storage_key=key)

    def create_file_catalog_history(source, owner):
        """Add terminal history without dispatching tasks or emitting alerts."""
        if source.source_type != "upload" or source.lensnode_id is not None:
            return
        prefix = f"{PREFIX}handbook-conversion-{source.uuid}-"
        existing = set(TaskExecution.objects.filter(task_id__startswith=prefix).values_list("task_id", flat=True))
        examples = (
            ("SUCCESS", {"conversion_summary": {"converted": 15, "failed": 0}}),
            ("FAILURE", {"error": "DEMO_DOCUMENT_PARSE_FAILED"}),
            ("SUCCESS", {"conversion_summary": {"converted": 7, "failed": 2, "skipped": 1}}),
            ("REVOKED", {}),
            *(("SUCCESS", {"conversion_summary": {"converted": count}}) for count in range(4, 12)),
        )
        rows = []
        for index, (status, details) in enumerate(examples):
            task_id = f"{prefix}{index:02d}"
            if task_id in existing:
                continue
            started = now - timedelta(days=index + 2)
            rows.append(TaskExecution(
                task_id=task_id,
                task_name=f"datasource_convert:{source.name}",
                module="lens_datasource_conversion",
                status=status,
                started_at=started,
                finished_at=started + timedelta(seconds=42),
                created_by=owner,
                metadata={"datasource_uuid": str(source.uuid), "trigger": "manual", **details},
            ))
        if rows:
            TaskExecution.objects.bulk_create(rows)
            for row in rows:
                row.created_at = row.started_at
            TaskExecution.objects.bulk_update(rows, ["created_at"])
            changes.extend("TaskExecution" for _ in rows)
        counts["handbook_conversion_tasks"] = len(existing) + len(rows)

    def create_evaluation_samples(tenant, owner, assistants, team_index):
        """Seed saved evaluations without submitting any work for dispatch."""
        samples = (
            ("知识库问答回归集", "active", 12, (4, 1)),
            ("交付验收准确率", "active", 8, (3,)),
            ("客服常见问题核对", "active", 6, (3,)),
            ("移动端发布排障", "draft", 0, ()),
            ("内部流程与权限口径", "active", 5, ()),
            ("旧版产品手册回归", "archived", 4, ()),
            ("跨语言客户支持与例外场景覆盖", "active", 3, ()),
            ("新成员培训文档问答", "active", 2, ()),
        )
        for index, (name, status, size, batch_failures) in enumerate(samples[: (8, 3, 1)[team_index]]):
            assistant = assistants[index % 3]
            key = f"{DOMAIN}/{tenant.slug}/evaluation/{index + 1}"
            dataset, added = ensure(
                EvaluationDataset,
                {
                    "assistant": assistant,
                    "name": MARK + name,
                    "status": status,
                    "created_by": owner,
                    "config_snapshot": {"display_demo": True},
                },
                uuid=uuid5(NAMESPACE_URL, key),
            )
            ensure_owned(dataset, tenant)
            if dataset.config_snapshot.get("display_demo") is not True or dataset.assistant_id != assistant.pk:
                raise ValueError(f"Display fixture dataset identity is already in use: {dataset.pk}")
            if not added:
                continue
            EvaluationDataset.objects.filter(pk=dataset.pk).update(created_at=now - timedelta(days=4 + index))
            cases = []
            for n in range(size):
                topic = TOPICS[(n + index + team_index) % len(TOPICS)]
                case, _ = ensure(
                    EvaluationCase,
                    {
                        "dataset": dataset,
                        "input": f"新同事在哪里查看{topic}，如何核对适用范围和最新维护日期？",
                        "expected_answer": f"打开团队知识库的「{topic}」，查看页首的适用范围和维护日期。",
                        "expected_facts": ["团队知识库", "适用范围", "维护日期"],
                        "tags": ["知识库", "常见问题" if n % 2 else "回归"],
                    },
                    uuid=uuid5(NAMESPACE_URL, f"{key}/case/{n}"),
                )
                if case.dataset_id != dataset.pk:
                    raise ValueError(f"Display fixture case identity is already in use: {case.pk}")
                cases.append(case)
            revision = record_dataset_revision(dataset)
            for n, failures in enumerate(batch_failures):
                timestamp = now - timedelta(days=3 - n, minutes=index * 6)
                batch, added = ensure(
                    EvaluationRun,
                    {
                        "dataset": dataset,
                        "requested_by": owner,
                        "status": EvaluationRun.Status.COMPLETED,
                        "total_cases": size,
                        "completed_cases": size,
                        "started_at": timestamp,
                        "finished_at": timestamp + timedelta(minutes=2),
                        "config_snapshot": {
                            "label": f"{MARK}{'第二轮回归' if n else '首轮基线'}",
                            "dataset": {"name": dataset.name, "version": dataset.version, "revision": revision.revision},
                            "metrics": list(DEFAULT_METRICS),
                            "scoring_version": EVALUATION_SCORING_VERSION,
                            "platform_version": "display-demo",
                            "case_expectations": {case["uuid"]: case for case in revision.cases},
                        },
                    },
                    uuid=uuid5(NAMESPACE_URL, f"{key}/batch/{n}"),
                )
                if not added:
                    raise ValueError(f"Display fixture batch identity is already in use: {batch.pk}")
                results = []
                for position, case in enumerate(cases):
                    passed = position >= failures
                    failed_metrics = set() if passed else {"answer_correctness", "evidence_verified"}
                    scores = {}
                    issues = []
                    for metric in DEFAULT_METRICS:
                        name = metric["name"]
                        metric_passed = name not in failed_metrics
                        scores[name] = {
                            "score": float(metric_passed),
                            "passed": metric_passed,
                            "category": metric["category"],
                            "weight": metric["weight"],
                            "threshold": metric["threshold"],
                        }
                        if not metric_passed:
                            issues.append({"code": f"{name}_below_threshold", "metric": name})
                    result, _ = ensure(
                        EvaluationResult,
                        {
                            "output_snapshot": (
                                case.expected_answer if passed else "请联系维护团队，演示回答未找到对应知识库条目。"
                            ),
                            "scores": scores,
                            "passed": passed,
                            "issues": issues,
                            "judge_evidence": {"status": "not_configured"},
                            "evidence_restricted": False,
                        },
                        evaluation_run=batch,
                        case=case,
                    )
                    results.append(result)
                summary = aggregate_results(results, DEFAULT_METRICS)
                EvaluationRun.objects.filter(pk=batch.pk).update(
                    created_at=timestamp,
                    updated_at=batch.finished_at,
                    aggregate_score=summary["aggregate_score"],
                    coverage=summary["coverage"],
                    passed_cases=summary["passed_cases"],
                    failed_cases=summary["failed_cases"],
                )

    def create_data_access_samples(tenant, owner):
        """Provide populated and empty knowledge access views in the same tenant."""
        sources = []
        for key, label, source_type, state in (
            ("handbook", "客户手册", "git", {"last_synced_at": now - timedelta(days=1)}),
            ("runbooks", "值班手册", "git", {"last_error": "演示：上次同步失败。"}),
            ("templates", "交付模板", "git", {}),
            ("workspace", "协作目录", "managed_workspace", {"availability_status": "unavailable"}),
        ):
            source, _ = ensure(
                DataSource,
                {"source_type": source_type, "sync_policy": {"mode": "manual"}, **state},
                tenant=tenant,
                name=MARK + label,
            )
            sources.append((key, source))

        for key, label in (("source-states", "知识库同步状态助手"), ("source-empty", "尚未关联知识库助手")):
            assistant, added = ensure(
                Assistant,
                {
                    "tenant": tenant,
                    "owner_user": owner,
                    "name": MARK + label,
                    "capability": "knowledge_qa",
                    "visibility": "tenant",
                },
                slug=f"{tenant.slug}-{key}",
            )
            ensure_owned(assistant, tenant)
            if added and key == "source-states":
                for mount, source in sources:
                    ensure(AssistantDataSourceBinding, assistant=assistant, datasource=source, mount_name=mount)

    def create_assistant_directory_samples(tenant, members, assistants):
        """Cover directory filters and direct member grants with fictional records."""

        children = [
            assistant
            for assistant in assistants
            if assistant.status == Assistant.Status.ACTIVE
            and assistant.is_enabled
            and not assistant.is_system
            and assistant.routing_mode == Assistant.Mode.DIRECT
            and assistant.visibility == Assistant.Visibility.TENANT
        ][:2]
        samples = [
            (
                "directory-public",
                "公开服务指引助手",
                Assistant.Visibility.PUBLIC,
                Assistant.Mode.DIRECT,
                False,
            ),
            (
                "directory-private",
                "指定成员工作台助手",
                Assistant.Visibility.PRIVATE,
                Assistant.Mode.DIRECT,
                True,
            ),
        ]
        if children:
            samples.append(
                (
                    "directory-smart",
                    "跨资料协作助手",
                    Assistant.Visibility.TENANT,
                    Assistant.Mode.SMART,
                    True,
                )
            )
        for key, label, visibility, mode, enabled in samples:
            assistant, added = ensure(
                Assistant,
                {
                    "tenant": tenant,
                    "owner_user": members[1],
                    "name": MARK + label,
                    "description": "用于验证助手目录、访问范围和详情界面的虚构助手。",
                    "visibility": visibility,
                    "routing_mode": mode,
                    "is_enabled": enabled,
                },
                slug=f"{tenant.slug}-{key}",
            )
            ensure_owned(assistant, tenant)
            if added and visibility == Assistant.Visibility.PRIVATE:
                AssistantAccess.objects.create(assistant=assistant, user=members[2], granted_by=members[0])
            if added and mode == Assistant.Mode.SMART:
                assistant.collaboration_members.add(*children)

    def create_history_trace(session, status, outcome, question_text):
        """Fill an untouched original demo Run with a deterministic, closed trace."""

        run = (
            Run.objects.select_for_update(of=("self",))
            .filter(
                tenant_id=session.tenant_id,
                session=session,
                input_message__content=question_text,
                retry_of_run__isnull=True,
                status=status,
                outcome=outcome,
            )
            .order_by("pk")
            .first()
        )
        if not run or not run.started_at or not run.finished_at or run.trace_events.exists():
            return
        if run.finished_at - run.started_at != timedelta(seconds=14):
            return
        failed = status == Run.Status.FAILED
        events = (
            (0, "run.started", "demo-run", "", {}),
            (100, "user.message", "", "demo-run", {"content": question_text}),
            (500, "model.started", "demo-model", "demo-run", {"model": "demo-model"}),
            (
                8400,
                "model.completed",
                "demo-model",
                "demo-run",
                {
                    "model": "demo-model",
                    "usage": {"input_tokens": 1420, "output_tokens": 264, "total_tokens": 1684},
                },
            ),
            (8500, "tool.started", "demo-search", "demo-run", {"name": "search_demo_docs"}),
            (
                13100,
                "tool.failed" if failed else "tool.completed",
                "demo-search",
                "demo-run",
                {
                    "name": "search_demo_docs",
                    "ok": not failed,
                    **({"error": "演示：未找到所需资料。"} if failed else {"result_count": 3}),
                },
            ),
            (
                14000,
                "run.failed" if failed else "run.completed",
                "demo-run",
                "",
                {
                    "error": run.error,
                    "outcome": outcome,
                },
            ),
        )
        created = RunTraceEvent.objects.bulk_create(
            [
                RunTraceEvent(
                    tenant_id=run.tenant_id,
                    run=run,
                    event_id=uuid5(NAMESPACE_URL, f"{DOMAIN}/{session.uuid}/trace/{sequence}"),
                    sequence=sequence,
                    timestamp=run.started_at + timedelta(milliseconds=elapsed),
                    event_type=event,
                    call_id=call,
                    parent_call_id=parent,
                    payload=payload,
                )
                for sequence, (elapsed, event, call, parent, payload) in enumerate(events, 1)
            ]
        )
        changes.extend("RunTraceEvent" for _ in created)

    def create_history(tenant, user, assistant, days, number, result="completed", *, with_trace=False):
        key = f"{DOMAIN}/{tenant.slug}/{days}/{number}"
        topic = TOPICS[(days + number) % len(TOPICS)]
        question_text = f"在哪里可以找到最新的{topic}？"
        answer_text = f"这是用于界面展示的示例回答。请在团队知识库查看「{topic}」，并核对文档的更新日期和适用范围。"
        status, outcome, error = Run.Status.DONE, Run.Outcome.COMPLETED, ""
        duration = timedelta(seconds=14)
        usage = None
        if result == "failed":
            status, outcome, error = Run.Status.FAILED, "", "演示：未能检索到所需资料。"
            question_text, answer_text = f"今年的{topic}在哪里归档？", ""
        elif result == "partial":
            outcome = Run.Outcome.PARTIAL
            question_text = f"{topic}的提交步骤和审批周期分别是什么？"
            answer_text = f"请先在团队知识库提交「{topic}」申请。演示资料中没有找到审批周期。"
        elif result == "awaiting_user_input":
            status, outcome = Run.Status.AWAITING_USER_INPUT, ""
            question_text = f"请列出{topic}的变更。"
            answer_text = "请补充要对比的版本号或日期范围。"
        elif result == "cancelled":
            status, outcome = Run.Status.CANCELLED, ""
            question_text = f"请汇总{topic}最近三个版本的变更，并按负责人整理。"
            answer_text = ""
            duration = timedelta(seconds=76 + number * 5)
            usage = {
                "total_tokens": 12560 + number * 480,
                "prompt_tokens": 12000 + number * 480,
                "completion_tokens": 560,
            }
        elif result == "blocked":
            outcome = Run.Outcome.BLOCKED
            question_text = (
                f"请把{topic}里不同团队维护的章节按适用部门整理成一份索引，列出每个版本的更新时间、"
                "适用范围、负责人、可访问的目录和待确认事项，并标记哪些条目需要在下次交接前重新核对。"
            )
            answer_text = ""
            duration = timedelta(seconds=1)

        timestamp = now - timedelta(days=days, minutes=30 + number * 7)
        session, added = ensure(
            Session,
            {
                "tenant": tenant,
                "user": user,
                "assistant": assistant,
                "title": f"示例问答：{topic}",
                "title_manually_edited": True,
            },
            uuid=uuid5(NAMESPACE_URL, key if result == "completed" else f"{key}/{result}"),
        )
        ensure_owned(session, tenant)
        if not added:
            if with_trace:
                create_history_trace(session, status, outcome, question_text)
            return
        question = Message.objects.create(
            session=session,
            role="user",
            sequence=1,
            content=question_text,
        )
        answer = None
        if answer_text:
            answer = Message.objects.create(session=session, role="assistant", sequence=2, content=answer_text)
        # Historical display runs must not emit application alerts or start background work.
        run = Run.objects.bulk_create(
            [
                Run(
                    tenant=tenant,
                    session=session,
                    status=status,
                    outcome=outcome,
                    error=error,
                    input_message=question,
                    output_message=answer,
                    started_at=timestamp,
                    finished_at=timestamp + duration,
                )
            ]
        )[0]
        Run.objects.filter(pk=run.pk).update(created_at=timestamp)
        if usage:
            step = RunStep.objects.bulk_create(
                [
                    RunStep(
                        run=run,
                        step_type=RunStep.StepType.GENERAL_CHAT,
                        sequence=1,
                        status=RunStep.Status.DONE,
                        detail={"events": [{"agent_event": "llm.response", **usage}]},
                    )
                ]
            )[0]
            RunStep.objects.filter(pk=step.pk).update(created_at=timestamp, updated_at=run.finished_at)
            changes.append("RunStep")
        Message.objects.filter(pk=question.pk).update(created_at=timestamp)
        if answer:
            Message.objects.filter(pk=answer.pk).update(run=run, created_at=run.finished_at)
        Session.objects.filter(pk=session.pk).update(created_at=timestamp, updated_at=run.finished_at)
        if with_trace:
            create_history_trace(session, status, outcome, question_text)

    def create_share_review_samples(tenant, members, assistants, topic):
        """Populate all review states with access limited to the demo tenant."""
        samples = (
            (
                "pending",
                SharedQA.Status.PUBLISHED,
                False,
                8,
                f"新成员在哪里可以找到{topic}的最新指南，如何核对更新日期、适用范围和后续维护负责人？",
            ),
            ("listed", SharedQA.Status.PUBLISHED, True, 126, f"遇到{topic}的问题时应该联系谁？"),
            ("hidden", SharedQA.Status.HIDDEN, False, 32, f"旧版{topic}指南还能使用吗？"),
        )
        for index, (key, status, listed, views, question) in enumerate(samples):
            assistant = assistants[index % 2]
            user = members[index]
            share_id = uuid5(NAMESPACE_URL, f"{DOMAIN}/{tenant.slug}/share-review/{key}")
            share_ids.append(share_id)
            if assistant.visibility != Assistant.Visibility.TENANT:
                continue
            share, _ = ensure(
                SharedQA,
                {
                    "assistant": assistant,
                    "assistant_name": assistant.name,
                    "assistant_slug": assistant.slug,
                    "token": token_urlsafe(24),
                    "title": f"{MARK}{question}",
                    "question": question,
                    "answer": (
                        f"这是一条用于界面展示的模拟回答。请打开团队知识库中的「{topic}」栏目。\n\n"
                        "1. 核对首页标注的更新日期和适用范围。\n"
                        "2. 有疑问时通过维护团队确认当前版本。"
                    ),
                    "content_language": "zh-CN",
                    "published_by": user,
                    "published_at": now - timedelta(days=index + 1),
                    "require_login": True,
                    "status": status,
                    "is_listed": listed,
                    "view_count": views,
                },
                uuid=share_id,
            )
            if share.assistant_id != assistant.pk or not share.title.startswith(MARK):
                raise ValueError(f"Display fixture share identity is already in use: {share_id}")

    with transaction.atomic():
        for index, (key, name, user_count, assistant_count, status) in enumerate(TEAMS):
            slug = PREFIX + key
            contact = f"{key}@{DOMAIN}"
            locale = "en-US" if key in {"horizon", "bridge"} else "zh-CN"
            zone = "UTC" if locale == "en-US" else "Asia/Shanghai"
            tenant, added = ensure(
                Tenant,
                {
                    "name": MARK + name,
                    "contact_email": contact,
                    "status": status,
                    "description": "用于多租户界面展示的虚构工作空间。",
                    "default_language": locale,
                    "timezone": zone,
                },
                slug=slug,
            )
            if not tenant.name.startswith(MARK):
                raise ValueError(f"Display fixture slug is already in use: {slug}")
            if added:
                Tenant.objects.filter(pk=tenant.pk).update(created_at=now - timedelta(days=(len(TEAMS) - index) * 3))
            members = []
            for number in range(user_count):
                username = f"{slug}-{number + 1:02}"
                email = f"{username}@{DOMAIN}"
                if status == "pending" or (user_count > 3 and number == user_count - 2):
                    member_status = "invited"
                elif user_count > 3 and number == user_count - 1:
                    member_status = "disabled"
                else:
                    member_status = "active"
                joined = now - timedelta(days=(number % 25) + 2)
                user, added = users.get_or_create(
                    username=username,
                    defaults={
                        "email": email,
                        "first_name": PEOPLE[(number + index) % len(PEOPLE)],
                        "password": make_password(None),
                        "date_joined": joined,
                        "last_login": joined + timedelta(days=1) if member_status == "active" else None,
                    },
                )
                if user.email != email or user.is_staff or user.is_superuser:
                    raise ValueError(f"Display fixture user identity is already in use: {username}")
                if added:
                    changes.append("User")
                    Profile.objects.filter(user=user).update(
                        registration_completed=member_status == "active",
                        language=locale,
                        timezone=zone,
                    )
                member, _ = ensure(
                    TenantMembership,
                    {
                        "tenant": tenant,
                        "role": "tenant_admin" if number == 0 else "member",
                        "status": member_status,
                        "joined_at": joined if member_status != "invited" else None,
                        "invited_at": joined if member_status == "invited" else None,
                    },
                    user=user,
                )
                ensure_owned(member, tenant)
                members.append(user)

            if index < 3:
                create_model_usage(tenant, members, (36, 10, 4)[index])
            if key == "nebula":
                create_model_failover(tenant, members[0], (("empty_response", True), ("provider_error", False)))
            if key == "harbor":
                create_model_failover(tenant, members[0], (("provider_error", True),))

            groups = []
            sources = []
            if index < 3:
                for position, label in enumerate(("维护团队", "知识库读者", "试点小组")):
                    group, group_added = ensure(Group, name=f"{slug}-group-{position + 1}")
                    link, _ = ensure(
                        TenantGroup,
                        {"tenant": tenant, "name": label, "description": "用于验证分组展示与助手共享范围。"},
                        auth_group=group,
                    )
                    ensure_owned(link, tenant)
                    if group_added:
                        group.user_set.add(*members[position::3])
                    groups.append(group)
                if index == 0:
                    group, group_added = ensure(Group, name=f"{slug}-group-long")
                    link, _ = ensure(
                        TenantGroup,
                        {"tenant": tenant, "name": "跨区域客户交付、产品保障与知识库访问管理联合工作组"},
                        auth_group=group,
                    )
                    ensure_owned(link, tenant)
                    if group_added:
                        group.user_set.add(members[0])
                for source_name, state, health in SOURCES:
                    source, _ = ensure(
                        DataSource,
                        {
                            "source_type": "upload",
                            "status": state,
                            "last_synced_at": now - timedelta(days=1) if health == "synced" else None,
                            "last_error": "演示：旧版索引需要重新整理。" if health == "failed" else "",
                            "sync_policy": {},
                        },
                        tenant=tenant,
                        name=MARK + source_name,
                    )
                    sources.append(source)
                    if key == "nebula" and source_name == "产品手册":
                        create_file_catalog(source)
                        create_file_catalog_history(source, members[0])

            assistants = []
            for number in range(assistant_count):
                topic = TOPICS[(number + index) % len(TOPICS)]
                assistant, added = ensure(
                    Assistant,
                    {
                        "tenant": tenant,
                        "owner_user": members[0],
                        "name": f"{MARK}{topic}助手 {number + 1:02}",
                        "description": f"用于展示{topic}的虚构助手。",
                        "capability": ("knowledge_qa", "general_chat", "code_analysis")[number % 3],
                        "visibility": "private" if number % 5 == 4 else "tenant",
                        "is_enabled": number % 6 != 5,
                        "status": "archived" if number % 11 == 10 else "active",
                    },
                    slug=f"{slug}-assistant-{number + 1:02}",
                )
                ensure_owned(assistant, tenant)
                if added and sources and number % 3 != 1:
                    AssistantDataSourceBinding.objects.create(
                        assistant=assistant,
                        datasource=sources[number % 2],
                        mount_name="demo-docs",
                    )
                if added and groups and assistant.visibility == "private":
                    AssistantAccess.objects.create(assistant=assistant, group=groups[number % 3])
                assistants.append(assistant)

            if key == "harbor":
                create_data_access_samples(tenant, members[0])

            if key in {"nebula", "harbor"}:
                create_assistant_directory_samples(tenant, members, assistants)
                create_share_review_samples(tenant, members, assistants, TOPICS[index])
                for number, result in enumerate(("failed", "partial", "awaiting_user_input")):
                    create_history(
                        tenant,
                        members[number],
                        assistants[number + 1],
                        0,
                        number,
                        result=result,
                        with_trace=result == "failed",
                    )

            if index < 3:
                create_evaluation_samples(tenant, members[0], assistants, index)
                for offset, result in enumerate(("cancelled", "blocked")):
                    create_history(
                        tenant, members[3 + offset], assistants[3 + offset], 0, 3 + 2 * index + offset, result
                    )
                periods = (2, 5, 1, 7, 4, 6, 3, 0, 2, 0, 0, 2)
                for days, size in enumerate(periods):
                    for number in range(max(size - index * 2, 0)):
                        create_history(
                            tenant,
                            members[number % min(5, len(members))],
                            assistants[0],
                            days,
                            number,
                            with_trace=index < 2 and days == 1 and number == 0,
                        )

        tenants = Tenant.objects.filter(slug__in=[PREFIX + team[0] for team in TEAMS])
        for label, model in (
            ("members", TenantMembership),
            ("assistants", Assistant),
            ("groups", TenantGroup),
            ("data_sources", DataSource),
            ("past_questions", Run),
            ("evaluation_datasets", EvaluationDataset),
            ("evaluation_batches", EvaluationRun),
        ):
            counts[label] = model.objects.filter(tenant__in=tenants).count()
        counts["evaluation_cases"] = EvaluationCase.objects.filter(dataset__tenant__in=tenants).count()
        counts["model_usage"] = LLMUsageScope.objects.filter(tenant__in=tenants, usage__model__startswith="demo-").count()
        counts["tenants"] = tenants.count()
        counts["review_shares"] = SharedQA.objects.filter(uuid__in=share_ids).count()
        counts["records_created"] = len(changes)
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    run_on_host()
elif __name__ == "in_dev":
    seed()
