from django.contrib import admin
from django.urls import path
from . import views
from pasajeroApp import views as pasajero_views


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.inicio, name='inicio'),
    path('login/', pasajero_views.login_view, name='login'),
    path('logout/', pasajero_views.logout_view, name='logout'),
    path('pasajero/', pasajero_views.pasajero_view, name='pasajero'),
    path('pasajero/asientos/', pasajero_views.asientos_view, name='pasajero_asientos'),
    path('registro/', pasajero_views.registro_view, name='registro'),
    path('pasajero/perfil/', pasajero_views.perfil_view, name='perfil_pasajero'),
    path('pasajero/reservas/<int:reserva_id>/checkin/', pasajero_views.checkin_view, name='pasajero_checkin'),
    path('pasajero/reservas/<int:reserva_id>/cancelar/', pasajero_views.cancelar_reserva_view, name='pasajero_cancelar'),
    path('pasajero/reservas/<int:reserva_id>/reembolso/', pasajero_views.reembolso_view, name='pasajero_reembolso'),
]
