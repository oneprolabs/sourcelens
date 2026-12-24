"""Translate ACP session updates into trajectory progress notifications."""

import re
from time import monotonic

_TERMINAL_TOOL_STATUSES = {
    "completed": "completed",
    "failed": "failed",
    "declined": "failed",
    "interrupted": "failed",
    "cancelled": "failed",
    "canceled": "failed",
    "error": "failed",
}
_DEFAULT_TOOL_NAME = "tool"
_SAFE_TOOL_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,79}")
_MAX_NAME = 200
_MAX_PLAN_ENTRIES = 100
_MAX_PLAN_TEXT = 500
_SECRET_PATTERNS = (
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{4,}"), r"\1 [REDACTED]"),
    (
        re.compile(r"(?i)\b(token|secret|password|passwd|api[_-]?key|authorization|cookie)\b\s*([:=])\s*\S+"),
        r"\1\2 [REDACTED]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{4,}"), "sk-[REDACTED]"),
)


def _printable(value):
    """Replace control characters before bounding a display string."""

    if not isinstance(value, str):
        return ""
    return "".join(character if character.isprintable() else " " for character in value)


def _text(value, limit):
    """Normalize one printable string field with a bounded length."""

    text = " ".join(_printable(value).split())
    return text[:limit] if text else ""


def _redact(value):
    """Mask common credential-shaped fragments in free text."""

    for pattern, replacement in _SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    return value


def _safe_text(value, limit):
    """Return bounded, redacted display text."""

    return _text(_redact(_text(value, limit * 2)), limit)


class ACPSessionUpdates:
    """Project ACP session updates onto the LensNode trajectory vocabulary."""

    def __init__(self, notify, *, clock=monotonic):
        self._notify = notify
        self._clock = clock
        self._tools = {}

    def handle(self, update):
        """Consume one ACP session update payload."""

        if not isinstance(update, dict):
            return
        kind = update.get("sessionUpdate")
        if kind in {"tool_call", "tool_call_update"}:
            self._handle_tool(update)
        elif kind in {"plan", "plan_update"}:
            self._handle_plan(update)
        elif kind == "usage_update":
            used = update.get("used")
            size = update.get("size")
            if type(used) is int and used >= 0 and type(size) is int and size >= 0:
                self._notify("acp.usage", used=used, size=size)
        elif kind == "compaction_update":
            status = _safe_text(update.get("status"), 40)
            compaction_id = _safe_text(update.get("compactionId"), 200)
            detail = {"status": status}
            if compaction_id:
                detail["compaction_id"] = compaction_id
            self._notify("acp.compaction", **detail)

    def close_open_tools(self, status="interrupted"):
        """Close still-open ACP tool spans before a session exits."""

        now = self._clock()
        for call_id, record in list(self._tools.items()):
            if record["closed"]:
                continue
            record["closed"] = True
            self._notify(
                "tool.failed",
                call_id=call_id,
                name=record["name"],
                duration_ms=max(0, int((now - record["started_at"]) * 1000)),
                status=_safe_text(status, 40) or "interrupted",
            )

    def _handle_plan(self, update):
        """Publish bounded plan entries as an informational step event."""

        entries = update.get("entries")
        plan = update.get("plan")
        if isinstance(plan, dict) and entries is None:
            entries = plan.get("entries")
        rows = []
        for item in (entries if isinstance(entries, list) else [])[:_MAX_PLAN_ENTRIES]:
            if not isinstance(item, dict):
                continue
            content = _safe_text(item.get("content"), _MAX_PLAN_TEXT)
            if not content:
                continue
            rows.append({
                "content": content,
                "priority": _safe_text(item.get("priority"), 40),
                "status": _safe_text(item.get("status"), 40),
            })
        if rows:
            self._notify("acp.plan", entries=rows)
            return
        if isinstance(plan, dict):
            content = _safe_text(plan.get("content"), _MAX_PLAN_TEXT)
            if content:
                self._notify("acp.plan", content=content)

    def _handle_tool(self, update):
        """Pair ACP tool_call updates into stable trajectory call spans."""

        call_id = _text(update.get("toolCallId"), 200)
        if not call_id:
            return
        record = self._tools.get(call_id)
        now = self._clock()
        status = _safe_text(update.get("status"), 40).lower()
        outcome_status = _TERMINAL_TOOL_STATUSES.get(status)
        kind = _safe_text(update.get("kind"), 40)
        if not _SAFE_TOOL_LABEL.fullmatch(kind):
            kind = ""
        if record is None:
            if update.get("sessionUpdate") == "tool_call_update" and outcome_status is None:
                return
            name = self._tool_name(update, kind)
            detail = {"call_id": call_id, "name": name}
            if kind:
                detail["kind"] = kind
            self._notify("tool.started", **detail)
            record = {"name": name, "started_at": now, "closed": False}
            self._tools[call_id] = record
        elif record["closed"]:
            return
        if outcome_status is None:
            return
        outcome = "tool.completed" if outcome_status == "completed" else "tool.failed"
        record["closed"] = True
        self._notify(
            outcome,
            call_id=call_id,
            name=record["name"],
            duration_ms=max(0, int((now - record["started_at"]) * 1000)),
            status=status,
        )

    @staticmethod
    def _tool_name(update, kind):
        """Choose a stable, privacy-safe display name for an ACP tool call."""

        name = _safe_text(update.get("name"), _MAX_NAME)
        if _SAFE_TOOL_LABEL.fullmatch(name):
            return name
        if _SAFE_TOOL_LABEL.fullmatch(kind):
            return kind
        return _DEFAULT_TOOL_NAME
