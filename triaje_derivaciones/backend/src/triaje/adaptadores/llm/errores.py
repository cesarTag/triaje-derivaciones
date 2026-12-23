"""Errores comunes a los adaptadores de modelos de lenguaje."""
from triaje.aplicacion.puertos import ServicioNoDisponible


class ErrorDelModelo(ServicioNoDisponible):
    """El proveedor no respondió o respondió con un error (conexión, modelo inexistente, etc.)."""
