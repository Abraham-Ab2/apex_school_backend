from django.apps import AppConfig


class ChurchesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'churches'

    def ready(self):  # pragma: no cover - import for signal registration
        # Import signals to ensure receivers are registered.
        from . import signals  # noqa: F401
