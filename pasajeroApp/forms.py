from django import forms
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from skyandes.models import Pasajero, Rol, Usuario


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
        rol_pasajero = Rol.objects.get(nombre=Rol.Nombre.PASAJERO, activo=True)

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