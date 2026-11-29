from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from skyandes.models import CheckIn, Devolucion, Pasajero, Reserva, Rol, Usuario
from skyandes.services import (
    CheckInFueraDePlazo,
    SkyAndesError,
    cancelar_reserva_pasajero,
    registrar_check_in,
    solicitar_devolucion,
)

from .forms import PerfilPasajeroForm, RegistroPasajeroForm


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
    if _puede_acceder_como_pasajero(request.user):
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
            return redirect("pasajero")

    return render(request, "registration/login.html")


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

    return render(request, "pasajeroApp/pasajero.html", _resumen_reservas(request))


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