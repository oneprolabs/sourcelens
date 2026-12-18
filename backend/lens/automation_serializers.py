"""Validate tenant automation configuration and expose their schedule and run history."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from accounts.models import TenantApiKey, TenantGroup
from django.db import transaction
from rest_framework import serializers

from .automation import configure_schedule, execution_finished, project_execution
from .automation_instructions import MAX_INSTRUCTION_LENGTH
from .models import Assistant, AutomationDelivery, AutomationExecution, AutomationTask, Run
from .notification_scope import channel_queryset

CLOCK_TIME_PATTERN = r"\A(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z"


def automation_references(tenant):
    """Return only the references an administrator can attach to a task."""

    return {
        "assistants": Assistant.objects.filter(
            tenant=tenant, is_enabled=True, is_system=False, status=Assistant.Status.ACTIVE
        ),
        "groups": TenantGroup.objects.filter(tenant=tenant),
        "channels": channel_queryset(tenant).filter(
            is_active=True, user__isnull=True, channel_type__in=["email", "webhook", "feishu", "wecom", "dingtalk"]
        ),
    }


class AutomationScheduleSerializer(serializers.Serializer):
    """Store a complete, normalized local wall clock schedule."""

    frequency = serializers.ChoiceField(choices=["daily", "weekdays", "weekly"])
    mode = serializers.ChoiceField(choices=["fixed", "hourly"])
    time_zone = serializers.CharField(max_length=64)
    weekday = serializers.IntegerField(min_value=1, max_value=7, required=False)
    time = serializers.RegexField(CLOCK_TIME_PATTERN, required=False)
    window_start = serializers.RegexField(CLOCK_TIME_PATTERN, required=False)
    window_end = serializers.RegexField(CLOCK_TIME_PATTERN, required=False)
    interval_hours = serializers.IntegerField(min_value=1, max_value=24, required=False)

    def validate_time_zone(self, value):
        """Reject unknown or invalid IANA identifiers."""

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError("Use a valid IANA time zone.") from None
        return value

    def validate(self, attrs):
        """Require the fields for the selected recurrence and discard inactive ones."""

        required = ["frequency", "mode", "time_zone"]
        if attrs.get("frequency") == "weekly":
            required.append("weekday")
            if attrs.get("mode") == "hourly":
                raise serializers.ValidationError({"mode": "Weekly schedules require a fixed time."})
        if attrs.get("mode") == "hourly":
            required.extend(["window_start", "window_end", "interval_hours"])
            if "window_start" in attrs and attrs["window_start"] == attrs.get("window_end"):
                raise serializers.ValidationError({"window_end": "Start and end times must differ."})
        else:
            required.append("time")
        missing = {field: "This field is required." for field in required if field not in attrs}
        if missing:
            raise serializers.ValidationError(missing)
        return {field: attrs[field] for field in required}


class ReferenceSerializer(serializers.Serializer):
    """Return only public identifiers and display labels."""

    uuid = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)


class AutomationDeliverySerializer(serializers.ModelSerializer):
    """Expose a channel label and delivery state without its credentials."""

    class Meta:
        model = AutomationDelivery
        fields = ["uuid", "channel_name", "status", "reason", "attempts"]


class AutomationExecutionSerializer(serializers.ModelSerializer):
    """Expose lifecycle status without leaking model or connector errors."""

    state = serializers.SerializerMethodField()
    run_uuid = serializers.UUIDField(source="run.uuid", read_only=True, default=None)
    started_at = serializers.DateTimeField(source="run.started_at", read_only=True, default=None)
    completed_at = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()
    tuning_available = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    deliveries = AutomationDeliverySerializer(many=True, read_only=True)

    class Meta:
        model = AutomationExecution
        fields = [
            "uuid",
            "kind",
            "tuning_variant",
            "state",
            "run_uuid",
            "scheduled_at",
            "created_at",
            "started_at",
            "completed_at",
            "can_delete",
            "tuning_available",
            "summary",
            "deliveries",
        ]

    def get_state(self, execution):
        """Include the current state and a safe reason code."""

        state, reason = project_execution(execution)
        return {"status": state, "reason": reason}

    def get_summary(self, execution):
        """Show the published brief or a bounded trial result to the administrator."""

        report = getattr(execution, "report", None)
        if report:
            return report.summary
        if execution.kind == AutomationExecution.Kind.TRIAL and execution.run:
            run = execution.run
            if run.status == Run.Status.DONE and run.output_message:
                return run.output_message.content[:600]
        return None

    def get_completed_at(self, execution):
        """Use the real Run completion time unless it never started."""

        return execution.finished_at or (execution.run and execution.run.finished_at)

    def get_can_delete(self, execution):
        """Offer deletion only after finalization and delivery handoff."""

        return execution_finished(execution) and not any(
            delivery.status == AutomationDelivery.Status.SENDING for delivery in execution.deliveries.all()
        )

    def get_tuning_available(self, execution):
        """Offer the workbench once historical evidence has settled."""

        return bool(execution.run_id and execution.finished_at and not execution.tuning_variant)


class AutomationBulkSerializer(serializers.Serializer):
    """Accept identifiers only, scoped by the administrator's task queryset."""

    task_uuids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)
    enabled = serializers.BooleanField()


class AutomationInstructionSerializer(serializers.Serializer):
    """Accept an unsaved instruction, its selected assistant, and an optional focus."""

    assistant_uuid = serializers.UUIDField()
    instruction = serializers.CharField(max_length=MAX_INSTRUCTION_LENGTH)
    optimization_focus = serializers.CharField(max_length=500, allow_blank=True, default="")


class TuningActionSerializer(serializers.Serializer):
    """Validate only permitted actions and their version references."""

    operation = serializers.ChoiceField(choices=("analyze", "baseline", "candidate", "apply", "restore"))
    base = serializers.RegexField(r"\A[0-9a-f]{64}\Z")
    focus = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")
    instruction = serializers.CharField(max_length=MAX_INSTRUCTION_LENGTH, required=False)
    baseline_uuid = serializers.UUIDField(required=False)
    trial_uuid = serializers.UUIDField(required=False)
    restore_uuid = serializers.UUIDField(required=False)

    def validate(self, attrs):
        required = {
            "candidate": ("instruction",),
            "apply": ("baseline_uuid", "trial_uuid"),
            "restore": ("restore_uuid",),
        }
        operation = attrs["operation"]
        allowed = {*required.get(operation, ()), "base", "operation"}
        if operation == "analyze":
            allowed.add("focus")
        elif not attrs["focus"] and "focus" not in self.initial_data:
            attrs.pop("focus")
        unexpected = (set(self.initial_data) | set(attrs)) - allowed
        if unexpected:
            raise serializers.ValidationError({name: "Unexpected for this action." for name in unexpected})
        missing = set(required.get(operation, ())) - set(attrs)
        if missing:
            raise serializers.ValidationError({name: "Required for this action." for name in missing})
        return attrs


class AutomationTaskSerializer(serializers.ModelSerializer):
    """Persist scoped task data while keeping channel configuration private."""

    assistant_uuid = serializers.UUIDField(write_only=True)
    assistant = ReferenceSerializer(read_only=True)
    group_uuids = serializers.ListField(child=serializers.UUIDField(), required=False, write_only=True)
    groups = ReferenceSerializer(many=True, read_only=True)
    channel_uuids = serializers.ListField(child=serializers.UUIDField(), required=False, write_only=True)
    channels = ReferenceSerializer(many=True, read_only=True)
    instruction = serializers.CharField(max_length=MAX_INSTRUCTION_LENGTH)
    schedule = AutomationScheduleSerializer()
    latest_scheduled = serializers.SerializerMethodField()

    class Meta:
        model = AutomationTask
        fields = [
            "uuid",
            "name",
            "assistant_uuid",
            "assistant",
            "instruction",
            "schedule",
            "audience",
            "group_uuids",
            "groups",
            "channel_uuids",
            "channels",
            "notify_rule",
            "created_at",
            "updated_at",
            "enabled",
            "next_run_at",
            "latest_scheduled",
        ]

        read_only_fields = ["next_run_at"]

    def get_latest_scheduled(self, task):
        """Return the latest timer event independently of trials."""

        recent = getattr(task, "latest_occurrences", None)
        if recent is None:
            recent = list(
                task.executions.filter(kind=AutomationExecution.Kind.SCHEDULED)
                .select_related("run")
                .order_by("-scheduled_at")[:1]
            )
        return AutomationExecutionSerializer(recent[0]).data if recent else None

    def validate(self, attrs):
        """Reject stale or foreign selections and normalize the report audience."""

        references = automation_references(self.context["view"].tenant)
        if "assistant_uuid" in attrs:
            assistant = references["assistants"].filter(uuid=attrs.pop("assistant_uuid")).first()
            if assistant is None:
                raise serializers.ValidationError({"assistant_uuid": "This assistant is unavailable."})
            attrs["assistant"] = assistant

        for key, field in [("groups", "group_uuids"), ("channels", "channel_uuids")]:
            if field in attrs:
                uuids = set(attrs.pop(field))
                matches = list(references[key].filter(uuid__in=uuids))
                if len(matches) != len(uuids):
                    raise serializers.ValidationError({field: "One or more selections are unavailable."})
                attrs[key] = matches

        audience = attrs.get("audience", self.instance.audience if self.instance else AutomationTask.Audience.ADMIN)
        if audience == AutomationTask.Audience.GROUP:
            groups = attrs.get("groups")
            if groups is None and self.instance:
                groups = self.instance.groups.filter(tenant=self.instance.tenant).exists()
            if not groups:
                raise serializers.ValidationError({"group_uuids": "Select at least one group."})
        else:
            attrs["groups"] = []
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        """Write task and reference bindings in a single transaction."""

        enabled = validated_data.pop("enabled", False)
        task = super().create(validated_data)
        configure_schedule(task, enabled)
        return task

    @transaction.atomic
    def update(self, instance, validated_data):
        """Write updated task and reference bindings together."""

        enabled = validated_data.pop("enabled", instance.enabled)
        was_schedule = instance.schedule
        was_assistant_id = instance.assistant_id
        task = super().update(instance, validated_data)
        configure_schedule(task, enabled, reset=task.schedule != was_schedule)
        if task.execution_key_id and task.assistant_id != was_assistant_id:
            TenantApiKey.objects.filter(
                pk=task.execution_key_id,
                tenant_id=task.tenant_id,
                purpose=TenantApiKey.Purpose.AUTOMATION,
            ).update(assistant_uuids=[str(task.assistant.uuid)])
        return task
