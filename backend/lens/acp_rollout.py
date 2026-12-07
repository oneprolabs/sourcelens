"""Coordinate assistant opt-in with the blue/green rollback check."""

from django.conf import settings

from lens.models import GlobalSetting


def lock_acp_opt_in():
    """Serialize new opt-ins and operator checks in their enclosing transactions."""
    setting, _ = GlobalSetting.objects.select_for_update().get_or_create(
        key="deployment.acp_opt_in",
        defaults={"value": settings.LENS_ACP_OPT_IN_DEFAULT},
    )
    return setting
