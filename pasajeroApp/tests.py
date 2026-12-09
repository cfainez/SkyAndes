from datetime import datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from skyandes.models import (
    Aerolinea,
    Asiento,
    Pasajero,
    Reserva,
    ReservaPasajero,
    Rol,
    Usuario,
    Vuelo,
)


class PasajeroAuthenticationTests(TestCase):
    def setUp(self):
        self.rol_pasajero, _ = Rol.objects.get_or_create(nombre=Rol.Nombre.PASAJERO)
        self.rol_vendedor, _ = Rol.objects.get_or_create(nombre=Rol.Nombre.VENDEDOR)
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
        rol, _ = Rol.objects.get_or_create(nombre=Rol.Nombre.PASAJERO)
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


def _aware(dia, hora):
    zona = timezone.get_current_timezone()
    return timezone.make_aware(datetime.combine(dia, time(hora, 0)), zona)


class BusquedaVuelosTests(TestCase):
    """Buscador del portal y la portada: rutas, fechas, clase y cantidad."""

    @classmethod
    def setUpTestData(cls):
        cls.aerolinea = Aerolinea.objects.create(
            nombre="Sky Andes", codigo_iata="SKY", pais="Chile"
        )
        hoy = timezone.localtime(timezone.now()).date()
        cls.fecha_ida = hoy + timedelta(days=2)
        cls.fecha_regreso = hoy + timedelta(days=6)

        cls.vuelo_ida = Vuelo.objects.create(
            aerolinea=cls.aerolinea,
            numero_vuelo="SA101",
            origen="Santiago",
            destino="Lima",
            fecha_salida=_aware(cls.fecha_ida, 8),
            fecha_llegada=_aware(cls.fecha_ida, 12),
            precio_base=Decimal("80000.00"),
        )
        cls.vuelo_vuelta = Vuelo.objects.create(
            aerolinea=cls.aerolinea,
            numero_vuelo="SA102",
            origen="Lima",
            destino="Santiago",
            fecha_salida=_aware(cls.fecha_regreso, 15),
            fecha_llegada=_aware(cls.fecha_regreso, 19),
            precio_base=Decimal("85000.00"),
        )

        for fila, numero in (("1", "A"), ("1", "B"), ("2", "A")):
            Asiento.objects.create(
                vuelo=cls.vuelo_ida,
                fila=fila,
                numero=numero,
                clase=Asiento.Clase.ECONOMICA,
                precio=Decimal("50000.00"),
            )
        Asiento.objects.create(
            vuelo=cls.vuelo_ida,
            fila="3",
            numero="A",
            clase=Asiento.Clase.EJECUTIVA,
            precio=Decimal("90000.00"),
        )
        for fila, numero in (("1", "A"), ("1", "B")):
            Asiento.objects.create(
                vuelo=cls.vuelo_vuelta,
                fila=fila,
                numero=numero,
                clase=Asiento.Clase.ECONOMICA,
                precio=Decimal("60000.00"),
            )

    def _parametros(self, **cambios):
        datos = {
            "buscar": "1",
            "origen": "Santiago",
            "destino": "Lima",
            "fecha_ida": self.fecha_ida.isoformat(),
            "fecha_regreso": self.fecha_regreso.isoformat(),
            "tipo_viaje": "SOLO_IDA",
            "cantidad": "2",
        }
        datos.update(cambios)
        return datos

    def test_origenes_y_destinos_salen_de_la_base_de_datos(self):
        response = self.client.get(reverse("inicio"))

        self.assertContains(response, '<option value="Santiago">Santiago</option>')
        self.assertContains(response, '<option value="Lima">Lima</option>')

    def test_busqueda_solo_ida_lista_vuelo_precio_y_total(self):
        response = self.client.get(reverse("inicio"), self._parametros())

        self.assertContains(response, "SA101")
        self.assertContains(response, "$50000")
        self.assertContains(response, "$100000 CLP")

    def test_resultados_se_muestran_como_tarjetas_con_cuatro_datos(self):
        response = self.client.get(reverse("inicio"), self._parametros())

        self.assertContains(response, "flight-option-card")
        for dato in (
            "Salida · origen",
            "Duración",
            "Llegada · destino",
            "Costo del pasaje",
        ):
            self.assertContains(response, dato)
        # El tipo de pasaje se elige en la página de asientos, no en el buscador.
        self.assertNotContains(response, "Tipo de pasaje")
        # Vuelo de 08:00 a 12:00.
        self.assertContains(response, "4 h")

    def test_tarjetas_tienen_titulo_y_selector_para_ida(self):
        response = self.client.get(reverse("inicio"), self._parametros())

        self.assertContains(response, "Elige tu vuelo de ida")
        self.assertContains(response, 'name="ida"')
        self.assertContains(response, reverse("pasajero_asientos"))
        self.assertNotContains(response, "Elige tu vuelo de regreso")

    def test_tarjetas_tienen_titulo_y_selector_para_regreso(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="IDA_VUELTA"),
        )

        self.assertContains(response, "Elige tu vuelo de ida")
        self.assertContains(response, "Elige tu vuelo de regreso")
        self.assertContains(response, 'name="vuelta"')

    def test_rechaza_regreso_anterior_a_la_ida(self):
        anterior = (self.fecha_ida - timedelta(days=1)).isoformat()

        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="IDA_VUELTA", fecha_regreso=anterior),
        )

        self.assertContains(response, "no puede ser anterior a la de ida")

    def test_tipo_de_viaje_aparece_antes_que_los_demas_campos(self):
        html = self.client.get(reverse("inicio")).content.decode()

        posicion_tipo = html.index('name="tipo_viaje"')
        self.assertLess(posicion_tipo, html.index('name="origen"'))
        self.assertLess(posicion_tipo, html.index('name="fecha_ida"'))
        self.assertLess(posicion_tipo, html.index('name="fecha_regreso"'))

    def test_solo_ida_oculta_el_recuadro_de_fecha_de_regreso(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="SOLO_IDA"),
        )

        self.assertContains(response, 'id="campo-fecha-regreso" hidden')

    def test_ida_y_vuelta_muestra_el_recuadro_de_fecha_de_regreso(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="IDA_VUELTA"),
        )

        self.assertNotContains(response, 'id="campo-fecha-regreso" hidden')

    def test_calendario_de_ida_no_ofrece_fechas_pasadas(self):
        hoy = timezone.localtime(timezone.now()).date().isoformat()

        response = self.client.get(reverse("inicio"))

        self.assertContains(response, f'min="{hoy}"')

    def test_busqueda_ida_y_vuelta_lista_ambos_tramos(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="IDA_VUELTA"),
        )

        self.assertContains(response, "SA101")
        self.assertContains(response, "SA102")
        self.assertContains(response, "$220000 CLP")

    def test_regreso_es_obligatorio_en_ida_y_vuelta(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(tipo_viaje="IDA_VUELTA", fecha_regreso=""),
        )

        self.assertContains(response, "Indica la fecha de regreso")

    def test_buscador_no_pide_tipo_de_pasaje(self):
        response = self.client.get(reverse("inicio"), self._parametros())

        self.assertNotContains(response, 'name="clase"')
        self.assertContains(response, "La clase de pasaje se elige en el mapa de asientos")

    def test_clase_ejecutiva_usa_su_propio_precio(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(cantidad="1"),
        )

        self.assertContains(response, "$50000 CLP")

    def test_no_ofrece_vuelos_sin_asientos_suficientes(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(cantidad="4"),
        )

        self.assertNotContains(response, "SA101")

    def test_rechaza_origen_y_destino_iguales(self):
        response = self.client.get(
            reverse("inicio"),
            self._parametros(destino="Santiago"),
        )

        self.assertContains(response, "distinto del origen")

    def test_rechaza_fecha_de_ida_pasada(self):
        ayer = timezone.localtime(timezone.now()).date() - timedelta(days=1)
        response = self.client.get(
            reverse("inicio"),
            self._parametros(fecha_ida=ayer.isoformat()),
        )

        self.assertContains(response, "no puede ser anterior a hoy")

    def test_portal_pasajero_muestra_el_buscador(self):
        rol, _ = Rol.objects.get_or_create(nombre=Rol.Nombre.PASAJERO)
        usuario = Usuario.objects.create_user(
            username="buscador",
            email="buscador@skyandes.cl",
            password="ClaveSegura123",
            rol=rol,
        )
        self.client.force_login(usuario)

        response = self.client.get(reverse("pasajero"), self._parametros())

        self.assertContains(response, "CANTIDAD DE PASAJES")
        self.assertContains(response, "SA101")


class BusquedaVuelosSinDatosTests(TestCase):
    """Sin vuelos cargados el buscador debe informarlo, no romperse."""

    def test_inicio_avisa_que_no_hay_vuelos(self):
        response = self.client.get(reverse("inicio"))

        self.assertContains(response, "Aún no hay vuelos cargados")
        self.assertContains(response, "disabled")


class SeleccionAsientosTests(TestCase):
    """Página de elección de asiento para los vuelos de ida y regreso."""

    @classmethod
    def setUpTestData(cls):
        cls.aerolinea = Aerolinea.objects.create(
            nombre="Sky Andes", codigo_iata="SKY", pais="Chile"
        )
        hoy = timezone.localtime(timezone.now()).date()
        cls.vuelo_ida = Vuelo.objects.create(
            aerolinea=cls.aerolinea,
            numero_vuelo="SA201",
            origen="Santiago",
            destino="Lima",
            fecha_salida=_aware(hoy + timedelta(days=2), 8),
            fecha_llegada=_aware(hoy + timedelta(days=2), 12),
            precio_base=Decimal("80000.00"),
        )
        cls.vuelo_vuelta = Vuelo.objects.create(
            aerolinea=cls.aerolinea,
            numero_vuelo="SA202",
            origen="Lima",
            destino="Santiago",
            fecha_salida=_aware(hoy + timedelta(days=6), 15),
            fecha_llegada=_aware(hoy + timedelta(days=6), 19),
            precio_base=Decimal("85000.00"),
        )

        cls.asientos_ida = [
            Asiento.objects.create(
                vuelo=cls.vuelo_ida,
                fila=fila,
                numero=numero,
                clase=Asiento.Clase.ECONOMICA,
                precio=Decimal("50000.00"),
            )
            for fila, numero in (("1", "A"), ("1", "B"), ("2", "A"))
        ]
        cls.asiento_ocupado = Asiento.objects.create(
            vuelo=cls.vuelo_ida,
            fila="1",
            numero="C",
            clase=Asiento.Clase.ECONOMICA,
            precio=Decimal("50000.00"),
            estado=Asiento.Estado.OCUPADO,
        )
        cls.asiento_ejecutivo = Asiento.objects.create(
            vuelo=cls.vuelo_ida,
            fila="3",
            numero="A",
            clase=Asiento.Clase.EJECUTIVA,
            precio=Decimal("90000.00"),
        )
        cls.asiento_primera = Asiento.objects.create(
            vuelo=cls.vuelo_ida,
            fila="4",
            numero="A",
            clase=Asiento.Clase.PRIMERA,
            precio=Decimal("120000.00"),
        )
        cls.asientos_vuelta = [
            Asiento.objects.create(
                vuelo=cls.vuelo_vuelta,
                fila=fila,
                numero=numero,
                clase=Asiento.Clase.ECONOMICA,
                precio=Decimal("60000.00"),
            )
            for fila, numero in (("5", "A"), ("5", "B"))
        ]

        rol, _ = Rol.objects.get_or_create(nombre=Rol.Nombre.PASAJERO)
        cls.usuario = Usuario.objects.create_user(
            username="asientos",
            email="asientos@skyandes.cl",
            password="ClaveSegura123",
            rol=rol,
        )

    def _login(self):
        self.client.force_login(self.usuario)

    def _parametros(self, **cambios):
        datos = {
            "ida": self.vuelo_ida.pk,
            "clase": Asiento.Clase.ECONOMICA,
            "cantidad": "2",
        }
        datos.update(cambios)
        return datos

    def test_anonimo_es_enviado_al_login_con_retorno(self):
        response = self.client.get(reverse("pasajero_asientos"), self._parametros())

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertIn("next=", response["Location"])

    def test_login_conserva_la_pagina_de_destino(self):
        destino = reverse("pasajero_asientos") + "?ida=%s&clase=ECONOMICA&cantidad=2" % (
            self.vuelo_ida.pk
        )

        response = self.client.post(
            reverse("login"),
            {
                "username": self.usuario.username,
                "password": "ClaveSegura123",
                "next": destino,
            },
        )

        self.assertRedirects(response, destino)

    def test_sin_clase_pide_elegir_el_tipo_de_pasaje(self):
        self._login()

        response = self.client.get(reverse("pasajero_asientos"), self._parametros(clase=""))

        self.assertContains(response, "Elige la clase de tu pasaje")
        self.assertContains(response, 'name="clase"')
        self.assertContains(response, "Económica")
        self.assertNotContains(response, "Confirmar asientos")

    def test_clases_ofrecidas_solo_si_tienen_cupo_para_la_cantidad(self):
        self._login()

        una_persona = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(clase="", cantidad="1"),
        )
        self.assertContains(una_persona, "Ejecutiva")
        self.assertContains(una_persona, "Total estimado $90000")

        dos_personas = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(clase="", cantidad="2"),
        )
        self.assertNotContains(dos_personas, "Ejecutiva")

    def test_clase_debe_estar_disponible_en_todos_los_tramos(self):
        self._login()

        response = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(clase="", vuelta=self.vuelo_vuelta.pk, cantidad="1"),
        )

        # El vuelo de regreso solo tiene asientos económicos.
        self.assertContains(response, "Económica")
        self.assertNotContains(response, "Ejecutiva")

    def test_tipo_de_pasaje_incluye_caracteristicas(self):
        self._login()

        response = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(clase="", cantidad="1"),
        )

        from pasajeroApp.views import BENEFICIOS_CLASE

        self.assertEqual(
            BENEFICIOS_CLASE[Asiento.Clase.ECONOMICA],
            (
                "Bolso o mochila (45 × 35 × 20 cm)",
                "Cambio con cargo + diferencia de precio",
                "Acumulas menos: 1 Milla y 1 Punto calificable por dólar",
            ),
        )
        self.assertEqual(
            BENEFICIOS_CLASE[Asiento.Clase.EJECUTIVA],
            (
                "Bolso o mochila (45 × 35 × 20 cm)",
                "Maleta pequeña 12 kg",
                "Cambio con cargo + diferencia de precio",
                "Postulación a Upgrade de cabina con tramos",
            ),
        )
        self.assertEqual(
            BENEFICIOS_CLASE[Asiento.Clase.PRIMERA],
            (
                "Bolso o mochila (45 × 35 × 20 cm)",
                "Maleta pequeña 12 kg",
                "1 equipaje de bodega 23 kg",
                "Cambio sin cargo + diferencia de precio",
                "Devolución antes de la salida del primer vuelo",
                "Selección de asiento Premium",
                "Postulación a Upgrade de cabina con tramos",
            ),
        )

        opciones = {
            opcion["clase"]: opcion["beneficios"]
            for opcion in response.context["opciones_clase"]
        }
        for beneficios in opciones.values():
            for beneficio in beneficios:
                self.assertContains(response, beneficio)

    def test_muestra_mapa_de_asientos_del_vuelo(self):
        self._login()

        response = self.client.get(reverse("pasajero_asientos"), self._parametros())

        self.assertContains(response, "Elige tu asiento")
        self.assertContains(response, "SA201")
        for asiento in self.asientos_ida:
            self.assertContains(response, f"{asiento.fila}{asiento.numero}")
        self.assertContains(response, 'data-disponible="0"')
        self.assertNotContains(response, "3A")

    def test_muestra_ambos_tramos_en_ida_y_vuelta(self):
        self._login()

        response = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(vuelta=self.vuelo_vuelta.pk),
        )

        self.assertContains(response, "VUELO DE IDA")
        self.assertContains(response, "VUELO DE REGRESO")
        self.assertContains(response, "SA202")
        self.assertContains(response, "5A")

    def test_seleccion_valida_confirma_asientos_y_total(self):
        self._login()

        response = self.client.post(
            reverse("pasajero_asientos"),
            {
                **self._parametros(),
                "asientos_ida": [a.pk for a in self.asientos_ida[:2]],
            },
        )

        self.assertContains(response, "Asientos seleccionados")
        self.assertContains(response, "$100000")

    def test_exige_la_cantidad_de_asientos_solicitada(self):
        self._login()

        response = self.client.post(
            reverse("pasajero_asientos"),
            {
                **self._parametros(),
                "asientos_ida": [self.asientos_ida[0].pk],
            },
        )

        self.assertContains(response, "debes seleccionar 2 asientos")

    def test_no_permite_asientos_de_otro_vuelo(self):
        self._login()

        response = self.client.post(
            reverse("pasajero_asientos"),
            {
                **self._parametros(),
                "asientos_ida": [
                    self.asientos_ida[0].pk,
                    self.asientos_vuelta[0].pk,
                ],
            },
        )

        self.assertContains(response, "no pertenece al vuelo o a la clase elegida")

    def test_no_permite_asientos_ocupados(self):
        self._login()

        response = self.client.post(
            reverse("pasajero_asientos"),
            {
                **self._parametros(),
                "asientos_ida": [self.asientos_ida[0].pk, self.asiento_ocupado.pk],
            },
        )

        self.assertContains(response, "ya no está disponible")

    def test_rechaza_un_vuelo_que_no_existe(self):
        self._login()

        response = self.client.get(reverse("pasajero_asientos"), self._parametros(ida=999999))

        self.assertRedirects(response, reverse("pasajero"))

    def test_regreso_debe_ser_el_tramo_inverso(self):
        self._login()

        response = self.client.get(
            reverse("pasajero_asientos"),
            self._parametros(vuelta=self.vuelo_ida.pk),
        )

        self.assertRedirects(response, reverse("pasajero"))
