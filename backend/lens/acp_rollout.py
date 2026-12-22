"""Coordinate assistant opt-in with the blue/green rollback check."""

from django.conf import settings

from lens.models import GlobalSetting

ACP_OPT_IN_KEY = "deployment.acp_opt_in"


def acp_opt_in_enabled():
    """Read the same deployment policy used when binding a connection."""

    setting = GlobalSetting.objects.filter(key=ACP_OPT_IN_KEY).first()
    return (setting.value if setting else settings.LENS_ACP_OPT_IN_DEFAULT) is True


def lock_acp_opt_in():
    """Serialize new opt-ins and operator checks in their enclosing transactions."""
    setting, _ = GlobalSetting.objects.select_for_update().get_or_create(
        key=ACP_OPT_IN_KEY,
        defaults={"value": settings.LENS_ACP_OPT_IN_DEFAULT},
    )
    return setting
