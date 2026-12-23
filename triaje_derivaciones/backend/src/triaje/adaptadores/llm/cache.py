"""Caché de respuestas del modelo en disco, que también sirve como reproductor.

Cada respuesta se guarda en un archivo JSON cuyo nombre es el hash de (modelo, instrucciones,
mensaje, esquema). Como las instrucciones incluyen el texto del skill, cambiar un prompt cambia
la clave y obliga a consultar de nuevo al modelo.

Sin modelo interno, funciona como reproductor: responde solo lo ya grabado. Así los tests, la
demo sin Ollama y quien evalúe el proyecto obtienen exactamente los mismos resultados.

También es el punto de control de las corridas largas: cada respuesta se escribe apenas llega
(primero a un archivo temporal y luego se renombra, así un corte nunca deja un archivo a medias).
Si la corrida se interrumpe, repetirla reutiliza todo lo respondido y solo consulta lo que falta.
"""
import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from triaje.aplicacion.puertos import ModeloLenguaje, RespuestaDelModelo, ServicioNoDisponible


class RespuestaNoGrabada(ServicioNoDisponible):
    """En modo solo reproducción, la consulta no está grabada: hay que grabarla con el modelo."""


class ModeloConCache:
    def __init__(self, carpeta: Path, nombre_modelo: str, modelo: ModeloLenguaje | None) -> None:
        self.carpeta = carpeta
        self.nombre = nombre_modelo
        self.modelo = modelo

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        archivo = self.carpeta / f"{self._clave(instrucciones, mensaje, esquema)}.json"
        grabada = _leer_grabada(archivo)
        if grabada is not None:
            return RespuestaDelModelo(
                contenido=grabada["contenido"],
                tokens_entrada=grabada.get("tokens_entrada"),
                tokens_salida=grabada.get("tokens_salida"),
                desde_cache=True,
            )
        if self.modelo is None:
            raise RespuestaNoGrabada(
                f"No hay respuesta grabada para esta consulta a {self.nombre} ({archivo.name}). "
                "Corre con TRIAJE_MODO_CACHE_LLM=grabar y el modelo disponible para grabarla.")

        respuesta = self.modelo.generar_json(instrucciones, mensaje, esquema)
        _escribir_sin_cortes(archivo, json.dumps({
            "modelo": self.nombre,
            "esquema": esquema.get("title"),
            "mensaje": mensaje,   # texto ya anonimizado: se guarda para poder inspeccionar la caché
            "contenido": respuesta.contenido,
            "tokens_entrada": respuesta.tokens_entrada,
            "tokens_salida": respuesta.tokens_salida,
        }, ensure_ascii=False, indent=2))
        return respuesta

    def _clave(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> str:
        consulta = json.dumps([self.nombre, instrucciones, mensaje, esquema], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(consulta.encode("utf-8")).hexdigest()[:32]


def _leer_grabada(archivo: Path) -> dict[str, Any] | None:
    """La respuesta grabada, o None si no existe o quedó truncada (se vuelve a consultar)."""
    try:
        return json.loads(archivo.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _escribir_sin_cortes(archivo: Path, contenido: str) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo.with_name(f"{archivo.stem}.{threading.get_ident()}.tmp")
    temporal.write_text(contenido, encoding="utf-8")
    temporal.replace(archivo)   # el renombre es atómico: el archivo existe completo o no existe
