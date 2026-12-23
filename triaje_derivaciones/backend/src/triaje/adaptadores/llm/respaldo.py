"""Respuestas grabadas primero; el modelo remoto solo para lo que no está grabado.

Es el modo de producción en Vercel (TRIAJE_MODO_CACHE_LLM=reproducir_o_consultar):
- El lote del desafío y la evaluación salen de las respuestas grabadas en local con Gemma vía
  Ollama: los mismos resultados que en local, sin costo y en segundos.
- Un texto nuevo ("Probar un texto" o un CSV propio) va al modelo remoto.
Lo nuevo no se graba: en Vercel el disco es de solo lectura y cada instancia es efímera.
"""
from typing import Any

from triaje.adaptadores.llm.cache import ModeloConCache, RespuestaNoGrabada
from triaje.aplicacion.puertos import ModeloLenguaje, RespuestaDelModelo


class ModeloConRespaldo:
    def __init__(self, grabadas: ModeloConCache, respaldo: ModeloLenguaje) -> None:
        self.grabadas = grabadas
        self.respaldo = respaldo
        # Queda en cada resultado: dice de dónde pudo salir la respuesta
        self.nombre = f"{grabadas.nombre} (grabado), si no {respaldo.nombre}"

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        try:
            return self.grabadas.generar_json(instrucciones, mensaje, esquema)
        except RespuestaNoGrabada:
            return self.respaldo.generar_json(instrucciones, mensaje, esquema)
