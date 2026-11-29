from datetime import timedelta

from django.contrib import admin
from django.contrib.admin.apps import AdminConfig
from django.db.models import Sum
from django.utils import timezone

from skyandes.models import Pago, Pasajero, Reserva, Vuelo


class SkyAndesAdminSite(admin.AdminSite):
    site_header = "SKY ANDES"
    site_title = "SKY ANDES"
    index_title = "Panel operacional"
    enable_nav_sidebar = False  # usamos sidebar propia

    def each_context(self, request):
        ctx = super().each_context(request)
        ctx["sky_sidebar"] = self.get_sidebar(request)
        return ctx

    def index(self, request, extra_context=None):
        since = timezone.now() - timedelta(days=30)
        extra = extra_context or {}
        ingresos = (
            Pago.objects.filter(estado="APROBADO", fecha_creacion__gte=since)
            .aggregate(total=Sum("monto"))["total"]
            or 0
        )
        extra["kpis"] = [
            {"label": "Reservas (30 días)", "value": Reserva.objects.filter(fecha_creacion__gte=since).count()},
            {"label": "Ingresos aprobados", "value": f"${ingresos:,.0f} CLP"},
            {"label": "Vuelos activos", "value": Vuelo.objects.filter(activo=True).count()},
            {"label": "Pasajeros registrados", "value": Pasajero.objects.count()},
        ]
        return super().index(request, extra_context=extra)

    def get_sidebar(self, request):
        app_list = self.get_app_list(request)
        by_obj = {}
        for app in app_list:
            for m in app["models"]:
                by_obj[m["object_name"].lower()] = m

        def items(*names):
            return [by_obj[n] for n in names if n in by_obj]

        return [
            {"label": "Panel operacional BI", "items": [{"name": "Dashboard", "admin_url": request.build_absolute_uri("/admin/")}]},
            {"label": "Catálogo de vuelos", "items": items("vuelo", "asiento", "aerolinea")},
            {"label": "Destinos y orígenes", "items": items("promocion", "promocionvuelo", "reserva")},
            {"label": "Usuarios y roles", "items": items("usuario", "pasajero", "rol")},
            {"label": "Operación", "items": items("pago", "ticket", "checkin", "devolucion", "notificacion", "auditoria")},
        ]


class SkyAndesAdminConfig(AdminConfig):
    default_site = "skyandes.admin_site.SkyAndesAdminSite"