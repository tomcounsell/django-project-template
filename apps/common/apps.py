from django.apps import AppConfig


class CommonConfig(AppConfig):
    name = "apps.common"
    label = "common"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from apps.common import sign_in_lock  # noqa: F401  (signal receivers)
