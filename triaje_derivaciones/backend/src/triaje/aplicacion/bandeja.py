"""Caso de uso: la bandeja de trabajo de una ejecución y su avance.

La bandeja combina la decisión del sistema con la revisión humana, si existe (vale la de la
persona), y ordena por prioridad: Urgente, Revisión humana, Preferente, Regular. Dentro de
Revisión humana van primero las que tienen una alarma de la guía a medio cumplir; después, en
cada grupo, las de menor confianza, que son las que más conviene mirar.
"""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from triaje.aplicacion.puertos import RepositorioResultados
from triaje.dominio.guia_urgencia import alarmas_incompletas
from triaje.dominio.modelos import (
    PRIORIDAD_EN_LA_BANDEJA,
    Ejecucion,
    Especialidad,
    EstadoEjecucion,
    ResultadoDerivacion,
    RevisionHumana,
    Urgencia,
)


@dataclass(frozen=True)
class ElementoDeBandeja:
    resultado: ResultadoDerivacion
    revision: RevisionHumana | None

    @property
    def urgencia(self) -> Urgencia:
        return self.revision.urgencia if self.revision else self.resultado.decision.urgencia

    @property
    def especialidad(self) -> Especialidad:
        return self.revision.especialidad if self.revision else self.resultado.decision.especialidad

    @property
    def tiene_alarma_incompleta(self) -> bool:
        return bool(alarmas_incompletas(self.resultado.extraccion))


@dataclass(frozen=True)
class Avance:
    ejecucion: Ejecucion
    procesadas: int

    @property
    def total(self) -> int | None:
        return self.ejecucion.total_derivaciones


def consultar_bandeja(repositorio: RepositorioResultados, ejecucion_id: str) -> list[ElementoDeBandeja]:
    revisiones = repositorio.revisiones_de(ejecucion_id)
    elementos = [ElementoDeBandeja(resultado, revisiones.get(resultado.derivacion_id))
                 for resultado in repositorio.resultados_de(ejecucion_id)]
    return sorted(elementos, key=_orden_en_la_bandeja)


def _orden_en_la_bandeja(elemento: ElementoDeBandeja) -> tuple[int, bool, float]:
    alarma_primero = not (elemento.urgencia == Urgencia.REVISION_HUMANA and elemento.tiene_alarma_incompleta)
    return PRIORIDAD_EN_LA_BANDEJA[elemento.urgencia], alarma_primero, elemento.resultado.decision.confianza


def consultar_avance(
    repositorio: RepositorioResultados, ejecucion_id: str, duracion_maxima_del_lote: timedelta | None = None,
) -> Avance | None:
    """Avance del lote. Si sigue "en curso" pasada la duración máxima, quedó cortado sin poder
    marcarse (en Vercel, la función se detiene al llegar a su límite): se marca como fallido."""
    ejecucion = repositorio.obtener_ejecucion(ejecucion_id)
    if ejecucion is None:
        return None
    if duracion_maxima_del_lote and ejecucion.estado == EstadoEjecucion.EN_CURSO:
        iniciada_en = ejecucion.iniciada_en.replace(tzinfo=ejecucion.iniciada_en.tzinfo or UTC)
        if datetime.now(UTC) - iniciada_en > duracion_maxima_del_lote:
            repositorio.finalizar_ejecucion(ejecucion_id, fallida=True)
            ejecucion = repositorio.obtener_ejecucion(ejecucion_id)
    return Avance(ejecucion=ejecucion, procesadas=repositorio.contar_resultados(ejecucion_id))
