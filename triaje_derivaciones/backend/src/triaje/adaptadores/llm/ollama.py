"""Modelo local servido por Ollama (por ejemplo, Gemma 4).

Usa /api/chat con salida estructurada: Ollama restringe la generación al esquema JSON enviado en
"format". Temperatura 0 y semilla fija, para que la misma entrada dé la misma salida.
"""
from typing import Any

import httpx

from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.aplicacion.puertos import RespuestaDelModelo


class ModeloOllama:
    def __init__(
        self,
        modelo: str,
        url_base: str = "http://localhost:11434",
        segundos_de_espera: float = 180,
        pensar: bool | None = None,
        semilla: int = 42,
        cliente: httpx.Client | None = None,
    ) -> None:
        self.nombre = f"ollama/{modelo}"
        self.modelo = modelo
        self.url_base = url_base.rstrip("/")
        self.pensar = pensar
        self.semilla = semilla
        self.cliente = cliente or httpx.Client(timeout=segundos_de_espera)

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        cuerpo: dict[str, Any] = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": instrucciones},
                {"role": "user", "content": mensaje},
            ],
            "format": esquema,
            "stream": False,
            "options": {"temperature": 0, "seed": self.semilla},
        }
        if self.pensar is not None:   # solo se envía si se configuró: no todos los modelos lo aceptan
            cuerpo["think"] = self.pensar

        try:
            respuesta = self.cliente.post(f"{self.url_base}/api/chat", json=cuerpo)
        except httpx.TimeoutException as error:
            raise ErrorDelModelo(f"Ollama no respondió a tiempo ({self.url_base})") from error
        except httpx.ConnectError as error:
            raise ErrorDelModelo(
                f"No se pudo conectar con Ollama en {self.url_base}. ¿Está abierto Ollama "
                f"y descargado el modelo? (ollama pull {self.modelo})") from error
        if respuesta.status_code == 404:
            raise ErrorDelModelo(
                f"Ollama no tiene el modelo '{self.modelo}'. Modelos instalados: {self._modelos_instalados()}. "
                f"Descárgalo con 'ollama pull {self.modelo}' o usa uno instalado en TRIAJE_MODELO_LLM "
                "(por ejemplo, ollama/gemma4:latest).")
        if respuesta.status_code != 200:
            raise ErrorDelModelo(f"Ollama respondió {respuesta.status_code}: {respuesta.text[:300]}")

        datos = respuesta.json()
        return RespuestaDelModelo(
            contenido=datos["message"]["content"],
            tokens_entrada=datos.get("prompt_eval_count"),
            tokens_salida=datos.get("eval_count"),
        )

    def _modelos_instalados(self) -> str:
        """Nombres que Ollama reconoce (para el mensaje de error); vacío si no se pueden consultar."""
        try:
            respuesta = self.cliente.get(f"{self.url_base}/api/tags")
            nombres = [modelo["name"] for modelo in respuesta.json().get("models", [])]
        except (httpx.HTTPError, ValueError, KeyError):
            return "no se pudieron consultar"
        return ", ".join(nombres) or "ninguno"
