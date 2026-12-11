"""Lectura de variables de entorno con compatibilidad hacia atrás.

Orden: nombre nuevo (AGENTIC_INSPIRE_*), nombre viejo (PMTVA_*), valor por defecto.
"""
import os


def env(nuevo, viejo, defecto=None):
    v = os.environ.get(nuevo)
    if v:
        return v
    v = os.environ.get(viejo)
    if v:
        return v
    return defecto


def temp_file(nombre_nuevo, nombre_viejo):
    """Ruta en %TEMP%: la nueva; si no existe y la vieja sí, la vieja (compat)."""
    base = os.environ.get("TEMP", ".")
    nuevo = os.path.join(base, nombre_nuevo)
    viejo = os.path.join(base, nombre_viejo)
    if not os.path.exists(nuevo) and os.path.exists(viejo):
        return viejo
    return nuevo
