"""Record ACP failure stages without storing prompts or provider error bodies."""

import json
import logging

LOGGER = logging.getLogger(__name__)


class ACPFailure(ValueError):
    """Carry a fixed diagnostic code across the local bridge or ACP client."""

    def __init__(self, stage, reason, message, **details):
        super().__init__(message)
        self.stage = stage
        self.reason = reason
        self.details = details


def log_failure(run_uuid, stage, reason, **details):
    """Log only fixed labels, trusted run IDs, and explicitly selected metadata."""

    LOGGER.error("%s", json.dumps({
        "event": "acp.failure", "run_uuid": run_uuid, "stage": stage, "reason": reason, **details,
    }))
