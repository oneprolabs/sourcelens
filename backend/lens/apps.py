from django.apps import AppConfig


class LensConfig(AppConfig):
    """Lens application configuration."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "lens"

    def ready(self):
        """Register model signal handlers and the metering integration."""

        from django.db.models.signals import post_migrate, post_save

        from . import signals  # noqa: F401
        from .model_failover_budget import install_metering_budget
        from .model_scope import own_model_usage
        from .notification_scope import own_notification_record
        from .runtime_catalog import ensure_builtin_connections

        install_metering_budget()
        post_migrate.connect(ensure_builtin_connections, sender=self, dispatch_uid="lens.builtin_runtime_connections")

        post_save.connect(
            own_model_usage,
            sender="agentcore_metering.LLMUsage",
            dispatch_uid="lens.model_usage_scope",
        )

        post_save.connect(
            own_notification_record,
            sender="agentcore_notifier.NotificationRecord",
            dispatch_uid="lens.notification_record_scope",
        )
