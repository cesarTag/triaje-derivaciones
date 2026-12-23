"""Configuración por variables de entorno (prefijo TRIAJE_) o archivo .env.

Se usan variables de entorno porque es lo que ofrece Vercel en producción: el mismo código corre
en local y en la nube cambiando solo los valores.
"""
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Configuracion(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TRIAJE_", env_file=".env", extra="ignore")

    # DATABASE_URL es la variable que crea Neon al conectarlo desde el Marketplace de Vercel
    url_base_datos: str = Field(
        "postgresql+psycopg://triaje:triaje@localhost:5433/triaje",
        validation_alias=AliasChoices("TRIAJE_URL_BASE_DATOS", "DATABASE_URL"),
    )
    exportador_trazas: Literal["ninguno", "consola", "otlp"] = "ninguno"
    nivel_registro: str = "INFO"
    ruta_frases_administrativas: Path = Path("datos/frases_administrativas.txt")
    minimo_repeticiones_frase_administrativa: int = 10

    # Demo (API e interfaz)
    ruta_derivaciones_demo: Path = Path("datos/derivaciones.csv")
    url_trazas: str | None = None   # p. ej. http://localhost:3000/project/<id>/traces (Langfuse)
    # En local el lote corre en un hilo y la API responde de inmediato. En Vercel no hay trabajo
    # después de responder: el lote se procesa dentro de la petición (hasta 300 s en Hobby).
    procesar_en_segundo_plano: bool = True
    # Un lote "en curso" más antiguo que esto se da por cortado (p. ej., Vercel lo detuvo al
    # llegar a la duración máxima de la función) y se marca como fallido.
    segundos_maximos_del_lote: int = 3 * 60 * 60
    # Tope de derivaciones por CSV subido (en Vercel la demo es pública y lo nuevo usa el modelo pagado)
    maximo_derivaciones_por_lote: int | None = None

    # Evaluación de calidad
    ruta_conjunto_dorado: Path = Path("datos/evaluacion/dorado.jsonl")
    ruta_conjunto_robustez: Path = Path("datos/evaluacion/robustez.jsonl")
    carpeta_evaluaciones: Path = Path("resultados/evaluaciones")

    # Extractor: "lexico" (sin LLM) o "agentes" (LangGraph + modelo de lenguaje)
    extractor: Literal["lexico", "agentes"] = "lexico"
    maximo_intentos_extraccion: int = 2
    # Derivaciones procesadas a la vez. Para que Ollama las atienda en paralelo, la app de Ollama
    # debe tener OLLAMA_NUM_PARALLEL con un valor igual o mayor (por defecto atiende de a una).
    derivaciones_en_paralelo: int = 4

    # Modelo de lenguaje: "<proveedor>/<modelo>", con proveedor "ollama" u "openai_compatible"
    modelo_llm: str = "ollama/gemma4:e4b"
    url_ollama: str = "http://localhost:11434"
    url_api_compatible_openai: str | None = None
    # AI_GATEWAY_API_KEY es el nombre habitual de la clave del AI Gateway de Vercel
    clave_api_llm: SecretStr | None = Field(
        None, validation_alias=AliasChoices("TRIAJE_CLAVE_API_LLM", "AI_GATEWAY_API_KEY"))
    segundos_espera_llm: float = 180
    pensar_llm: bool | None = None   # modo de razonamiento de Ollama; sin definir, no se envía

    # Caché de respuestas:
    # - "grabar": usa lo grabado y graba lo nuevo (local)
    # - "solo_reproducir": sin modelo, solo responde lo grabado
    # - "reproducir_o_consultar": lo grabado con TRIAJE_MODELO_GRABADO; lo demás al modelo de
    #   TRIAJE_MODELO_LLM, sin grabar (producción en Vercel)
    # - "desactivada"
    modo_cache_llm: Literal["grabar", "solo_reproducir", "reproducir_o_consultar", "desactivada"] = "grabar"
    carpeta_cache_llm: Path = Path("datos/respuestas_llm")
    modelo_grabado: str = "ollama/gemma4:e4b"

    @field_validator("url_base_datos")
    @classmethod
    def usar_el_controlador_psycopg(cls, url: str) -> str:
        """Neon y otros proveedores entregan postgres:// o postgresql://; SQLAlchemy usaría psycopg2,
        que no está instalado. Se cambia al controlador psycopg (versión 3) del proyecto."""
        for esquema in ("postgres://", "postgresql://"):
            if url.startswith(esquema):
                return "postgresql+psycopg://" + url.removeprefix(esquema)
        return url
