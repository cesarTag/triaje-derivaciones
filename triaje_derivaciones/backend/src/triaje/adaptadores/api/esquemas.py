"""Formas de las peticiones y respuestas de la API (también documentan /docs)."""
from datetime import datetime

from pydantic import BaseModel, Field

from triaje.dominio.modelos import (
    Especialidad,
    EstadoEjecucion,
    ResultadoDerivacion,
    RevisionHumana,
    Urgencia,
)


class EjecucionRespuesta(BaseModel):
    id: str
    iniciada_en: datetime
    finalizada_en: datetime | None
    estado: EstadoEjecucion
    extractor: str
    total: int | None
    procesadas: int


class ElementoDeBandejaRespuesta(BaseModel):
    derivacion_id: str
    urgencia: Urgencia = Field(description="La de la revisión humana, si existe; si no, la del sistema.")
    especialidad: Especialidad
    urgencia_del_sistema: Urgencia
    especialidad_del_sistema: Especialidad
    confianza: float
    explicacion: str
    revisada: bool


class DetalleRespuesta(BaseModel):
    resultado: ResultadoDerivacion
    revision: RevisionHumana | None = None
    url_traza_del_lote: str | None = None


class RevisionSolicitud(BaseModel):
    urgencia: Urgencia
    especialidad: Especialidad
    comentario: str = Field(default="", max_length=1000)


class AnalisisSolicitud(BaseModel):
    texto: str = Field(min_length=3, max_length=5000)


class ConfiguracionRespuesta(BaseModel):
    extractor: str
    derivaciones_en_paralelo: int
