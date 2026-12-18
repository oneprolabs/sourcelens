"""Tenant administration endpoints for tenant-scoped settings."""

from django.db import transaction
from django.utils.functional import cached_property
from rest_framework import mixins, viewsets
from rest_framework.exceptions import PermissionDenied

from accounts.access import get_user_tenant
from accounts.audit import record_audit
from accounts.delegation import get_active_delegation
from accounts.permissions import HasTenantAdminAccess
from lens.assistant_lifecycle import sync_smart_collaboration_assistant
from lens.models import TenantSetting
from lens.serializers import TenantSettingSerializer


class TenantSettingViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Manage tenant-scoped settings in the current tenant only."""

    permission_classes = [HasTenantAdminAccess]
    serializer_class = TenantSettingSerializer
    lookup_field = "key"
    lookup_value_regex = "[^/]+"
    pagination_class = None

    @cached_property
    def tenant(self):
        """Resolve tenant from membership or a validated delegation."""

        tenant = get_user_tenant(self.request.user)
        if tenant is None:
            raise PermissionDenied("An active tenant is required.")
        return tenant

    def get_queryset(self):
        """Scope settings to the effective tenant."""

        return TenantSetting.objects.filter(tenant=self.tenant)

    def get_serializer_context(self):
        """Expose the effective tenant to setting validation."""

        context = super().get_serializer_context()
        context["tenant"] = self.tenant
        return context

    def audit(self, action, key):
        """Record actor and key without storing configuration values."""

        record_audit(
            action=action,
            request=self.request,
            tenant=self.tenant,
            actor=self.request.user,
            delegation=get_active_delegation(self.request.user),
            resource_type="tenant_setting",
            resource_id=key,
        )

    @transaction.atomic
    def perform_create(self, serializer):
        """Save a tenant setting and refresh derived runtime state."""

        setting = serializer.save(tenant=self.tenant)
        sync_smart_collaboration_assistant(self.tenant)
        self.audit("tenant_setting.create", setting.key)

    @transaction.atomic
    def perform_update(self, serializer):
        """Update a tenant setting and refresh derived runtime state."""

        setting = serializer.save()
        sync_smart_collaboration_assistant(self.tenant)
        self.audit("tenant_setting.update", setting.key)

    @transaction.atomic
    def perform_destroy(self, instance):
        """Delete a tenant setting and refresh derived runtime state."""

        key = instance.key
        instance.delete()
        sync_smart_collaboration_assistant(self.tenant)
        self.audit("tenant_setting.delete", key)
