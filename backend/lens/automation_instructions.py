"""Suggest task instructions without interacting with the automation runtime."""

import json
import logging
import time
from contextlib import nullcontext

import httpx
from agentcore_metering.adapters.django import LLMTracker
from litellm import Timeout

from .automation import validate_automation_assistant
from .model_failover_budget import ProviderBudget, provider_budget_scope
from .model_scope import model_call_scope, model_queryset

try:
    from agentcore_metering.adapters.django.services.fallback_runtime import primary_only
except ModuleNotFoundError as exc:
    if exc.name != "agentcore_metering.adapters.django.services.fallback_runtime":
        raise
    # Older Agentcore versions do not dispatch to native fallback models.
    primary_only = nullcontext

MAX_INSTRUCTION_LENGTH = 20_000
MODEL_TIMEOUT = 90
FAST_MODEL_TIMEOUT = 45
LOGGER = logging.getLogger(__name__)

SYSTEM_PROMPT = """Rewrite the draft as instructions for an unattended, recurring SourceLens task.
The JSON names the assistant that will execute the task, its capability, the current draft,
the requested optimization focus, and the read-only data sources. Use those fields as
context for the rewrite. Do not execute the task or include this template in the result.
Apply the requested focus within the draft's existing scope and the assistant's capabilities.
If the focus is blank, clarify the steps, applicable time window, and expected output.
Preserve the user's goal, business rules, explicit time windows and exclusions, and requested output.
Return only the revised instructions in the draft's language, without commentary or code fences.
Keep them concise and do not invent requirements for dates, fields, or edge cases.
Write for one independent run in a fresh session. The schedule starts each run externally;
do not tell the assistant to wait, loop, reschedule, or ask the user for follow-up.
For recurring lookbacks, define the window relative to the time of each run. Retain any timezone
specified by the user. Do not assume a previous run's output, persistent state, or a cadence
or timezone the user did not specify. Do not introduce a time filter for a timeless task.
Use the supplied capability and read-only data source labels as the available scope.
Do not invent sources, tools, permissions, or facts. If a prerequisite is missing or unavailable,
instruct the assistant to report the gap and continue only where supported; never fabricate
results or treat unavailable data as no changes. Define a brief outcome when there are no matches.
For a requested report or file, use the bound Skill's required renderer if the runtime offers it.
For other deliverables, use save_automation_file with the complete file before summarizing.
Reference the deliverable only after it is generated successfully. A status-only
update can be a text reply. Notifications are handled by the schedule; do not instruct the
assistant to contact recipients, change source data, or act outside its read-only scope."""


class InstructionOptimizationError(RuntimeError):
    """The provider did not produce a usable suggestion."""


class InstructionOptimizationTimeout(InstructionOptimizationError):
    """The provider did not return a suggestion in time."""


def optimize_automation_instruction(*, tenant, assistant, instruction, optimization_focus, user_id):
    """Rewrite a draft with the assistant's tenant model and authorized context."""

    model_ref, bindings = validate_automation_assistant(tenant, assistant)
    fast_rewrite = (
        model_queryset(tenant)
        .filter(uuid=model_ref, is_active=True, provider="agione", config__model__startswith="deepseek/deepseek-v4")
        .exists()
    )
    context = {
        "assistant": {"name": assistant.name, "capability": assistant.capability},
        "draft": instruction,
        "optimization_focus": optimization_focus,
        "read_only_sources": [
            {
                "name": binding.datasource.name,
                "type": binding.datasource.source_type,
                "item": binding.item.name if binding.item else None,
            }
            for binding in bindings
        ],
    }
    timeout = FAST_MODEL_TIMEOUT if fast_rewrite else MODEL_TIMEOUT
    budget = ProviderBudget(time.monotonic() + timeout, lambda error: False)
    try:
        # Only the selected tenant model may receive the draft.
        with model_call_scope(tenant), provider_budget_scope(budget), primary_only():
            message, _usage = LLMTracker.call_and_track(
                model_uuid=model_ref,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
                ],
                node_name="automation_instruction_optimizer",
                state={"user_id": user_id, "source_type": "lens"},
                reasoning_effort="none" if fast_rewrite else None,
                return_message=True,
            )
    except (Timeout, TimeoutError, httpx.TimeoutException) as exc:
        LOGGER.warning("Automation instruction optimization timed out: %s", type(exc).__name__)
        raise InstructionOptimizationTimeout from None
    except Exception as exc:
        LOGGER.warning("Automation instruction optimization failed: %s", type(exc).__name__)
        raise InstructionOptimizationError from None

    if not isinstance(message, dict) or message.get("tool_calls") or message.get("finish_reason") not in (None, "stop"):
        raise InstructionOptimizationError
    content = message.get("content")
    suggestion = content.strip() if isinstance(content, str) else ""
    if not suggestion or len(suggestion) > MAX_INSTRUCTION_LENGTH or "\x00" in suggestion:
        raise InstructionOptimizationError
    return suggestion
