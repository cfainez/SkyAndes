"""Búsqueda de vuelos disponibles para el portal y la portada (RF-03).

La búsqueda es de solo lectura: filtra los vuelos activos y vendibles de la
base de datos y calcula el precio por pasajero según la clase elegida.
"""

from datetime import datetime, time, timedelta

from django.utils import timezone

from skyandes.models import Vuelo

from .forms import BusquedaVueloForm

ESTADOS_VENDIBLES = BusquedaVueloForm.ESTADOS_VENDIBLES


def _rango_del_dia(fecha):
    """Rango [inicio, fin) del día en la zona horaria del proyecto."""
    zona = timezone.get_current_timezone()
    inicio = timezone.make_aware(datetime.combine(fecha, time.min), zona)
    return inicio, inicio + timedelta(days=1)


def _formatear_duracion(delta):
    """Devuelve la duración legible, por ejemplo '3 h 45 min'."""
    total_minutos = int(delta.total_seconds() // 60)
    horas, minutos = divmod(total_minutos, 60)
    if horas and minutos:
        return f"{horas} h {minutos:02d} min"
    if horas:
        return f"{horas} h"
    return f"{minutos} min"


def _opciones_por_clase(asientos, cantidad):
    """Clases con cupo suficiente y sus asientos disponibles."""
    por_clase = {}
    for asiento in asientos:
        if asiento.esta_disponible:
            por_clase.setdefault(asiento.clase, []).append(asiento)
    return {
        clase: asientos_clase
        for clase, asientos_clase in por_clase.items()
        if len(asientos_clase) >= cantidad
    }


def _tramo(origen, destino, fecha, cantidad):
    """Vuelos de un tramo (ida o regreso) con precio desde y disponibilidad.

    La clase se elige después, en la página de asientos, por lo que aquí se
    muestra el precio más bajo entre las clases con cupo para la cantidad
    solicitada.
    """
    inicio, fin = _rango_del_dia(fecha)
    ahora = timezone.now()
    if inicio < ahora:
        inicio = ahora

    vuelos = (
        Vuelo.objects.filter(
            activo=True,
            estado__in=ESTADOS_VENDIBLES,
            origen__iexact=origen,
            destino__iexact=destino,
            fecha_salida__gte=inicio,
            fecha_salida__lt=fin,
        )
        .select_related("aerolinea")
        .prefetch_related("asientos")
        .order_by("fecha_salida")
    )

    resultados = []
    for vuelo in vuelos:
        asientos = list(vuelo.asientos.all())

        if asientos:
            opciones = _opciones_por_clase(asientos, cantidad)
            if not opciones:
                # No hay ninguna clase con asientos suficientes.
                continue
            precios = {
                clase: min(asiento.precio for asiento in grupo)
                for clase, grupo in opciones.items()
            }
            precio = min(precios.values())
            disponibles = len(opciones[min(precios, key=precios.get)])
            sin_asientos = False
        else:
            # Vuelo sin inventario cargado: se usa el precio base como referencia.
            disponibles = 0
            precio = vuelo.precio_base
            sin_asientos = True

        resultados.append(
            {
                "vuelo": vuelo,
                "precio": precio,
                "total": precio * cantidad,
                "asientos_disponibles": disponibles,
                "sin_asientos": sin_asientos,
                "duracion": _formatear_duracion(
                    vuelo.fecha_llegada - vuelo.fecha_salida
                ),
            }
        )
    return resultados


def buscar_vuelos(datos):
    """Devuelve los tramos de ida y regreso con el total estimado."""
    origen = datos["origen"]
    destino = datos["destino"]
    cantidad = datos["cantidad"]
    es_ida_vuelta = datos["tipo_viaje"] == BusquedaVueloForm.TipoViaje.IDA_VUELTA

    ida = _tramo(origen, destino, datos["fecha_ida"], cantidad)
    vuelta = []
    if es_ida_vuelta:
        vuelta = _tramo(destino, origen, datos["fecha_regreso"], cantidad)

    total_estimado = None
    if ida:
        total_estimado = min(item["total"] for item in ida)
        if es_ida_vuelta:
            total_estimado = (
                total_estimado + min(item["total"] for item in vuelta)
                if vuelta
                else None
            )

    return {
        "tramos_ida": ida,
        "tramos_vuelta": vuelta,
        "es_ida_vuelta": es_ida_vuelta,
        "total_estimado": total_estimado,
        "cantidad": cantidad,
    }


def contexto_busqueda(request):
    """Contexto del buscador para el portal y la portada.

    Los resultados solo se calculan cuando el formulario se envía con
    ``buscar=1``; así las páginas se muestran normales al entrar.
    """
    formulario = BusquedaVueloForm()
    contexto = {
        "busqueda_form": formulario,
        "hay_rutas": formulario.hay_rutas,
        "busqueda_realizada": False,
    }
    if request.GET.get("buscar") != "1":
        return contexto

    formulario = BusquedaVueloForm(request.GET)
    contexto["busqueda_form"] = formulario
    contexto["busqueda_realizada"] = True
    if formulario.is_valid():
        contexto.update(buscar_vuelos(formulario.cleaned_data))
    return contexto
