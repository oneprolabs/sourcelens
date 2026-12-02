"""Classify stored case verdicts independently of nullable pass flags."""

from django.db.models import Case, Q, TextChoices, Value, When


class ResultVerdict(TextChoices):
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"
    NOT_RUN = "not_run"
    UNJUDGED = "unjudged"


def with_result_verdict(queryset):
    """Annotate the same verdict for display, filtering, and report counts."""
    return queryset.annotate(
        verdict=Case(
            When(passed=True, then=Value(ResultVerdict.PASSED)),
            When(passed=False, then=Value(ResultVerdict.FAILED)),
            When(~Q(scores={}) | ~Q(issues=[]), then=Value(ResultVerdict.INCONCLUSIVE)),
            When(
                source_run_id__isnull=True,
                source_run_uuid__isnull=True,
                dispatch_attempts=0,
                output_snapshot="",
                execution_metrics={},
                error="",
                then=Value(ResultVerdict.NOT_RUN),
            ),
            default=Value(ResultVerdict.UNJUDGED),
        )
    )
