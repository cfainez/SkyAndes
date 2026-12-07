from django.shortcuts import render

from pasajeroApp.busqueda import contexto_busqueda


def inicio(request):
    contexto = {"busqueda_ancla": "vuelos"}
    contexto.update(contexto_busqueda(request))
    return render(request, "inicio.html", contexto)
