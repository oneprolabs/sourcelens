"""Bind an isolated personal LensNode to an existing tenant member."""

from uuid import UUID, uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import TenantMembership
from lens.lensnode_auth import requires_protected_run_start
from lens.models import LensNode


class Command(BaseCommand):
    help = "Bind or revoke a dedicated personal ACP LensNode without handling provider credentials."

    def add_arguments(self, parser):
        parser.add_argument("node", type=UUID)
        parser.add_argument("--user", type=int)
        parser.add_argument("--revoke", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        node = LensNode.objects.select_for_update().filter(uuid=options["node"]).first()
        if node is None:
            raise CommandError("LensNode not found.")
        user_id, revoke = options["user"], options["revoke"]
        if revoke:
            if user_id or not node.acp_subscription_only:
                raise CommandError("Use --revoke alone on a dedicated personal LensNode.")
            node.acp_subscription_user_id = None
            node.acp_subscription_authorization = None
        else:
            if not user_id:
                raise CommandError("--user is required when provisioning a personal LensNode.")
            if (
                node.enrollment_status != LensNode.EnrollmentStatus.PRIVATE_APPROVED
                or not requires_protected_run_start(node.auth_token_hash) or node.token_revoked
                or not node.owner_tenant_id
            ):
                raise CommandError("A tenant-private approved LensNode with protected credentials is required.")
            if not TenantMembership.objects.filter(
                tenant_id=node.owner_tenant_id, user_id=user_id, status="active", user__is_active=True,
            ).exists():
                raise CommandError("The selected user is not an active member of the node's tenant.")
            node.acp_subscription_only = True
            node.acp_subscription_user_id = user_id
            node.acp_subscription_authorization = uuid4()
        node.save(update_fields=[
            "acp_subscription_only", "acp_subscription_user", "acp_subscription_authorization", "updated_at",
        ])
        if revoke:
            self.stdout.write("Personal ACP binding revoked.")
        else:
            self.stdout.write(f"LENSNODE_ACP_SUBSCRIPTION_ID={node.acp_subscription_authorization}")
