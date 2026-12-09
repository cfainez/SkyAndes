from django.db import migrations

# Roles base del MVP. El registro de pasajeros y el login dependen de que
# exista el rol PASAJERO; sin estas filas el alta de cuentas falla con
# Rol.DoesNotExist (RN-09).
ROLES_INICIALES = (
    ("PASAJERO", "Pasajero con acceso al portal de compra y check-in."),
    ("VENDEDOR", "Vendedor / agente de atención en mostrador."),
    ("ADMINISTRADOR", "Administrador del sistema."),
)


def crear_roles_iniciales(apps, schema_editor):
    Rol = apps.get_model("skyandes", "Rol")
    for nombre, descripcion in ROLES_INICIALES:
        Rol.objects.get_or_create(
            nombre=nombre,
            defaults={"descripcion": descripcion, "activo": True},
        )


def eliminar_roles_iniciales(apps, schema_editor):
    """Reversión intencionalmente vacía.

    Borrar roles puede fallar por usuarios asociados (on_delete=PROTECT),
    así que una reversión no debe intentar eliminarlos.
    """


class Migration(migrations.Migration):

    dependencies = [
        ("skyandes", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(crear_roles_iniciales, eliminar_roles_iniciales),
    ]
