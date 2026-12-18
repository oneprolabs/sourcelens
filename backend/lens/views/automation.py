"""Tenant administration endpoints for scheduled assistant tasks."""

from accounts.access import get_user_tenant
from accounts.audit import record_audit
from accounts.delegation import get_active_delegation
from accounts.permissions import HasTenantAdminAccess
from core.paginations import APIPagination
from django.db import transaction
from django.db.models import Prefetch
from django.utils.functional import cached_property
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.filters import SearchFilter
from rest_framework.response import Response

from ..automation import (
    AutomationExecutionDeletionBlocked,
    configure_schedule,
    delete_automation_execution,
    start_trial,
)
from ..automation_instructions import (
    InstructionOptimizationError,
    InstructionOptimizationTimeout,
    analyze_automation_instruction,
    optimize_automation_instruction,
)
from ..automation_serializers import (
    AutomationBulkSerializer,
    AutomationDeliverySerializer,
    AutomationExecutionSerializer,
    AutomationInstructionSerializer,
    AutomationTaskSerializer,
    ReferenceSerializer,
    TuningActionSerializer,
    automation_references,
)
from ..automation_tuning import (
    TERMINAL,
    TuningConflict,
    apply_revision,
    require_base,
    run_trial,
    scoped_runs,
    suggestion_context,
    workbench,
)
from ..models import AutomationDelivery, AutomationExecution, AutomationTask
from ..services import LensNodeDispatchError
from ..session_deletion import SessionDeletionBlocked


class AutomationTaskViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Manage automation configuration in the effective tenant only."""

    permission_classes = [HasTenantAdminAccess]
    serializer_class = AutomationTaskSerializer
    pagination_class = APIPagination
    lookup_field = "uuid"
    lookup_value_regex = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
    filter_backends = [SearchFilter]
    search_fields = ["name", "assistant__name"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @cached_property
    def tenant(self):
        """Resolve tenant from membership or a validated delegation."""

        return get_user_tenant(self.request.user)

    def get_queryset(self):
        """Scope task reads and writes to the current tenant."""

        queryset = (
            AutomationTask.objects.filter(tenant=self.tenant)
            .select_related("assistant")
            .prefetch_related("groups", "channels")
        )
        if self.action in {"update", "partial_update", "trial", "bulk_enabled", "delete_run"}:
            return queryset.select_for_update(of=("self",))
        queryset = queryset.prefetch_related(
            Prefetch(
                "executions",
                queryset=AutomationExecution.objects.filter(kind=AutomationExecution.Kind.SCHEDULED)
                .select_related("run", "report")
                .prefetch_related("deliveries")
                .order_by("-scheduled_at")[:1],
                to_attr="latest_occurrences",
            )
        )
        state = self.request.query_params.get("state")
        if self.action == "list" and state in {"enabled", "paused"}:
            queryset = queryset.filter(enabled=state == "enabled")
        return queryset

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        """Serialize edits against occurrence creation."""

        return super().update(request, *args, **kwargs)

    @action(detail=False, methods=["post"], url_path="bulk-enabled", filter_backends=[])
    @transaction.atomic
    def bulk_enabled(self, request):
        """Enable or pause all requested tasks atomically."""

        serializer = AutomationBulkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task_ids = set(serializer.validated_data["task_uuids"])
        tasks = list(self.get_queryset().filter(uuid__in=task_ids).order_by("pk"))
        if len(tasks) != len(task_ids):
            raise NotFound()
        enabled = serializer.validated_data["enabled"]
        for task in tasks:
            configure_schedule(task, enabled)
            self.audit("automation_task.enable" if enabled else "automation_task.pause", task)
        return Response({"updated": len(tasks)})

    @action(detail=True, methods=["get"], filter_backends=[])
    def runs(self, request, uuid=None):
        """List scheduled and trial history for this task."""

        task = self.get_object()
        page = self.paginate_queryset(
            task.executions.select_related("run__output_message", "report").prefetch_related("deliveries")
        )
        return self.get_paginated_response(AutomationExecutionSerializer(page, many=True).data)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path=f"runs/(?P<execution_uuid>{lookup_value_regex})/tuning",
        filter_backends=[],
        serializer_class=TuningActionSerializer,
    )
    def tuning(self, request, uuid=None, execution_uuid=None):
        """Inspect a finished run or act on a task instruction draft."""

        task = self.get_object()
        source = scoped_runs(task).filter(uuid=execution_uuid, tuning_variant="").first()
        if source is None:
            raise NotFound()
        if source.finished_at is None or source.run.status not in TERMINAL:
            return Response({"reason": "AUTOMATION_TUNING_RUN_ACTIVE"}, status=status.HTTP_409_CONFLICT)
        if request.method in ("GET", "HEAD"):
            return Response(workbench(task, source))
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        operation = data.pop("operation")
        try:
            if operation == "analyze":
                require_base(task, data["base"])
                result = analyze_automation_instruction(
                    tenant=self.tenant, assistant=task.assistant, user_id=request.user.pk,
                    context=suggestion_context(task, source, data["focus"]),
                )
                return Response(result)
            with transaction.atomic():
                task = self.get_queryset().select_for_update(of=("self",)).get(pk=task.pk)
                source = scoped_runs(task).select_for_update(of=("self",)).filter(pk=source.pk).first()
                if source is None:
                    raise NotFound()
                if operation in ("baseline", "candidate"):
                    result = run_trial(task, source, variant=operation, **{"instruction": None, **data})
                    code = status.HTTP_201_CREATED
                else:
                    result = apply_revision(task, source, request.user, **data)
                    code = status.HTTP_200_OK
                self.audit(f"automation_tuning.{operation}", task)
            return Response(result, status=code)
        except TuningConflict as exc:
            return Response({"reason": str(exc)}, status=status.HTTP_409_CONFLICT)
        except LensNodeDispatchError as exc:
            return Response({"reason": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except InstructionOptimizationTimeout:
            return Response({"reason": "INSTRUCTION_OPTIMIZATION_TIMEOUT"}, status=status.HTTP_504_GATEWAY_TIMEOUT)
        except InstructionOptimizationError:
            return Response({"reason": "INSTRUCTION_OPTIMIZATION_FAILED"}, status=status.HTTP_502_BAD_GATEWAY)

    @action(
        detail=True,
        methods=["delete"],
        url_path=f"runs/(?P<execution_uuid>{lookup_value_regex})",
        filter_backends=[],
    )
    @transaction.atomic
    def delete_run(self, request, uuid=None, execution_uuid=None):
        """Delete one finished execution, including its report and artifacts."""

        task = self.get_object()
        execution = (
            task.executions.select_for_update(of=("self",)).select_related("run").filter(uuid=execution_uuid).first()
        )
        if execution is None:
            raise NotFound()
        try:
            delete_automation_execution(task, execution)
        except AutomationExecutionDeletionBlocked as exc:
            return Response({"code": str(exc)}, status=status.HTTP_409_CONFLICT)
        except SessionDeletionBlocked:
            return Response({"code": "AUTOMATION_DELETE_ACTIVE"}, status=status.HTTP_409_CONFLICT)
        record_audit(
            action="automation_execution.delete",
            request=request,
            tenant=self.tenant,
            actor=request.user,
            delegation=get_active_delegation(request.user),
            resource_type="automation_execution",
            resource_id=execution_uuid,
            metadata={"task_uuid": str(task.uuid)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], filter_backends=[])
    @transaction.atomic
    def trial(self, request, uuid=None):
        """Run the saved task once with its machine identity."""

        task = self.get_object()
        execution = start_trial(task)
        self.audit("automation_task.trial", task)
        return Response(AutomationExecutionSerializer(execution).data, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["post"],
        url_path=r"deliveries/(?P<delivery_uuid>[0-9a-fA-F-]{36})/retry",
        filter_backends=[],
    )
    @transaction.atomic
    def retry_delivery(self, request, uuid=None, delivery_uuid=None):
        """Requeue only a failed channel. A successful send is never retried."""

        from uuid import UUID

        task = self.get_object()
        try:
            delivery_uuid = UUID(delivery_uuid)
        except ValueError:
            raise NotFound() from None
        delivery = (
            AutomationDelivery.objects.select_for_update()
            .filter(
                uuid=delivery_uuid,
                execution__task=task,
            )
            .first()
        )
        if delivery is None:
            raise NotFound()
        if delivery.status != AutomationDelivery.Status.FAILED:
            return Response({"detail": "Only failed deliveries can be retried."}, status=status.HTTP_409_CONFLICT)
        delivery.status = AutomationDelivery.Status.PENDING
        delivery.reason = ""
        delivery.save(update_fields=["status", "reason", "updated_at"])
        self.audit("automation_task.retry_delivery", task)
        return Response(AutomationDeliverySerializer(delivery).data, status=status.HTTP_202_ACCEPTED)

    def perform_create(self, serializer):
        """Set ownership from the principal and audit creation."""

        task = serializer.save(tenant=self.tenant)
        self.audit("automation_task.create", task)

    def perform_update(self, serializer):
        """Audit configuration changes without including task instructions."""

        task = serializer.save()
        self.audit("automation_task.update", task)

    def audit(self, action_name, task):
        """Record the actor and task identifier without configuration contents."""

        record_audit(
            action=action_name,
            request=self.request,
            tenant=self.tenant,
            actor=self.request.user,
            delegation=get_active_delegation(self.request.user),
            resource_type="automation_task",
            resource_id=str(task.uuid),
        )

    @action(detail=False, methods=["get"], filter_backends=[])
    def catalog(self, request):
        """List safe display labels for references available to the tenant."""

        return Response(
            {
                key: ReferenceSerializer(queryset.order_by("name", "uuid"), many=True).data
                for key, queryset in automation_references(self.tenant).items()
            }
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="optimize-instruction",
        serializer_class=AutomationInstructionSerializer,
        filter_backends=[],
    )
    def optimize_instruction(self, request):
        """Generate a draft suggestion without saving or scheduling a task."""

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assistant = automation_references(self.tenant)["assistants"].filter(uuid=data["assistant_uuid"]).first()
        try:
            suggestion = optimize_automation_instruction(
                tenant=self.tenant,
                assistant=assistant,
                instruction=data["instruction"],
                optimization_focus=data["optimization_focus"],
                user_id=request.user.pk,
            )
        except LensNodeDispatchError as exc:
            return Response({"reason": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except InstructionOptimizationTimeout:
            return Response({"reason": "INSTRUCTION_OPTIMIZATION_TIMEOUT"}, status=status.HTTP_504_GATEWAY_TIMEOUT)
        except InstructionOptimizationError:
            return Response({"reason": "INSTRUCTION_OPTIMIZATION_FAILED"}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"instruction": suggestion})
