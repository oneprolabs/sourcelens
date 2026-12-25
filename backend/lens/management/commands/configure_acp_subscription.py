"""Provision an isolated tenant subscription LensNode."""

from uuid import UUID, uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lens.lensnode_auth import requires_protected_run_start
from lens.models import LensNode


class Command(BaseCommand):
    help = "Provision or revoke a tenant-scoped ACP subscription LensNode without handling provider credentials."

    def add_arguments(self, parser):
        parser.add_argument("node", type=UUID)
        parser.add_argument("--revoke", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        node = LensNode.objects.select_for_update().filter(uuid=options["node"]).first()
        if node is None:
            raise CommandError("LensNode not found.")
        revoke = options["revoke"]
        if revoke:
            if not node.acp_subscription_only:
                raise CommandError("The LensNode is not a dedicated subscription node.")
            node.tenant_acp_subscription_authorization = None
        else:
            if (
                node.enrollment_status != LensNode.EnrollmentStatus.PRIVATE_APPROVED
                or not requires_protected_run_start(node.auth_token_hash) or node.token_revoked
                or not node.owner_tenant_id
            ):
                raise CommandError("A tenant-private approved LensNode with protected credentials is required.")
            node.acp_subscription_only = True
            node.tenant_acp_subscription_authorization = uuid4()
        node.save(update_fields=[
            "acp_subscription_only", "tenant_acp_subscription_authorization", "updated_at",
        ])
        if revoke:
            self.stdout.write("Tenant ACP subscription binding revoked.")
        else:
            self.stdout.write(f"LENSNODE_ACP_SUBSCRIPTION_ID={node.tenant_acp_subscription_authorization}")
