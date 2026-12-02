"""Recipient-language notification templates without process-global locale state."""

from datetime import timezone as datetime_timezone
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from uuid import UUID

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from accounts.models import normalize_answer_language

LANGUAGES = ("en-US", "zh-CN", "es")
EVENT_KEYS = (
    "message_published",
    "run_failed",
    "run_partial",
    "run_timeout",
    "run_token_limit",
    "run_round_limit",
    "run_slow",
    "sync_failed",
    "sync_partial",
    "sync_timeout",
    "processing_failed",
    "processing_partial",
    "processing_timeout",
    "token_exceeded",
    "rounds_exceeded",
)
EVENT_TEXT = {
    "en-US": (
        "Message published",
        "Q&A failed",
        "Answer incomplete",
        "Q&A timed out",
        "Token budget reached",
        "Round limit reached",
        "Run duration exceeded",
        "Sync failed",
        "Sync partially failed",
        "Sync timed out",
        "Processing failed",
        "Processing partially failed",
        "Processing timed out",
        "Token threshold exceeded",
        "Round threshold exceeded",
    ),
    "zh-CN": (
        "消息已发布",
        "问答失败",
        "回答不完整",
        "问答超时",
        "因 token 预算结束",
        "因轮次限制结束",
        "运行时长超过阈值",
        "同步失败",
        "同步部分失败",
        "同步超时",
        "处理失败",
        "部分文件处理失败",
        "处理超时",
        "累计 token 超过阈值",
        "轮次超过阈值",
    ),
    "es": (
        "Mensaje publicado",
        "Error en consulta",
        "Respuesta incompleta",
        "Consulta agotada",
        "Presupuesto de tokens agotado",
        "Límite de rondas alcanzado",
        "Duración excedida",
        "Error de sincronización",
        "Sincronización parcial",
        "Sincronización agotada",
        "Error de procesamiento",
        "Procesamiento parcial",
        "Procesamiento agotado",
        "Umbral de tokens superado",
        "Umbral de rondas superado",
    ),
}
DEFAULT_ALERT_HEADING = {
    "en-US": "Alert notification",
    "zh-CN": "告警通知",
    "es": "Notificación de alerta",
}
LABEL_TEXT = {
    "en-US": (
        "Subscription",
        "Resource",
        "Operation",
        "Conditions",
        "Failure reason",
        "Tokens",
        "Rounds",
        "Duration (seconds)",
        "Failed files",
        "Diagnosis",
        "Root cause",
        "Recommendations",
        "Evidence",
        "Diagnosis timed out; basic alert sent.",
        "Diagnosis unavailable; basic alert sent.",
        "Topic",
        "Assistant",
        "User",
        "Occurred at",
        "Q&A task time",
        "Question",
        "View Run details",
        "Threshold",
        "View conversation",
        "(as of alert)",
    ),
    "zh-CN": (
        "订阅",
        "资源",
        "操作",
        "触发条件",
        "错误原因",
        "Token 用量",
        "轮次",
        "耗时（秒）",
        "失败文件数",
        "诊断结果",
        "可能原因",
        "处理建议",
        "依据",
        "诊断超时，已发送基础告警。",
        "诊断未完成，已发送基础告警。",
        "消息主题",
        "助手",
        "用户",
        "发生时间",
        "问答任务时间",
        "用户问题",
        "查看 Run 详情",
        "触发阈值",
        "查看会话",
        "（截至告警触发）",
    ),
    "es": (
        "Suscripción",
        "Recurso",
        "Operación",
        "Condiciones",
        "Motivo del fallo",
        "Tokens",
        "Rondas",
        "Duración (segundos)",
        "Archivos fallidos",
        "Diagnóstico",
        "Causa probable",
        "Recomendaciones",
        "Evidencia",
        "Diagnóstico agotado; se envió la alerta básica.",
        "Diagnóstico no disponible; se envió la alerta básica.",
        "Tema",
        "Asistente",
        "Usuario",
        "Fecha del evento",
        "Periodo de la consulta",
        "Pregunta",
        "Ver detalles del Run",
        "Umbral",
        "Ver conversación",
        "(hasta la alerta)",
    ),
}
LABEL_KEYS = (
    "rule",
    "resource",
    "operation",
    "conditions",
    "error",
    "total_tokens",
    "rounds",
    "duration_seconds",
    "failed_files",
    "diagnosis",
    "root_cause",
    "recommendations",
    "evidence",
    "timed_out",
    "failed",
    "topic",
    "assistant",
    "user",
    "occurred_at",
    "run_time",
    "question",
    "view_run",
    "threshold",
    "view_conversation",
    "as_of_alert",
)

FAILURE_REASON_KEYS = {
    "RUN_TIMEOUT": "timeout",
    "LENS_RUN_TIMEOUT": "timeout",
    "MCP_ENVIRONMENT_REQUIRED": "mcp",
    "MISSING MCP ENVIRONMENT VARIABLE": "mcp",
    "SKILL_ENVIRONMENT_REQUIRED": "skill",
    "ENVIRONMENT_NOT_BOUND": "skill",
    "ENVIRONMENT_REFERENCE_MISSING": "skill",
    "DATASOURCE_DISABLED": "datasource_disabled",
    "LENS_SOURCE_SYNC_TIMEOUT": "sync_timeout",
}
FAILURE_REASONS = {
    "en-US": {
        "timeout": "The Q&A request timed out.",
        "mcp": "MCP configuration is incomplete. Contact an administrator.",
        "skill": "Skill configuration is incomplete. Contact an administrator.",
        "datasource_disabled": "The datasource is disabled. Resume it before retrying.",
        "sync_timeout": "Synchronization timed out. Retry the sync.",
        "unknown": "The operation could not be completed. Check the related record.",
    },
    "zh-CN": {
        "timeout": "问答超时。",
        "mcp": "MCP 配置不完整，请联系管理员。",
        "skill": "Skill 配置不完整，请联系管理员。",
        "datasource_disabled": "数据源已停用，请先恢复数据源。",
        "sync_timeout": "同步超时，请重试同步。",
        "unknown": "操作未能完成，请查看相关记录。",
    },
    "es": {
        "timeout": "La consulta agotó el tiempo de espera.",
        "mcp": "La configuración de MCP está incompleta. Contacte con un administrador.",
        "skill": "La configuración de Skill está incompleta. Contacte con un administrador.",
        "datasource_disabled": "La fuente de datos está desactivada. Reactívela antes de reintentar.",
        "sync_timeout": "La sincronización agotó el tiempo de espera. Vuelva a sincronizar.",
        "unknown": "No se pudo completar la operación. Consulte el registro correspondiente.",
    },
}


def _failure_reason(error, language):
    """Translate a known code without carrying diagnostic details into a notification."""

    raw_code = error if isinstance(error, str) else error.get("code", "") if isinstance(error, dict) else ""
    code = str(raw_code).split(":", 1)[0].strip().upper()
    return FAILURE_REASONS[language][FAILURE_REASON_KEYS.get(code, "unknown")]


def run_detail_url(event, *, personal=False) -> str:
    """Link managed alerts to Run inspection and personal alerts to the owned conversation."""

    if event.subject != "run":
        return ""
    try:
        parts = urlsplit(settings.FRONTEND_URL)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return ""
        base_path = parts.path.rstrip("/")
        if personal:
            if not event.run_id:
                return ""
            session = event.run.session
            path = f"{base_path}/lens/assistants/{quote(session.assistant.slug, safe='')}/history"
            query = {"session": str(session.uuid)}
        else:
            run_uuid = UUID(str(event.detail.get("run_uuid") or event.source_uuid or event.run.uuid))
            path = f"{base_path}/management/lens/runs"
            query = {"run": str(run_uuid)}
        return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))
    except (ValueError, AttributeError, TypeError):
        return ""


def run_link_label(language: str, *, personal=False) -> str:
    """Keep navigation captions consistent with the recipient's destination."""

    key = "view_conversation" if personal else "view_run"
    return dict(zip(LABEL_KEYS, LABEL_TEXT[normalize_answer_language(language)]))[key]


def _event_time(value) -> str:
    """Display an explicit UTC timestamp independently of worker-local timezone state."""

    parsed = parse_datetime(value) if isinstance(value, str) else value
    if not parsed:
        return "-"
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, datetime_timezone.utc)
    return parsed.astimezone(datetime_timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _notification_time_field(event, labels):
    """Show a Run's start-to-occurrence interval from its immutable alert snapshot."""

    detail = event.detail
    occurred_at = _event_time(detail.get("occurred_at") or event.created_at)
    if event.subject != "run":
        return labels["occurred_at"], occurred_at
    interval = f"{_event_time(detail.get('started_at'))} ～ {occurred_at}"
    if detail.get("status") in {"queued", "running"}:
        interval = f"{interval} {labels['as_of_alert']}"
    return labels["run_time"], interval


def notification_language(subscription):
    """Personal mail follows the current profile; managed targets choose a locale."""

    if subscription.personal:
        return normalize_answer_language(getattr(getattr(subscription.user, "profile", None), "language", None))
    return normalize_answer_language(subscription.language)


def _notification_diagnosis(delivery):
    """Include diagnosis only for the delivery phases that publish one."""

    mode = delivery.event.rule_snapshot.get("diagnosis_mode", "direct")
    return delivery.diagnosis if mode == "diagnose_first" or delivery.phase == "diagnosis" else None


def _diagnosis_sections(delivery, language):
    """Share localized diagnostic content between text and structured cards."""

    labels = dict(zip(LABEL_KEYS, LABEL_TEXT[language]))
    diagnosis = _notification_diagnosis(delivery)
    if not diagnosis:
        return []
    if diagnosis.status != "completed" or diagnosis.language != language:
        return [(labels["diagnosis"], labels["timed_out" if diagnosis.status == "timed_out" else "failed"])]
    sections = [(labels["diagnosis"], diagnosis.result.get("summary", "")[:1200])]
    cause = diagnosis.result.get("root_cause") or {}
    if cause:
        sections.extend(
            [
                (labels["root_cause"], cause.get("description", "")[:1200]),
                (labels["evidence"], ", ".join(cause.get("evidence_refs", []))),
            ]
        )
    sections.extend(
        (labels["recommendations"], item.get("action", "")[:800])
        for item in diagnosis.result.get("recommendations", [])[:3]
    )
    return sections


def _question_excerpt(detail, *, has_diagnosis):
    """Keep question context short enough to leave room for the following diagnosis."""

    question = str(detail.get("question") or "-")
    limit = 200 if has_diagnosis else 2000
    return question if len(question) <= limit else question[:limit] + "…"


def _matched_event_labels(detail, language):
    """Translate known event identifiers without displaying arbitrary values."""

    codes = detail.get("matched_events")
    if not isinstance(codes, list):
        return ""
    labels = dict(zip(EVENT_KEYS, EVENT_TEXT[language]))
    return ", ".join(labels[value] for value in codes if isinstance(value, str) and value in labels)


def notification_title(delivery, language):
    """Localize a linked event title, with a safe fallback for missing snapshots."""

    language = normalize_answer_language(language)
    heading = DEFAULT_ALERT_HEADING[language]
    if delivery:
        event = delivery.event
        heading = dict(zip(EVENT_KEYS, EVENT_TEXT[language])).get(event.event_type, heading)
        if event.subject == "message":
            detail = event.detail
            translated = (detail.get("translations") or {}).get(language, {})
            heading = translated.get("title") or detail.get("title") or heading
        diagnosis = _notification_diagnosis(delivery)
        if diagnosis and diagnosis.status == "completed" and diagnosis.language == language:
            label = dict(zip(LABEL_KEYS, LABEL_TEXT[language]))["diagnosis"]
            heading = f"{heading} · {label}"
    return f"[SourceLens] {heading}"


def notification_card_content(delivery, language):
    """Describe business fields and sections without parsing user-authored plain text."""

    language = normalize_answer_language(language)
    labels = dict(zip(LABEL_KEYS, LABEL_TEXT[language]))
    event, detail = delivery.event, delivery.event.detail
    fields = []
    sections = []
    if event.subject == "run":
        username = detail.get("username") or ""
        display_name = detail.get("user_display_name") or username or "-"
        user = f"{display_name} ({username})" if username and display_name != username else display_name
        fields.extend([(labels["assistant"], detail.get("assistant_name") or "-"), (labels["user"], user)])
    elif event.subject == "message":
        translated = (detail.get("translations") or {}).get(language, {})
        fields.append((labels["topic"], detail.get("topic") or "-"))
        sections.append(("", translated.get("body") or str(detail.get("body") or "")))
    else:
        fields.append((labels["resource"], detail.get("datasource_name") or "-"))
    fields.append(_notification_time_field(event, labels))
    fields.append((labels["rule"], event.rule_snapshot.get("name") or "-"))
    metrics = [
        (labels[key], str(detail[key]))
        for key in ("total_tokens", "rounds", "duration_seconds", "failed_files")
        if detail.get(key) not in (None, "", 0)
    ]
    threshold_key = {
        "token_exceeded": "token_threshold",
        "rounds_exceeded": "rounds_threshold",
        "run_slow": "duration_threshold",
    }.get(event.event_type)
    if threshold_key and detail.get(threshold_key) is not None:
        metrics.append((labels["threshold"], str(detail[threshold_key])))
    if detail.get("error"):
        sections.append((labels["error"], _failure_reason(detail["error"], language)))
    diagnosis_sections = _diagnosis_sections(delivery, language)
    if event.subject == "run":
        sections.append((labels["question"], _question_excerpt(detail, has_diagnosis=bool(diagnosis_sections))))
    sections.extend(diagnosis_sections)
    return {
        "color": (
            "blue"
            if event.subject == "message"
            else "red" if event.event_type.endswith(("_failed", "_timeout")) else "orange"
        ),
        "summary": _matched_event_labels(detail, language),
        "fields": fields,
        "metrics": metrics,
        "sections": sections,
        "reference": "" if event.subject == "run" else f"SourceLens · {labels['operation']}: {event.source_uuid}",
    }


def render_notification(delivery, language):
    """Render bounded plain text while retaining user-authored names and messages."""

    language = normalize_answer_language(language)
    labels = dict(zip(LABEL_KEYS, LABEL_TEXT[language]))
    event, detail = delivery.event, delivery.event.detail
    translated = (detail.get("translations") or {}).get(language, {}) if event.subject == "message" else {}
    title = notification_title(delivery, language)
    time_label, time_value = _notification_time_field(event, labels)
    lines = [
        title,
        f"{labels['rule']}: {event.rule_snapshot.get('name', '')}",
        f"{labels['assistant'] if event.subject == 'run' else labels['resource']}: "
        f"{detail.get('assistant_name') or detail.get('datasource_name') or '-'}",
        f"{time_label}: {time_value}",
        f"{labels['conditions']}: {_matched_event_labels(detail, language)}",
    ]
    if event.subject == "run":
        username = detail.get("username") or ""
        display_name = detail.get("user_display_name") or username or "-"
        user = f"{display_name} ({username})" if username and display_name != username else display_name
        lines.append(f"{labels['user']}: {user}")
    else:
        lines.append(f"{labels['operation']}: {event.source_uuid}")
    if event.subject == "message":
        lines = [
            title,
            f"{labels['topic']}: {detail.get('topic', '')}",
            translated.get("body") or str(detail.get("body") or ""),
        ]
    for key in ("error", "total_tokens", "rounds", "duration_seconds", "failed_files"):
        if detail.get(key) is not None and detail.get(key) != "":
            value = _failure_reason(detail[key], language) if key == "error" else detail[key]
            lines.append(f"{labels[key]}: {value}")
    diagnosis_sections = _diagnosis_sections(delivery, language)
    if event.subject == "run":
        question = _question_excerpt(detail, has_diagnosis=bool(diagnosis_sections))
        lines.extend(["", f"{labels['question']}:\n{question}"])
    if diagnosis_sections:
        lines.extend(["", *(f"{label}: {content}" for label, content in diagnosis_sections)])
    personal = bool(delivery.subscription and delivery.subscription.personal)
    url = run_detail_url(event, personal=personal)
    footer = f"\n\n{run_link_label(language, personal=personal)}: {url}" if url else ""
    return title, "\n".join(lines)[: 16000 - len(footer)] + footer
