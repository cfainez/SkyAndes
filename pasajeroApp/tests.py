from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from skyandes.models import (
    Aerolinea,
    Pasajero,
    Reserva,
    ReservaPasajero,
    Rol,
    Usuario,
    Vuelo,
)


class PasajeroAuthenticationTests(TestCase):
    def setUp(self):
        self.rol_pasajero = Rol.objects.create(nombre=Rol.Nombre.PASAJERO)
        self.rol_vendedor = Rol.objects.create(nombre=Rol.Nombre.VENDEDOR)
        self.pasajero = Usuario.objects.create_user(
            username="pasajero",
            email="pasajero@skyandes.cl",
            password="ClaveSegura123",
            first_name="Ana",
            last_name="Pasajera",
            rol=self.rol_pasajero,
        )
        self.vendedor = Usuario.objects.create_user(
            username="vendedor",
            email="vendedor@skyandes.cl",
            password="ClaveSegura123",
            rol=self.rol_vendedor,
        )

    def test_passenger_login_redirects_to_passenger_page(self):
        response = self.client.post(
            reverse("login"),
            {"username": "pasajero", "password": "ClaveSegura123"},
        )

        self.assertRedirects(response, reverse("pasajero"))
        response = self.client.get(reverse("pasajero"))
        self.assertContains(response, "Hola, Ana Pasajera")
        self.assertContains(response, "pasajero@skyandes.cl")
        self.assertContains(response, 'href="/#vuelos"')

    def test_login_rejects_non_passenger_role(self):
        response = self.client.post(
            reverse("login"),
            {"username": "vendedor", "password": "ClaveSegura123"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "solo para pasajeros")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_rejects_inactive_account(self):
        self.pasajero.estado = Usuario.Estado.BLOQUEADO
        self.pasajero.save(update_fields=["estado"])

        response = self.client.post(
            reverse("login"),
            {"username": "pasajero", "password": "ClaveSegura123"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tu cuenta no está activa")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_passenger_page_requires_authentication_and_passenger_role(self):
        response = self.client.get(reverse("pasajero"))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('pasajero')}",
        )

        self.client.force_login(self.vendedor)
        response = self.client.get(reverse("pasajero"))
        self.assertEqual(response.status_code, 403)

    def test_logout_ends_session(self):
        self.client.force_login(self.pasajero)

        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, reverse("inicio"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_home_shows_login_or_passenger_actions_based_on_session(self):
        response = self.client.get(reverse("inicio"))
        self.assertContains(response, 'href="/login/"')

        self.client.force_login(self.pasajero)
        response = self.client.get(reverse("inicio"))
        self.assertContains(response, 'href="/pasajero/">Mi sesión</a>')
        self.assertContains(response, 'action="/logout/"')

    def test_registration_creates_passenger_account(self):
        response = self.client.post(
            reverse("registro"),
            {
                "username": "nuevo",
                "email": "nuevo@skyandes.cl",
                "first_name": "Nuevo",
                "last_name": "Pasajero",
                "rut": "12.345.678-9",
                "pasaporte": "",
                "telefono": "987654321",
                "password1": "ClaveSegura123",
                "password2": "ClaveSegura123",
            },
        )

        self.assertRedirects(response, reverse("perfil_pasajero"))
        usuario = Usuario.objects.get(username="nuevo")
        self.assertEqual(usuario.rut, "12.345.678-9")
        self.assertTrue(Pasajero.objects.filter(usuario=usuario).exists())

    def test_profile_updates_passenger_and_user(self):
        self.client.force_login(self.pasajero)
        perfil = Pasajero.objects.create(
            usuario=self.pasajero,
            nombre_completo="Ana Pasajera",
            rut="12.345.678-9",
            email=self.pasajero.email,
        )

        response = self.client.post(
            reverse("perfil_pasajero"),
            {
                "nombre_completo": "Ana María Pasajera",
                "rut": "12.345.678-9",
                "pasaporte": "",
                "email": "ana.actualizada@skyandes.cl",
                "telefono": "912345678",
            },
        )

        self.assertRedirects(response, reverse("pasajero"))
        perfil.refresh_from_db()
        self.pasajero.refresh_from_db()
        self.assertEqual(perfil.nombre_completo, "Ana María Pasajera")
        self.assertEqual(perfil.telefono, "912345678")
        self.assertEqual(self.pasajero.email, "ana.actualizada@skyandes.cl")


class PerfilPasajeroOpcionesTests(TestCase):
    def setUp(self):
        rol = Rol.objects.create(nombre=Rol.Nombre.PASAJERO)
        self.usuario = Usuario.objects.create_user(
            username="camila",
            email="camila@skyandes.cl",
            password="ClaveSegura123",
            first_name="Camila",
            last_name="Viajera",
            rol=rol,
        )
        perfil = Pasajero.objects.create(
            usuario=self.usuario,
            nombre_completo="Camila Viajera",
            rut="12.345.678-9",
            email=self.usuario.email,
        )
        aerolinea = Aerolinea.objects.create(nombre="Sky Andes", codigo_iata="SA")
        ahora = timezone.now()

        vuelo_lejano = Vuelo.objects.create(
            aerolinea=aerolinea,
            numero_vuelo="SA100",
            origen="SCL",
            destino="MVD",
            fecha_salida=ahora + timedelta(days=5),
            fecha_llegada=ahora + timedelta(days=5, hours=2),
            precio_base=Decimal("100000"),
        )
        self.reserva_lejana = Reserva.objects.create(
            usuario=self.usuario,
            vuelo=vuelo_lejano,
            estado=Reserva.Estado.CONFIRMADA,
            total=Decimal("100000"),
        )

        vuelo_cercano = Vuelo.objects.create(
            aerolinea=aerolinea,
            numero_vuelo="SA200",
            origen="SCL",
            destino="BUE",
            fecha_salida=ahora + timedelta(hours=24),
            fecha_llegada=ahora + timedelta(hours=27),
            precio_base=Decimal("80000"),
        )
        self.reserva_cercana = Reserva.objects.create(
            usuario=self.usuario,
            vuelo=vuelo_cercano,
            estado=Reserva.Estado.CONFIRMADA,
            total=Decimal("80000"),
        )

        for reserva in (self.reserva_lejana, self.reserva_cercana):
            ReservaPasajero.objects.create(
                reserva=reserva,
                pasajero=perfil,
                tarifa=reserva.total,
            )

    def test_perfil_muestra_todas_las_opciones_y_acciones(self):
        self.client.force_login(self.usuario)

        response = self.client.get(reverse("perfil_pasajero"))

        self.assertEqual(response.status_code, 200)
        for texto in (
            "Ver datos del perfil",
            "Editar datos",
            "Vuelos comprados",
            "Check-in en línea",
            "Cancelar viaje",
            "Solicitar reembolso",
            "Historial de vuelos",
            "Buscar vuelos y pasajes",
        ):
            self.assertContains(response, texto)

        self.assertContains(response, 'href="/#vuelos"')

        self.assertContains(
            response,
            reverse("pasajero_checkin", args=[self.reserva_cercana.pk]),
        )
        self.assertContains(
            response,
            reverse("pasajero_cancelar", args=[self.reserva_lejana.pk]),
        )
        self.assertContains(
            response,
            reverse("pasajero_reembolso", args=[self.reserva_lejana.pk]),
        )
