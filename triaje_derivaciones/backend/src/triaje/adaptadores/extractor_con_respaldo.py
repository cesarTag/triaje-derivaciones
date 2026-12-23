"""Respaldo cuando el servicio de IA no responde (regla R6 y criterio CA4 del desafío).

Envuelve al extractor con agentes: si el modelo no responde (Ollama cerrado, error del proveedor,
tiempo agotado), esa derivación se resuelve con la regla simple (el extractor léxico) y queda
marcada como respaldo, lo que se ve en la explicación y en los pasos del detalle.

No se usa en la evaluación de calidad: ahí una falla del modelo debe detener la corrida (y
retomarse), para no mezclar resultados de la regla simple con los de los agentes.
"""
import logging

from triaje.aplicacion.puertos import ExtractorClinico, ServicioNoDisponible
from triaje.dominio.modelos import ExtraccionClinica

registro = logging.getLogger(__name__)


class ExtractorConRespaldo:
    def __init__(self, principal: ExtractorClinico, respaldo: ExtractorClinico) -> None:
        self.principal = principal
        self.respaldo = respaldo
        self.nombre = principal.nombre

    def extraer(self, texto_clinico: str) -> ExtraccionClinica:
        try:
            return self.principal.extraer(texto_clinico)
        except ServicioNoDisponible as error:
            registro.warning("El servicio de IA no respondió; se usa la regla simple", extra={"motivo": str(error)})
            extraccion = self.respaldo.extraer(texto_clinico)
            aviso = f"respaldo: el servicio de IA no respondió ({error}); se usó la regla simple"
            return extraccion.model_copy(update={"respaldo": aviso, "pasos": (*extraccion.pasos, aviso)})
