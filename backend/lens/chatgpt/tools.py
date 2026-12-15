"""Assistant admission and MCP tools for the ChatGPT channel."""

from uuid import UUID

from django.utils import timezone
from lens.assistant_lifecycle import (
    AssistantNotRunnableError,
    create_assistant_session,
    lock_assistant_for_new_work,
    lock_work_user,
)
from lens.citations import public_run_citations, strip_source_markers
from lens.models import Assistant, ChatGPTInvocation, Run, Session
from lens.services import LensNodeDispatchError, create_execution_run

from .oauth import SCOPE

ASSISTANT_PAGE_SIZE = 100
ANSWER_PAGE_SIZE = 12000


def eligible_assistants(membership):
    """Return the user's current tenant assistants that support read-only runs."""
    return Assistant.objects.visible_to(membership.user).filter(
        tenant_id=membership.tenant_id,
        is_system=False,
        is_enabled=True,
        status=Assistant.Status.ACTIVE,
        routing_mode=Assistant.Mode.DIRECT,
        lensnode__labels__chatgpt_read_only_v1=True,
    )


def _uuid(value):
    if not isinstance(value, str):
        raise TypeError
    return UUID(value)


def _assistant(grant, reference):
    return eligible_assistants(grant.membership).filter(uuid=_uuid(reference)).first()


def _list(grant, values):
    cursor = values.get("cursor", 0)
    if values.keys() - {"cursor"} or type(cursor) is not int or not 0 <= cursor <= 2147483647:
        raise ValueError
    end = cursor + ASSISTANT_PAGE_SIZE
    assistants = list(eligible_assistants(grant.membership).order_by("name", "uuid")[cursor:end + 1])
    result = {"assistants": [{"id": str(item.uuid), "name": item.name} for item in assistants[:ASSISTANT_PAGE_SIZE]]}
    if len(assistants) > ASSISTANT_PAGE_SIZE:
        result["next_cursor"] = end
    return result


def _ask(grant, values):
    if values.keys() - {"assistant_id", "question", "session_reference"}:
        raise ValueError
    text = values.get("question")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000:
        raise ValueError
    user = grant.membership.user
    assistant = _assistant(grant, values.get("assistant_id"))
    if assistant is None:
        raise ToolError("Assistant unavailable.")
    lock_work_user(user)
    count = ChatGPTInvocation.objects.filter(
        grant__membership=grant.membership,
        run__created_at__date=timezone.now().date(),
    ).count()
    if count >= 25:
        raise ToolError("Daily request limit reached.")
    try:
        lock_assistant_for_new_work(assistant, user)
        if not _assistant(grant, str(assistant.uuid)):
            raise ToolError("Assistant unavailable.")
        reference = values.get("session_reference")
        if reference is None:
            session = create_assistant_session(assistant.uuid, user, "ChatGPT", source=Session.Source.CHATGPT)
        else:
            prior = (
                grant.invocations.filter(
                    run__session__uuid=_uuid(reference),
                    run__session__assistant=assistant,
                    run__session__user=user,
                    run__session__tenant_id=grant.membership.tenant_id,
                )
                .select_related("run__session")
                .first()
            )
            if prior is None:
                raise ToolError("Session unavailable.")
            session = prior.run.session
        run = create_execution_run(session, text.strip(), user=user)
        ChatGPTInvocation.objects.create(grant=grant, run=run)
    except (LensNodeDispatchError, AssistantNotRunnableError):
        raise ToolError("Assistant unavailable.") from None
    return {"session_reference": str(session.uuid), "run_reference": str(run.uuid), "status": run.status}


def _result(grant, values):
    if "run_reference" not in values or values.keys() - {"run_reference", "offset"}:
        raise ValueError
    offset = values.get("offset", 0)
    if type(offset) is not int or offset < 0:
        raise ValueError
    invocation = (
        grant.invocations.select_related("run__session__assistant", "run__output_message")
        .filter(
            run__uuid=_uuid(values["run_reference"]),
            run__session__user_id=grant.membership.user_id,
            run__session__tenant_id=grant.membership.tenant_id,
        )
        .first()
    )
    if invocation is None or _assistant(grant, str(invocation.run.session.assistant.uuid)) is None:
        raise ToolError("Result unavailable.")
    run = invocation.run
    result = {"status": run.status}
    if run.status == Run.Status.DONE and run.output_message_id:
        answer = strip_source_markers(run.output_message.content)
        if offset > len(answer):
            raise ValueError
        end = offset + ANSWER_PAGE_SIZE
        result["answer"] = answer[offset:end]
        result["answer_truncated"] = end < len(answer)
        if result["answer_truncated"]:
            result["next_offset"] = end
        citations = public_run_citations(run.citations) if run.session.assistant.show_citations else []
        result["citations"] = [
            {key: citation[key] for key in ("path", "start_line", "end_line") if key in citation}
            for citation in citations[:20]
        ]
    return result


class ToolError(Exception):
    """Public, bounded tool failure."""


def _descriptor(name, description, properties, required, write=False):
    security = [{"type": "oauth2", "scopes": [SCOPE]}]
    return {
        "name": name,
        "description": description,
        "securitySchemes": security,
        "_meta": {"securitySchemes": security},
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": not write,
            "destructiveHint": False,
            "openWorldHint": False,
            "idempotentHint": not write,
        },
    }


UUID_SCHEMA = {"type": "string", "format": "uuid"}
TOOLS = {
    "list_assistants": (
        _descriptor(
            "list_assistants",
            "List your available SourceLens assistants. If next_cursor is present, pass it as cursor for the next page.",
            {"cursor": {"type": "integer", "minimum": 0, "maximum": 2147483647}},
            [],
        ),
        _list,
    ),
    "ask_assistant": (
        _descriptor(
            "ask_assistant",
            "Ask an available assistant. Use the optional session reference for a follow-up.",
            {
                "assistant_id": UUID_SCHEMA,
                "question": {"type": "string", "maxLength": 2000},
                "session_reference": UUID_SCHEMA,
            },
            ["assistant_id", "question"],
            write=True,
        ),
        _ask,
    ),
    "get_run_result": (
        _descriptor(
            "get_run_result",
            "Read the latest status or answer of a previously submitted Run. If answer_truncated is true, "
            "call again with the same run_reference and offset=next_offset before presenting the full answer.",
            {
                "run_reference": UUID_SCHEMA,
                "offset": {"type": "integer", "minimum": 0, "description": "Use next_offset from the prior result."},
            },
            ["run_reference"],
        ),
        _result,
    ),
}
