"""Tenant-local member usage for the member detail drawer."""

from datetime import timedelta

from agentcore_metering.adapters.django.models import LLMUsage
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import TenantMembership
from accounts.services.member_management import CanManageTenantMembers
from lens.models import Run, Session, SharedQA
from lens.public_share import scope_shares_for_moderation
from lens.run_access import scope_run_queryset


class TenantMemberUsageView(APIView):
    """Show actual usage for a member of the caller's tenant."""

    permission_classes = [CanManageTenantMembers]

    def get(self, request, user_id):
        """Aggregate tenant-scoped root questions, tokens and published shares."""
        membership = (
            TenantMembership.objects.select_related("tenant")
            .filter(
                user_id=request.user.pk,
                user__is_active=True,
                role="tenant_admin",
                status="active",
                tenant__status="active",
            )
            .first()
        )
        if membership is None:
            raise PermissionDenied()
        tenant = membership.tenant
        if not TenantMembership.objects.filter(tenant=tenant, user_id=user_id).exists():
            raise NotFound()

        now = timezone.now()
        today = timezone.localdate(now)
        start_date = today - timedelta(days=13)
        runs = scope_run_queryset(
            Run.objects.filter(
                session__user_id=user_id,
                source=Run.Source.USER,
                session__source__in=(Session.Source.USER, Session.Source.CHATGPT),
                parent_run__isnull=True,
                retry_of_run__isnull=True,
                created_at__lte=now,
            ),
            tenant.pk,
        )
        questions = runs.filter(created_at__gte=now - timedelta(days=30)).count()
        daily = {
            row["day"]: row["count"]
            for row in runs.filter(created_at__date__gte=start_date)
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(count=Count("pk"))
        }
        tokens = (
            LLMUsage.objects.filter(
                ownership__tenant=tenant,
                user_id=user_id,
                created_at__gte=now - timedelta(days=30),
                created_at__lte=now,
            ).aggregate(total=Sum("total_tokens"))["total"]
            or 0
        )
        shares = scope_shares_for_moderation(
            SharedQA.objects.filter(published_by_id=user_id, status=SharedQA.Status.PUBLISHED), tenant
        ).count()
        return Response(
            {
                "questions_30d": questions,
                "tokens_30d": tokens,
                "shares": shares,
                "daily_questions": [
                    {"date": (start_date + timedelta(days=offset)).isoformat(),
                     "count": daily.get(start_date + timedelta(days=offset), 0)}
                    for offset in range(14)
                ],
            }
        )
