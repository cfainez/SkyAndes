from django import forms
from django.contrib.auth.password_validation import validate_password
from django.db import models, transaction
from django.utils import timezone

from skyandes.models import Pasajero, Rol, Usuario, Vuelo


class RegistroPasajeroForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    first_name = forms.CharField(max_length=150, label="Nombre")
    last_name = forms.CharField(max_length=150, label="Apellido")
    rut = forms.CharField(max_length=12, required=False, label="RUN")
    pasaporte = forms.CharField(max_length=30, required=False)
    telefono = forms.CharField(max_length=20, required=False)
    password1 = forms.CharField(widget=forms.PasswordInput, label="Contraseña")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirmar contraseña")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if Usuario.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Este usuario ya existe.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists() or Pasajero.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Este correo ya está registrado.")
        return email

    def clean_rut(self):
        rut = self.cleaned_data["rut"].strip()
        if rut:
            if Usuario.objects.filter(rut__iexact=rut).exists():
                raise forms.ValidationError("Este RUN ya está registrado.")
            if Pasajero.objects.filter(rut__iexact=rut).exists():
                raise forms.ValidationError("Este RUN ya está registrado.")
        return rut or None

    def clean_pasaporte(self):
        pasaporte = self.cleaned_data["pasaporte"].strip()
        if pasaporte and Pasajero.objects.filter(pasaporte__iexact=pasaporte).exists():
            raise forms.ValidationError("Este pasaporte ya está registrado.")
        return pasaporte or None

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("rut") and not cleaned.get("pasaporte"):
            raise forms.ValidationError("Debes ingresar RUN o pasaporte (RN-01/RN-02).")
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        if p1:
            try:
                validate_password(p1)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        rol_pasajero, _ = Rol.objects.get_or_create(
            nombre=Rol.Nombre.PASAJERO,
            defaults={"descripcion": "Pasajero con acceso al portal de compra.", "activo": True},
        )

        usuario = Usuario.objects.create_user(
            username=data["username"],
            email=data["email"],
            password=data["password1"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            rut=data.get("rut") or None,
            telefono=data.get("telefono", ""),
            rol=rol_pasajero,
            estado=Usuario.Estado.ACTIVO,
        )

        Pasajero.objects.create(
            usuario=usuario,
            nombre_completo=f"{data['first_name']} {data['last_name']}".strip(),
            rut=data.get("rut") or None,
            pasaporte=data.get("pasaporte") or None,
            email=data["email"],
            telefono=data.get("telefono", ""),
        )
        return usuario


class BusquedaVueloForm(forms.Form):
    """Buscador de vuelos del portal del pasajero (RF-03).

    Los orígenes y destinos se cargan desde los vuelos vendibles de la base
    de datos, por lo que el pasajero solo puede elegir rutas existentes.
    """

    MAX_PASAJES = 9
    ESTADOS_VENDIBLES = (
        Vuelo.Estado.PROGRAMADO,
        Vuelo.Estado.RETRASADO,
        Vuelo.Estado.REPROGRAMADO,
    )

    class TipoViaje(models.TextChoices):
        IDA_VUELTA = "IDA_VUELTA", "Ida y vuelta"
        SOLO_IDA = "SOLO_IDA", "Solo ida"

    tipo_viaje = forms.ChoiceField(
        label="Tipo de viaje",
        choices=TipoViaje.choices,
        initial=TipoViaje.IDA_VUELTA,
    )
    origen = forms.ChoiceField(label="Origen", choices=[])
    destino = forms.ChoiceField(label="Destino", choices=[])
    fecha_ida = forms.DateField(
        label="Fecha de ida",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    fecha_regreso = forms.DateField(
        label="Fecha de regreso",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    cantidad = forms.IntegerField(
        label="Cantidad de pasajes",
        min_value=1,
        max_value=MAX_PASAJES,
        initial=1,
        widget=forms.NumberInput(attrs={"min": 1, "max": MAX_PASAJES}),
    )

    @staticmethod
    def rutas_disponibles():
        """Orígenes y destinos distintos de los vuelos que se pueden vender."""
        vendibles = Vuelo.objects.filter(
            activo=True,
            estado__in=BusquedaVueloForm.ESTADOS_VENDIBLES,
            fecha_salida__gte=timezone.now(),
        )
        origenes = list(
            vendibles.order_by("origen").values_list("origen", flat=True).distinct()
        )
        destinos = list(
            vendibles.order_by("destino").values_list("destino", flat=True).distinct()
        )
        return origenes, destinos

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        origenes, destinos = self.rutas_disponibles()
        self.fields["origen"].choices = [("", "Selecciona un origen")] + [
            (origen, origen) for origen in origenes
        ]
        self.fields["destino"].choices = [("", "Selecciona un destino")] + [
            (destino, destino) for destino in destinos
        ]

        # El calendario no permite fechas de ida pasadas ni un regreso
        # anterior a la ida (el servidor lo vuelve a validar en clean()).
        self.fields["fecha_ida"].widget.attrs.setdefault(
            "min", timezone.localdate().isoformat()
        )
        if self.is_bound:
            fecha_ida = self.data.get("fecha_ida")
            if fecha_ida:
                self.fields["fecha_regreso"].widget.attrs["min"] = fecha_ida

    @property
    def hay_rutas(self):
        return len(self.fields["origen"].choices) > 1

    def clean(self):
        cleaned = super().clean()
        origen = cleaned.get("origen")
        destino = cleaned.get("destino")
        if not origen:
            self.add_error("origen", "Selecciona un origen.")
        if not destino:
            self.add_error("destino", "Selecciona un destino.")
        if origen and destino and origen == destino:
            self.add_error("destino", "El destino debe ser distinto del origen.")

        fecha_ida = cleaned.get("fecha_ida")
        if fecha_ida and fecha_ida < timezone.localdate():
            self.add_error("fecha_ida", "La fecha de ida no puede ser anterior a hoy.")

        if cleaned.get("tipo_viaje") == self.TipoViaje.IDA_VUELTA:
            fecha_regreso = cleaned.get("fecha_regreso")
            if not fecha_regreso:
                self.add_error(
                    "fecha_regreso",
                    'Indica la fecha de regreso o elige el tipo de viaje "Solo ida".',
                )
            elif fecha_ida and fecha_regreso < fecha_ida:
                self.add_error(
                    "fecha_regreso",
                    "La fecha de regreso no puede ser anterior a la de ida.",
                )
        return cleaned


class PerfilPasajeroForm(forms.ModelForm):
    class Meta:
        model = Pasajero
        fields = ["nombre_completo", "rut", "pasaporte", "email", "telefono"]
        labels = {
            "nombre_completo": "Nombre completo",
            "rut": "RUN",
            "pasaporte": "Pasaporte",
            "email": "Correo electrónico",
            "telefono": "Teléfono",
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("rut") and not cleaned.get("pasaporte"):
            raise forms.ValidationError("Debes ingresar RUN o pasaporte (RN-01/RN-02).")
        return cleaned