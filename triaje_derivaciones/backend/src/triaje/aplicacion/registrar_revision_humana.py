"""Caso de uso: registrar la decisión de una persona sobre una derivación.

La revisión no reemplaza el resultado del sistema: ambos quedan guardados, para poder medir
después en qué se equivoca el sistema. Las revisiones son una fuente de nuevas etiquetas.
"""
from datetime import UTC, datetime

from triaje.aplicacion.puertos import RepositorioResultados
from triaje.dominio.modelos import Especialidad, RevisionHumana, Urgencia


class DerivacionNoEncontrada(LookupError):
    pass


def registrar_revision_humana(
    repositorio: RepositorioResultados,
    ejecucion_id: str,
    derivacion_id: str,
    urgencia: Urgencia,
    especialidad: Especialidad,
    comentario: str = "",
) -> RevisionHumana:
    if urgencia == Urgencia.REVISION_HUMANA:
        raise ValueError("La revisión debe decidir una urgencia: Urgente, Preferente o Regular")
    if repositorio.resultado_de(ejecucion_id, derivacion_id) is None:
        raise DerivacionNoEncontrada(f"No existe la derivación {derivacion_id} en la ejecución {ejecucion_id}")

    revision = RevisionHumana(derivacion_id=derivacion_id, urgencia=urgencia, especialidad=especialidad,
                              comentario=comentario.strip(), revisada_en=datetime.now(UTC))
    repositorio.guardar_revision(ejecucion_id, revision)
    return revision
