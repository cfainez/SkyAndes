from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from skyandes.models import (
    Asiento,
    CheckIn,
    Devolucion,
    Pasajero,
    Reserva,
    Rol,
    Usuario,
    Vuelo,
)
from skyandes.services import (
    CheckInFueraDePlazo,
    SkyAndesError,
    cancelar_reserva_pasajero,
    registrar_check_in,
    solicitar_devolucion,
)

from .busqueda import ESTADOS_VENDIBLES, contexto_busqueda
from .forms import BusquedaVueloForm, PerfilPasajeroForm, RegistroPasajeroForm


BENEFICIOS_CLASE = {
    Asiento.Clase.ECONOMICA: (
        "Bolso o mochila (45 × 35 × 20 cm)",
        "Cambio con cargo + diferencia de precio",
        "Acumulas menos: 1 Milla y 1 Punto calificable por dólar",
    ),
    Asiento.Clase.EJECUTIVA: (
        "Bolso o mochila (45 × 35 × 20 cm)",
        "Maleta pequeña 12 kg",
        "Cambio con cargo + diferencia de precio",
        "Postulación a Upgrade de cabina con tramos",
    ),
    Asiento.Clase.PRIMERA: (
        "Bolso o mochila (45 × 35 × 20 cm)",
        "Maleta pequeña 12 kg",
        "1 equipaje de bodega 23 kg",
        "Cambio sin cargo + diferencia de precio",
        "Devolución antes de la salida del primer vuelo",
        "Selección de asiento Premium",
        "Postulación a Upgrade de cabina con tramos",
    ),
}


def _puede_acceder_como_pasajero(usuario):
    return (
        usuario.is_authenticated
        and usuario.is_active
        and usuario.estado == Usuario.Estado.ACTIVO
        and usuario.rol_id is not None
        and usuario.rol.activo
        and usuario.rol.nombre == Rol.Nombre.PASAJERO
    )


def login_view(request):
    siguiente = request.POST.get("next") or request.GET.get("next")

    if _puede_acceder_como_pasajero(request.user):
        if _destino_seguro(request, siguiente):
            return redirect(siguiente)
        return redirect("pasajero")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        usuario = authenticate(request, username=username, password=password)

        if usuario is None:
            messages.error(request, "Usuario o contraseña incorrectos.")
        elif usuario.estado != Usuario.Estado.ACTIVO:
            messages.error(request, "Tu cuenta no está activa. Contacta con soporte.")
        elif not _puede_acceder_como_pasajero(usuario):
            messages.error(request, "Esta interfaz está disponible solo para pasajeros.")
        else:
            login(request, usuario)
            if _destino_seguro(request, siguiente):
                return redirect(siguiente)
            return redirect("pasajero")

    return render(request, "registration/login.html", {"next": siguiente or ""})


def _destino_seguro(request, destino):
    """Evita redirecciones abiertas al volver desde el login."""
    return bool(destino) and url_has_allowed_host_and_scheme(
        destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    )


def _perfil_pasajero(request):
    return Pasajero.objects.filter(usuario=request.user).first()


def _reservas_pasajero(request):
    perfil = _perfil_pasajero(request)
    if not perfil:
        return Reserva.objects.none()
    return (
        Reserva.objects.filter(usuario=request.user, pasajeros__pasajero=perfil)
        .select_related("vuelo", "vuelo__aerolinea", "promocion")
        .prefetch_related(
            "pasajeros__asiento",
            "pasajeros__ticket__check_in",
            "devoluciones",
        )
        .distinct()
        .order_by("-fecha_creacion")
    )


def _estado_checkin(reserva, ahora):
    salida = reserva.vuelo.fecha_salida
    apertura = salida - timedelta(hours=48)
    cierre = salida - timedelta(hours=2)
    if ahora < apertura:
        return "pendiente", "Disponible 48 h antes"
    if ahora > cierre:
        return "cerrado", "Cerrado (menos de 2 h)"
    return "disponible", "Disponible"


def _resumen_reservas(request):
    """Contexto común del portal y del perfil: vuelos comprados e historial."""
    ahora = timezone.now()
    reservas = list(_reservas_pasajero(request))

    vuelos_comprados = []
    historial = []
    for reserva in reservas:
        rps = list(reserva.pasajeros.all())
        checkins = [rp.ticket.check_in for rp in rps if hasattr(rp, "ticket") and hasattr(rp.ticket, "check_in")]
        estado_checkin, checkin_label = _estado_checkin(reserva, ahora)
        horas_restantes = (reserva.vuelo.fecha_salida - ahora).total_seconds() / 3600
        puede_cancelar = reserva.estado in (Reserva.Estado.PENDIENTE_PAGO, Reserva.Estado.CONFIRMADA) and horas_restantes > 72
        puede_reembolso = reserva.estado in (Reserva.Estado.CONFIRMADA, Reserva.Estado.CANCELADA)
        tiene_devolucion = reserva.devoluciones.exists()
        todos_checkin = bool(rps) and len(checkins) == len(rps)

        item = {
            "obj": reserva,
            "rps": rps,
            "checkins": checkins,
            "estado_checkin": estado_checkin,
            "checkin_label": checkin_label,
            "puede_cancelar": puede_cancelar,
            "puede_reembolso": puede_reembolso and not tiene_devolucion,
            "tiene_devolucion": tiene_devolucion,
            "todos_checkin": todos_checkin,
            "horas_restantes": max(0, int(horas_restantes)),
        }

        if reserva.estado in (Reserva.Estado.PENDIENTE_PAGO, Reserva.Estado.CONFIRMADA):
            vuelos_comprados.append(item)
        historial.append(item)

    return {
        "perfil": _perfil_pasajero(request),
        "vuelos_comprados": vuelos_comprados,
        "historial": historial,
        "ahora": ahora,
    }


@login_required(login_url="login")
def pasajero_view(request):
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    contexto = _resumen_reservas(request)
    contexto["busqueda_ancla"] = "buscador"
    contexto.update(contexto_busqueda(request))
    return render(request, "pasajeroApp/pasajero.html", contexto)


def _clave_asiento(valor):
    """Ordena filas y números de asiento de forma natural (1, 2, 10, A...)."""
    valor = str(valor)
    return (0, int(valor), "") if valor.isdigit() else (1, 0, valor)


def _mapa_asientos(vuelo, clase):
    """Agrupa los asientos de la clase elegida por fila, listos para pintar."""
    filas = {}
    for asiento in vuelo.asientos.filter(clase=clase):
        filas.setdefault(asiento.fila, []).append(asiento)
    return [
        {
            "fila": fila,
            "asientos": sorted(asientos, key=lambda a: _clave_asiento(a.numero)),
        }
        for fila, asientos in sorted(filas.items(), key=lambda par: _clave_asiento(par[0]))
    ]


def _vuelo_para_asientos(vuelo_id):
    """Vuelo vendible y futuro; ``None`` si el id no es válido."""
    if not vuelo_id:
        return None
    return (
        Vuelo.objects.filter(
            pk=vuelo_id,
            activo=True,
            estado__in=ESTADOS_VENDIBLES,
            fecha_salida__gte=timezone.now(),
        )
        .select_related("aerolinea")
        .first()
    )


def _opciones_clase(vuelos, cantidad):
    """Clases con cupo suficiente en todos los tramos, con su precio estimado.

    El tipo de pasaje (clase) se elige aquí, dentro de la selección de asiento,
    y no en el buscador de vuelos.
    """
    opciones = {}
    for clase, etiqueta in Asiento.Clase.choices:
        por_tramo = []
        for vuelo in vuelos:
            disponibles = [
                asiento
                for asiento in vuelo.asientos.all()
                if asiento.clase == clase and asiento.esta_disponible
            ]
            if len(disponibles) < cantidad:
                break
            por_tramo.append(disponibles)
        else:
            precios = [min(asiento.precio for asiento in grupo) for grupo in por_tramo]
            opciones[clase] = {
                "clase": clase,
                "etiqueta": etiqueta,
                "precio_desde": sum(precios),
                "total": sum(precio * cantidad for precio in precios),
                "disponibles": min(len(grupo) for grupo in por_tramo),
                "beneficios": BENEFICIOS_CLASE.get(clase, ()),
            }
    return opciones


def _validar_asientos(vuelo, ids, cantidad, clase):
    """Devuelve los asientos elegidos o lanza ``SkyAndesError``."""
    if len(ids) != len(set(ids)):
        raise SkyAndesError("no puedes repetir el mismo asiento.")
    if len(ids) != cantidad:
        raise SkyAndesError(
            f"debes seleccionar {cantidad} asiento{'s' if cantidad != 1 else ''}."
        )
    asientos = list(vuelo.asientos.filter(pk__in=ids, clase=clase))
    if len(asientos) != cantidad:
        raise SkyAndesError(
            "alguno de los asientos no pertenece al vuelo o a la clase elegida."
        )
    if any(not asiento.esta_disponible for asiento in asientos):
        raise SkyAndesError("uno de los asientos ya no está disponible.")
    return sorted(asientos, key=lambda a: (_clave_asiento(a.fila), _clave_asiento(a.numero)))


@login_required(login_url="login")
def asientos_view(request):
    """Elección de asiento dentro de los vuelos de ida y/o regreso elegidos."""
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    datos = request.POST if request.method == "POST" else request.GET
    try:
        cantidad = int(datos.get("cantidad", ""))
    except (TypeError, ValueError):
        cantidad = 0

    if not 1 <= cantidad <= BusquedaVueloForm.MAX_PASAJES:
        messages.error(request, "La selección de asientos no es válida. Vuelve a buscar tu vuelo.")
        return redirect("pasajero")

    ida = _vuelo_para_asientos(datos.get("ida"))
    if ida is None:
        messages.error(request, "El vuelo de ida ya no está disponible. Vuelve a buscar tu vuelo.")
        return redirect("pasajero")

    vuelta = None
    if datos.get("vuelta"):
        vuelta = _vuelo_para_asientos(datos.get("vuelta"))
        if (
            vuelta is None
            or vuelta.pk == ida.pk
            or vuelta.origen != ida.destino
            or vuelta.destino != ida.origen
            or vuelta.fecha_salida <= ida.fecha_salida
        ):
            messages.error(request, "El vuelo de regreso no es compatible con el de ida.")
            return redirect("pasajero")

    vuelos = [ida] + ([vuelta] if vuelta is not None else [])
    opciones_clase = _opciones_clase(vuelos, cantidad)
    if not opciones_clase:
        messages.error(
            request,
            "Los vuelos elegidos ya no tienen asientos suficientes para tu viaje. "
            "Vuelve a buscar tu vuelo.",
        )
        return redirect("pasajero")

    clase = datos.get("clase", "")
    if clase not in opciones_clase:
        if clase:
            messages.error(
                request,
                "La clase elegida ya no tiene asientos suficientes para todo el viaje. "
                "Elige otra clase.",
            )
        return render(
            request,
            "pasajeroApp/asientos.html",
            {
                "elegir_clase": True,
                "opciones_clase": list(opciones_clase.values()),
                "cantidad": cantidad,
                "ida": ida,
                "vuelta": vuelta,
                "tramos": [],
            },
        )

    clase_etiqueta = dict(Asiento.Clase.choices)[clase]
    tramos = []
    for etiqueta, prefijo, vuelo in (
        ("Vuelo de ida", "asientos_ida", ida),
        ("Vuelo de regreso", "asientos_vuelta", vuelta),
    ):
        if vuelo is None:
            continue
        mapa = _mapa_asientos(vuelo, clase)
        disponibles = [
            asiento for fila in mapa for asiento in fila["asientos"] if asiento.esta_disponible
        ]
        tramos.append(
            {
                "etiqueta": etiqueta,
                "prefijo": prefijo,
                "vuelo": vuelo,
                "mapa": mapa,
                "precio_desde": min(asiento.precio for asiento in disponibles),
                "seleccionados": set(),
                "subtotal": None,
            }
        )

    contexto = {
        "elegir_clase": False,
        "opciones_clase": [],
        "tramos": tramos,
        "clase": clase,
        "clase_etiqueta": clase_etiqueta,
        "cantidad": cantidad,
        "ida": ida,
        "vuelta": vuelta,
        "seleccion_confirmada": False,
        "total_seleccionado": None,
        "total_estimado": sum(
            tramo["precio_desde"] * cantidad for tramo in tramos
        ),
    }

    if request.method == "POST":
        valido = True
        for tramo in tramos:
            try:
                seleccion = _validar_asientos(
                    tramo["vuelo"],
                    request.POST.getlist(tramo["prefijo"]),
                    cantidad,
                    clase,
                )
            except SkyAndesError as exc:
                messages.error(request, f"{tramo['etiqueta']}: {exc}")
                valido = False
                continue
            tramo["seleccionados"] = {asiento.pk for asiento in seleccion}
            tramo["subtotal"] = sum(asiento.precio for asiento in seleccion)

        if valido:
            elegidos = ", ".join(
                f"{tramo['etiqueta']}: "
                + ", ".join(
                    f"{asiento.fila}{asiento.numero}"
                    for asiento in sorted(
                        tramo["vuelo"].asientos.filter(pk__in=tramo["seleccionados"]),
                        key=lambda a: (_clave_asiento(a.fila), _clave_asiento(a.numero)),
                    )
                )
                for tramo in tramos
            )
            messages.success(request, f"Asientos seleccionados. {elegidos}.")
            contexto["seleccion_confirmada"] = True
            contexto["total_seleccionado"] = sum(tramo["subtotal"] for tramo in tramos)

    return render(request, "pasajeroApp/asientos.html", contexto)


@require_POST
def logout_view(request):
    logout(request)
    return redirect("inicio")

def registro_view(request):
    if _puede_acceder_como_pasajero(request.user):
        return redirect("pasajero")

    form = RegistroPasajeroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        login(request, usuario)
        messages.success(request, "Tu cuenta fue creada correctamente.")
        return redirect("perfil_pasajero")

    return render(request, "registration/registro.html", {"form": form})


@login_required(login_url="login")
def perfil_view(request):
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    perfil = Pasajero.objects.filter(usuario=request.user).first()
    if perfil is None:
        perfil = Pasajero(
            usuario=request.user,
            nombre_completo=request.user.get_full_name() or request.user.username,
            rut=request.user.rut or None,
            email=request.user.email,
            telefono=request.user.telefono,
        )

    form = PerfilPasajeroForm(request.POST or None, instance=perfil)
    if request.method == "POST" and form.is_valid():
        perfil = form.save(commit=False)
        perfil.usuario = request.user
        perfil.save()

        request.user.email = perfil.email
        request.user.rut = perfil.rut
        request.user.telefono = perfil.telefono
        nombre_partes = perfil.nombre_completo.split(maxsplit=1)
        request.user.first_name = nombre_partes[0] if nombre_partes else ""
        request.user.last_name = nombre_partes[1] if len(nombre_partes) > 1 else ""
        request.user.save(update_fields=["email", "rut", "telefono", "first_name", "last_name"])

        messages.success(request, "Perfil actualizado.")
        return redirect("pasajero")

    contexto = _resumen_reservas(request)
    contexto["perfil"] = perfil
    contexto["form"] = form
    return render(request, "pasajeroApp/perfil.html", contexto)


@login_required(login_url="login")
@require_POST
def checkin_view(request, reserva_id):
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    reserva = get_object_or_404(_reservas_pasajero(request), pk=reserva_id)
    perfil = _perfil_pasajero(request)
    rps = list(reserva.pasajeros.select_related("ticket__check_in", "reserva__vuelo"))
    rp = next((r for r in rps if r.pasajero_id == perfil.id), None)
    if rp is None:
        messages.error(request, "No se encontró tu pasaje en esta reserva.")
        return redirect("pasajero")

    try:
        registrar_check_in(rp.pk, acepta_politicas=True, usuario=request.user)
        messages.success(request, f"Check-in realizado para la reserva {reserva.codigo_reserva}.")
    except CheckInFueraDePlazo as exc:
        messages.error(request, str(exc))
    except SkyAndesError as exc:
        messages.error(request, str(exc))
    except Exception:
        messages.error(request, "No se pudo completar el check-in. Verifica la ventana de 48 a 2 horas antes del vuelo.")
    return redirect("pasajero")


@login_required(login_url="login")
@require_POST
def cancelar_reserva_view(request, reserva_id):
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    reserva = get_object_or_404(_reservas_pasajero(request), pk=reserva_id)
    try:
        cancelar_reserva_pasajero(reserva_id=reserva.pk, usuario=request.user)
        messages.success(request, f"Reserva {reserva.codigo_reserva} cancelada.")
    except SkyAndesError as exc:
        messages.error(request, str(exc))
    return redirect("pasajero")


@login_required(login_url="login")
@require_POST
def reembolso_view(request, reserva_id):
    if not _puede_acceder_como_pasajero(request.user):
        raise PermissionDenied

    reserva = get_object_or_404(_reservas_pasajero(request), pk=reserva_id)
    if reserva.devoluciones.exists():
        messages.error(request, "Esta reserva ya tiene una solicitud de devolución.")
        return redirect("pasajero")
    if reserva.estado not in (Reserva.Estado.CONFIRMADA, Reserva.Estado.CANCELADA):
        messages.error(request, "Solo puedes solicitar reembolso para reservas confirmadas o canceladas.")
        return redirect("pasajero")

    try:
        solicitar_devolucion(
            reserva_id=reserva.pk,
            monto=reserva.total,
            motivo=request.POST.get("motivo", "Solicitud de reembolso desde portal pasajero"),
            tipo=Devolucion.Tipo.REEMBOLSO,
            usuario=request.user,
        )
        messages.success(request, f"Solicitud de reembolso enviada para {reserva.codigo_reserva}.")
    except SkyAndesError as exc:
        messages.error(request, str(exc))
    except Exception:
        messages.error(request, "No se pudo registrar la solicitud de reembolso.")
    return redirect("pasajero")