from django.apps import AppConfig
from django.contrib.admin.apps import AdminConfig


class SkyandesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "skyandes"
    verbose_name = "SkyAndes - Gestión Operacional"


class SkyAndesAdminConfig(AdminConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "django.contrib.admin"
    default_site = "admin_site.SkyAndesAdminSite"
