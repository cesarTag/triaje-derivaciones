"""Modelo servido por cualquier API compatible con OpenAI (/chat/completions).

Sirve para proveedores remotos (necesarios en Vercel, donde no corre Ollama) y para servidores
locales que exponen esa API (vLLM, LM Studio). Pide la salida con response_format json_schema;
la respuesta igual se valida con pydantic, porque no todos los proveedores la garantizan.
"""
from typing import Any

import httpx

from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.aplicacion.puertos import RespuestaDelModelo


class ModeloCompatibleOpenAI:
    def __init__(
        self,
        modelo: str,
        url_base: str,
        clave_api: str | None = None,
        segundos_de_espera: float = 180,
        semilla: int = 42,
        cliente: httpx.Client | None = None,
    ) -> None:
        self.nombre = f"openai_compatible/{modelo}"
        self.modelo = modelo
        self.url_base = url_base.rstrip("/")
        self.semilla = semilla
        encabezados = {"Authorization": f"Bearer {clave_api}"} if clave_api else {}
        self.cliente = cliente or httpx.Client(timeout=segundos_de_espera, headers=encabezados)

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        cuerpo = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": instrucciones},
                {"role": "user", "content": mensaje},
            ],
            "temperature": 0,
            "seed": self.semilla,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": esquema.get("title", "respuesta"), "schema": esquema},
            },
        }
        try:
            respuesta = self.cliente.post(f"{self.url_base}/chat/completions", json=cuerpo)
        except httpx.TimeoutException as error:
            raise ErrorDelModelo(f"{self.url_base} no respondió a tiempo") from error
        except httpx.TransportError as error:
            raise ErrorDelModelo(f"No se pudo conectar con {self.url_base}: {error}") from error
        if respuesta.status_code != 200:
            raise ErrorDelModelo(f"La API respondió {respuesta.status_code}: {respuesta.text[:300]}")

        datos = respuesta.json()
        uso = datos.get("usage") or {}
        return RespuestaDelModelo(
            contenido=datos["choices"][0]["message"]["content"],
            tokens_entrada=uso.get("prompt_tokens"),
            tokens_salida=uso.get("completion_tokens"),
        )
