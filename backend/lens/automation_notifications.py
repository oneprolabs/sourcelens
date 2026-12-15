"""Deliver only scheduled outcomes through tenant-owned notification targets."""

import logging
from copy import copy
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

import requests
from agentcore_notifier.adapters.django.models import NotificationRecord
from core.services.notification_targets import NATIVE_TARGET_TYPES, TARGET_URLS, build_payload, send_target
from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .alerts import _send_notification
from .models import AutomationDelivery, AutomationExecution, AutomationTask
from .notification_scope import channel_queryset, notification_record_scope

logger = logging.getLogger(__name__)
CHANNEL_TYPES = frozenset({"email", "webhook", *NATIVE_TARGET_TYPES})


def create_deliveries(task, execution):
    """Create channel-specific intents only for an eligible timer outcome."""

    successes = (
        AutomationExecution.Status.COMPLETED,
        {AutomationTask.NotificationRule.SUCCESS, AutomationTask.NotificationRule.ALWAYS},
    )
    failures = (
        AutomationExecution.Status.FAILED,
        {AutomationTask.NotificationRule.FAILURE, AutomationTask.NotificationRule.ALWAYS},
    )
    if execution.kind != AutomationExecution.Kind.SCHEDULED or task.tenant.status != "active":
        return
    if not any(execution.status == state and task.notify_rule in rules for state, rules in (successes, failures)):
        return
    # Keep removed or disabled targets visible in history as a blocked delivery.
    channels = channel_queryset(task.tenant).filter(pk__in=task.channels.values("pk"))
    AutomationDelivery.objects.bulk_create(
        [
            AutomationDelivery(execution=execution, channel_uuid=channel.uuid, channel_name=channel.name)
            for channel in channels
        ],
        ignore_conflicts=True,
    )


def _allowed_host(host, setting):
    """Require an operator-approved SMTP relay or custom webhook host."""

    return isinstance(host, str) and host.casefold().rstrip(".") in getattr(settings, setting)


def _report_link(report):
    """Link to the authorized workspace route without disclosing artifact text."""

    base = settings.FRONTEND_URL.rstrip("/")
    parts = urlsplit(base)
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password:
        return ""
    return f"{base}/lens/reports?{urlencode({'report': str(report.uuid)})}"


def _custom_webhook(channel, delivery, title, body):
    """Send once via an approved endpoint with redirects disabled."""

    config = channel.config or {}
    address = config.get("url") or ""
    try:
        parts = urlsplit(address)
        safe = (
            _allowed_host(parts.hostname, "AUTOMATION_WEBHOOK_HOSTS")
            and (parts.scheme == "https" or (settings.DEBUG and parts.scheme == "http"))
            and not parts.username
            and not parts.password
            and not parts.fragment
        )
    except ValueError:
        parts = None
        safe = False
    provider = str(config.get("provider_type") or "generic")
    native = "wecom" if provider == "wechat" else provider
    if parts and native in TARGET_URLS and parts.hostname == TARGET_URLS[native][0]:
        target = copy(channel)
        target.channel_type = native
        return send_target(target, title, body, source_id=str(delivery.uuid), source_type="automation")
    if not safe:
        return {"skipped": True, "reason": "destination_not_allowed"}
    if config.get("sign_secret") or config.get("secret"):
        return {"skipped": True, "reason": "unsupported_webhook_signature"}
    payload = {"title": title, "text": body}
    if provider in {"feishu", "wechat", "wecom", "dingtalk"}:
        payload = build_payload("wecom" if provider == "wechat" else provider, title, body)
    error = ""
    try:
        response = requests.post(
            address,
            json=payload,
            headers={"Idempotency-Key": str(delivery.uuid)},
            timeout=10,
            allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            error = f"webhook_http_{response.status_code}"
        elif provider in {"feishu", "wechat", "wecom", "dingtalk"}:
            data = response.json()
            names = ("code", "StatusCode") if provider == "feishu" else ("errcode",)
            if not isinstance(data, dict) or not any(type(data.get(name)) is int and data[name] == 0 for name in names):
                error = "provider_rejected"
    except (requests.RequestException, ValueError):
        error = "webhook_request_failed"
    NotificationRecord.objects.create(
        channel="webhook",
        channel_link=channel,
        provider_type=provider[:30],
        source_app="lens",
        source_type="automation",
        source_id=str(delivery.uuid),
        status="failed" if error else "success",
        payload=payload,
        error_message=error,
        sent_at=None if error else timezone.now(),
    )
    return {"success": not error, "reason": error}


def _send(delivery):
    """Recheck source, subscription, destination and active tenant before sending."""

    execution = delivery.execution
    task = execution.task
    if execution.kind != AutomationExecution.Kind.SCHEDULED or task.tenant.status != "active":
        return {"skipped": True, "reason": "tenant_inactive"}
    if execution.status not in {AutomationExecution.Status.COMPLETED, AutomationExecution.Status.FAILED}:
        return {"skipped": True, "reason": "outcome_changed"}
    rule = task.notify_rule
    if rule != AutomationTask.NotificationRule.ALWAYS and (
        (rule == AutomationTask.NotificationRule.SUCCESS) != (execution.status == AutomationExecution.Status.COMPLETED)
    ):
        return {"skipped": True, "reason": "notification_rule_changed"}
    channel = (
        channel_queryset(task.tenant)
        .filter(
            pk__in=task.channels.values("pk"),
            uuid=delivery.channel_uuid,
            is_active=True,
            channel_type__in=CHANNEL_TYPES,
        )
        .first()
    )
    if not channel or channel.user_id is not None:
        return {"skipped": True, "reason": "channel_unavailable"}
    success = execution.status == AutomationExecution.Status.COMPLETED
    report = getattr(execution, "report", None)
    title = "SourceLens automation"
    body = "Scheduled automation completed." if success else "Scheduled automation failed."
    if success and report and report.files.exists():
        link = _report_link(report)
        if link:
            body += f"\n{link}"
    with notification_record_scope(task.tenant, channel):
        if channel.channel_type in NATIVE_TARGET_TYPES:
            return send_target(channel, title, body, source_id=str(delivery.uuid), source_type="automation")
        if channel.channel_type == "webhook":
            return _custom_webhook(channel, delivery, title, body)
        settings_payload = channel.config or {}
        if not _allowed_host(settings_payload.get("smtp_host"), "AUTOMATION_SMTP_HOSTS"):
            return {"skipped": True, "reason": "destination_not_allowed"}
        recipients = settings_payload.get("automation_recipients")
        if not isinstance(recipients, list) or not recipients:
            return {"skipped": True, "reason": "email_recipients_required"}
        return _send_notification(
            notification_type="email",
            channel_uuid=str(channel.uuid),
            source_app="lens",
            source_type="automation",
            source_id=str(delivery.uuid),
            params={"subject": title, "body": body, "to": recipients},
        )


def deliver_once(delivery_id):
    """Claim a single delivery before I/O; an ambiguous outcome requires a manual retry."""

    now = timezone.now()
    state = AutomationDelivery.Status
    claimed = AutomationDelivery.objects.filter(pk=delivery_id, status=state.PENDING).update(
        status=state.SENDING,
        updated_at=now,
        attempts=F("attempts") + 1,
    )
    if not claimed:
        return
    delivery = AutomationDelivery.objects.select_related("execution__task__tenant").get(pk=delivery_id)
    try:
        result = _send(delivery)
        if result.get("skipped"):
            status = state.SKIPPED
            reason = result.get("reason") or "notifier_skipped"
        elif result.get("success"):
            status, reason = state.SENT, ""
        else:
            status, reason = state.FAILED, result.get("reason") or "provider_failed"
    except Exception as exc:
        logger.warning("Automation delivery %s failed: %s", delivery.uuid, type(exc).__name__)
        status, reason = state.FAILED, "transport_failed"
    AutomationDelivery.objects.filter(pk=delivery_id, status=state.SENDING, attempts=delivery.attempts).update(
        status=status,
        reason=reason,
        updated_at=timezone.now(),
    )


def dispatch_deliveries():
    """Publish independent jobs; duplicate Celery messages claim the same row once."""

    from .tasks import automation_deliver

    state = AutomationDelivery.Status
    AutomationDelivery.objects.filter(
        status=state.SENDING, updated_at__lt=timezone.now() - timedelta(minutes=10)
    ).update(
        status=state.FAILED,
        reason="delivery_unknown",
    )
    for pk in AutomationDelivery.objects.filter(status=state.PENDING).values_list("pk", flat=True)[:100]:
        automation_deliver.delay(pk)
