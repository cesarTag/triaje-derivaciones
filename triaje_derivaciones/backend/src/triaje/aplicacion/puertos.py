"""Puertos: lo que la aplicación necesita del exterior, sin decir cómo se implementa.

Cada puerto tiene uno o más adaptadores en `triaje.adaptadores`. Cambiar de implementación
(un extractor léxico por uno con LLM, Postgres por SQLite en tests) no toca los casos de uso.

La telemetría no tiene puerto propio: se usa la API de OpenTelemetry, que ya es una interfaz
neutral (sin configurar no hace nada) y cuyo destino se elige al configurar el SDK.
"""
from dataclasses import dataclass
from typing import Any, Protocol

from triaje.dominio.modelos import Ejecucion, ExtraccionClinica, ResultadoDerivacion, RevisionHumana, TextoAnonimizado


class ServicioNoDisponible(RuntimeError):
    """Un servicio externo (p. ej., el modelo de lenguaje) no responde o está mal configurado.
    No es un problema de una derivación en particular: seguir con el lote no tiene sentido."""


class EjecucionDuplicada(Exception):
    """Ya existe una ejecución con ese id."""


@dataclass(frozen=True)
class RespuestaDelModelo:
    contenido: str
    """Texto JSON devuelto por el modelo (todavía sin validar)."""
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    desde_cache: bool = False


class ModeloLenguaje(Protocol):
    nombre: str
    """Proveedor y modelo, p. ej. 'ollama/gemma4:e4b'. Forma parte de la clave de la caché."""

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        """Responde al mensaje siguiendo las instrucciones, con un JSON que cumple el esquema.
        Cada llamada es independiente: el modelo no recuerda llamadas anteriores."""
        ...


class Anonimizador(Protocol):
    def anonimizar(self, texto: str) -> TextoAnonimizado:
        """Reemplaza los datos personales por marcadores como [TELEFONO]."""
        ...


class SelectorTextoClinico(Protocol):
    def seleccionar(self, texto_anonimizado: str) -> str:
        """Deja solo las frases clínicas: quita el relleno administrativo y los datos de contacto."""
        ...


class ExtractorClinico(Protocol):
    nombre: str
    """Nombre y versión, p. ej. 'lexico@1.0.0'. Se guarda con cada resultado."""

    def extraer(self, texto_clinico: str) -> ExtraccionClinica:
        ...


class RepositorioResultados(Protocol):
    def iniciar_ejecucion(
        self, version_sistema: str, extractor: str, trace_id: str | None, total_derivaciones: int | None = None,
        ejecucion_id: str | None = None,
    ) -> Ejecucion:
        """Sin `ejecucion_id` se genera uno; con uno ya usado, lanza EjecucionDuplicada."""
        ...

    def guardar_resultado(self, ejecucion_id: str, resultado: ResultadoDerivacion) -> None:
        ...

    def finalizar_ejecucion(self, ejecucion_id: str, fallida: bool = False) -> Ejecucion:
        ...

    def ultima_ejecucion_terminada(self) -> Ejecucion | None:
        ...

    def resultados_de(self, ejecucion_id: str) -> list[ResultadoDerivacion]:
        ...

    def resultado_de(self, ejecucion_id: str, derivacion_id: str) -> ResultadoDerivacion | None:
        ...

    def contar_resultados(self, ejecucion_id: str) -> int:
        ...

    def obtener_ejecucion(self, ejecucion_id: str) -> Ejecucion | None:
        ...

    def listar_ejecuciones(self, limite: int = 20) -> list[Ejecucion]:
        """Las más recientes primero."""
        ...

    def guardar_revision(self, ejecucion_id: str, revision: RevisionHumana) -> None:
        ...

    def revisiones_de(self, ejecucion_id: str) -> dict[str, RevisionHumana]:
        """La revisión más reciente de cada derivación revisada."""
        ...
