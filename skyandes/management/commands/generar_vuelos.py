from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from skyandes.models import Aerolinea, Asiento, Vuelo

# Red completa entre aeropuertos chilenos: cada aeropuerto es origen y destino
# de todos los demás.
AEROPUERTOS = (
    {"codigo": "SCL", "nombre": "Santiago (SCL)"},
    {"codigo": "ANF", "nombre": "Antofagasta (ANF)"},
    {"codigo": "IQQ", "nombre": "Iquique (IQQ)"},
    {"codigo": "CCP", "nombre": "Concepción (CCP)"},
    {"codigo": "PMC", "nombre": "Puerto Montt (PMC)"},
    {"codigo": "PUQ", "nombre": "Punta Arenas (PUQ)"},
)

# Duración en minutos entre cada par de aeropuertos (la relación es simétrica).
DURACIONES_MINUTOS = {
    ("SCL", "ANF"): 120,
    ("SCL", "IQQ"): 155,
    ("SCL", "CCP"): 65,
    ("SCL", "PMC"): 105,
    ("SCL", "PUQ"): 210,
    ("ANF", "IQQ"): 65,
    ("ANF", "CCP"): 130,
    ("ANF", "PMC"): 185,
    ("ANF", "PUQ"): 275,
    ("IQQ", "CCP"): 160,
    ("IQQ", "PMC"): 220,
    ("IQQ", "PUQ"): 305,
    ("CCP", "PMC"): 85,
    ("CCP", "PUQ"): 185,
    ("PMC", "PUQ"): 125,
}

# Tres frecuencias diarias por par origen→destino.
HORARIOS_A = (time(6, 30), time(12, 15), time(19, 40))
HORARIOS_B = (time(8, 45), time(14, 30), time(21, 50))

PRECIO_BASE_MINIMO = Decimal("20000")
PRECIO_POR_MINUTO = Decimal("300")

# Multiplicador del precio base según la clase del asiento.
PRECIOS_CLASE = {
    Asiento.Clase.ECONOMICA: Decimal("1.00"),
    Asiento.Clase.EJECUTIVA: Decimal("1.80"),
    Asiento.Clase.PRIMERA: Decimal("2.60"),
}

# Distribución simple de cabina: filas y letras por clase.
ASIENTOS_POR_CLASE = (
    (Asiento.Clase.ECONOMICA, ("1", "2", "3"), ("A", "B", "C", "D", "E", "F")),
    (Asiento.Clase.EJECUTIVA, ("4",), ("A", "B", "C", "D")),
    (Asiento.Clase.PRIMERA, ("5",), ("A", "B")),
)


def _duracion(origen, destino):
    clave = (origen, destino)
    if clave not in DURACIONES_MINUTOS:
        clave = (destino, origen)
    return timedelta(minutes=DURACIONES_MINUTOS[clave])


def _precio_base(duracion):
    minutos = int(duracion.total_seconds() // 60)
    precio = PRECIO_BASE_MINIMO + PRECIO_POR_MINUTO * minutos
    return precio.quantize(Decimal("1000"))


def _asientos_de(vuelo, precio_base):
    asientos = []
    for clase, filas, columnas in ASIENTOS_POR_CLASE:
        precio = (precio_base * PRECIOS_CLASE[clase]).quantize(Decimal("1"))
        for fila in filas:
            for columna in columnas:
                asientos.append(
                    Asiento(
                        vuelo=vuelo,
                        fila=fila,
                        numero=columna,
                        clase=clase,
                        precio=precio,
                    )
                )
    return asientos


def _planes_del_dia(fecha):
    """Vuelos de un día: todos los pares ordenados × tres horarios."""
    zona = timezone.get_current_timezone()
    total_pares = len(AEROPUERTOS) - 1
    planes = []

    for indice_origen, origen in enumerate(AEROPUERTOS):
        for indice_destino, destino in enumerate(AEROPUERTOS):
            if indice_origen == indice_destino:
                continue

            indice_par = indice_origen * total_pares + (
                indice_destino if indice_destino < indice_origen else indice_destino - 1
            )
            numero_base = 1000 + indice_par * 10
            duracion = _duracion(origen["codigo"], destino["codigo"])
            precio = _precio_base(duracion)
            # Cada sentido usa una franja horaria distinta.
            horarios = (
                HORARIOS_A
                if origen["codigo"] < destino["codigo"]
                else HORARIOS_B
            )

            for frecuencia, hora in enumerate(horarios):
                salida = timezone.make_aware(datetime.combine(fecha, hora), zona)
                planes.append(
                    {
                        "numero": f"SKY{numero_base + frecuencia}",
                        "origen": origen["nombre"],
                        "destino": destino["nombre"],
                        "salida": salida,
                        "llegada": salida + duracion,
                        "precio": precio,
                    }
                )
    return planes


class Command(BaseCommand):
    help = (
        "Carga un catálogo nacional con red completa entre aeropuertos "
        "chilenos: al menos tres vuelos diarios por cada origen→destino "
        "durante un año. Es idempotente: omite los vuelos que ya existen."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dias",
            type=int,
            default=365,
            help="Cantidad de días a generar desde hoy (por defecto 365).",
        )
        parser.add_argument(
            "--aerolinea",
            default="Sky Andes",
            help="Nombre de la aerolínea operadora (por defecto Sky Andes).",
        )
        parser.add_argument(
            "--codigo",
            default="SKY",
            help="Código IATA de la aerolínea si hay que crearla (por defecto SKY).",
        )
        parser.add_argument(
            "--reemplazar",
            action="store_true",
            help=(
                "Elimina los vuelos de la aerolínea que no pertenecen al "
                "catálogo generado (los que tengan reservas se desactivan "
                "en lugar de borrarse)."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Muestra lo que se crearía o eliminaría sin guardar cambios.",
        )

    def handle(self, *args, **options):
        dias = options["dias"]
        if dias < 1:
            raise CommandError("--dias debe ser un número mayor o igual a 1.")

        hoy = timezone.localtime(timezone.now()).date()
        fin = hoy + timedelta(days=dias - 1)
        nombre = options["aerolinea"].strip()
        dry_run = options["dry_run"]

        try:
            aerolinea = Aerolinea.objects.get(nombre=nombre)
        except Aerolinea.DoesNotExist:
            if dry_run:
                self.stdout.write(
                    f"[dry-run] Se crearía la aerolínea {nombre} "
                    f"({options['codigo']})."
                )
                aerolinea = None
            else:
                try:
                    aerolinea = Aerolinea.objects.create(
                        nombre=nombre,
                        codigo_iata=options["codigo"].upper(),
                        pais="Chile",
                        activo=True,
                    )
                except IntegrityError as exc:
                    raise CommandError(
                        f"No se pudo crear la aerolínea '{nombre}': {exc}"
                    ) from exc
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Aerolínea creada: {aerolinea.nombre} "
                        f"({aerolinea.codigo_iata})."
                    )
                )

        claves_plan = set()
        fecha = hoy
        while fecha <= fin:
            claves_plan.update(
                (plan["numero"], plan["salida"]) for plan in _planes_del_dia(fecha)
            )
            fecha += timedelta(days=1)

        eliminados = 0
        desactivados = 0
        if options["reemplazar"] and aerolinea is not None:
            sobrantes = Vuelo.objects.filter(aerolinea=aerolinea).iterator()
            for vuelo in sobrantes:
                if (vuelo.numero_vuelo, vuelo.fecha_salida) in claves_plan:
                    continue
                if dry_run:
                    eliminados += 1
                    continue
                if vuelo.tiene_reservas_confirmadas:
                    vuelo.desactivar()
                    desactivados += 1
                    continue
                try:
                    vuelo.delete()
                    eliminados += 1
                except ProtectedError:
                    vuelo.desactivar()
                    desactivados += 1

        existentes = set()
        if aerolinea is not None:
            existentes = set(
                Vuelo.objects.filter(
                    aerolinea=aerolinea,
                    fecha_salida__gte=timezone.make_aware(
                        datetime.combine(hoy, time.min),
                        timezone.get_current_timezone(),
                    ),
                    fecha_salida__lt=timezone.make_aware(
                        datetime.combine(fin + timedelta(days=1), time.min),
                        timezone.get_current_timezone(),
                    ),
                ).values_list("numero_vuelo", "fecha_salida")
            )

        creados = 0
        omitidos = 0
        asientos_creados = 0

        with transaction.atomic():
            fecha = hoy
            while fecha <= fin:
                planes = _planes_del_dia(fecha)
                nuevos = [
                    plan
                    for plan in planes
                    if (plan["numero"], plan["salida"]) not in existentes
                ]
                omitidos += len(planes) - len(nuevos)

                if dry_run:
                    creados += len(nuevos)
                    fecha += timedelta(days=1)
                    continue

                if nuevos:
                    vuelos = Vuelo.objects.bulk_create(
                        [
                            Vuelo(
                                aerolinea=aerolinea,
                                numero_vuelo=plan["numero"],
                                origen=plan["origen"],
                                destino=plan["destino"],
                                fecha_salida=plan["salida"],
                                fecha_llegada=plan["llegada"],
                                precio_base=plan["precio"],
                                estado=Vuelo.Estado.PROGRAMADO,
                                activo=True,
                            )
                            for plan in nuevos
                        ]
                    )
                    if vuelos and vuelos[0].pk is None:
                        raise CommandError(
                            "La base de datos no devolvió los IDs de los vuelos "
                            "creados; se requiere SQLite 3.35+ o PostgreSQL."
                        )

                    asientos = []
                    for vuelo, plan in zip(vuelos, nuevos):
                        asientos.extend(_asientos_de(vuelo, plan["precio"]))
                    Asiento.objects.bulk_create(asientos, batch_size=2000)

                    asientos_creados += len(asientos)
                    for plan in nuevos:
                        existentes.add((plan["numero"], plan["salida"]))
                    creados += len(nuevos)

                fecha += timedelta(days=1)

            if dry_run:
                transaction.set_rollback(True)

        prefijo = "[dry-run] " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefijo}Vuelos creados: {creados} | Omitidos (ya existían): "
                f"{omitidos} | Asientos creados: {asientos_creados} | "
                f"Eliminados fuera de catálogo: {eliminados} | "
                f"Desactivados con reservas: {desactivados} | "
                f"Rango: {hoy:%d/%m/%Y} a {fin:%d/%m/%Y}"
            )
        )
