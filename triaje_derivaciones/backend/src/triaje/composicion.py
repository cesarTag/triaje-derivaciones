"""Punto de composición: el único lugar donde se eligen los adaptadores concretos.

Para cambiar una implementación (el extractor, el modelo de lenguaje, la base de datos) se
cambia la configuración o este archivo, sin tocar los casos de uso ni el dominio.
"""
from fastapi import FastAPI

from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.api.app import crear_api
from triaje.adaptadores.extractor_agentes.agente import AgenteLlm
from triaje.adaptadores.extractor_agentes.extractor import ExtractorConAgentes
from triaje.adaptadores.extractor_agentes.respuestas import RespuestaVerificador
from triaje.adaptadores.extractor_agentes.skills import cargar_skill
from triaje.adaptadores.extractor_con_respaldo import ExtractorConRespaldo
from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.adaptadores.llm.avance import ModeloConAvance
from triaje.adaptadores.llm.cache import ModeloConCache
from triaje.adaptadores.llm.compatible_openai import ModeloCompatibleOpenAI
from triaje.adaptadores.llm.ollama import ModeloOllama
from triaje.adaptadores.llm.respaldo import ModeloConRespaldo
from triaje.adaptadores.persistencia.repositorio_sql import (
    RepositorioResultadosSql,
    crear_motor,
    crear_repositorio_en_memoria,
)
from triaje.adaptadores.selector_texto_clinico import SelectorPorFrasesAdministrativas
from triaje.adaptadores.telemetria import configurar_registros, configurar_trazas
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.aplicacion.puertos import ExtractorClinico, ModeloLenguaje
from triaje.configuracion import Configuracion


def crear_repositorio(configuracion: Configuracion) -> RepositorioResultadosSql:
    return RepositorioResultadosSql(crear_motor(configuracion.url_base_datos))


def crear_modelo_lenguaje(configuracion: Configuracion) -> ModeloLenguaje:
    proveedor, _, modelo = configuracion.modelo_llm.partition("/")
    if configuracion.modo_cache_llm == "solo_reproducir":
        modelo_real = None
    elif proveedor == "ollama":
        modelo_real = ModeloOllama(modelo, configuracion.url_ollama, configuracion.segundos_espera_llm,
                                   pensar=configuracion.pensar_llm)
    elif proveedor == "openai_compatible":
        if not configuracion.url_api_compatible_openai:
            raise ValueError("Falta TRIAJE_URL_API_COMPATIBLE_OPENAI para el proveedor openai_compatible")
        clave = configuracion.clave_api_llm.get_secret_value() if configuracion.clave_api_llm else None
        modelo_real = ModeloCompatibleOpenAI(modelo, configuracion.url_api_compatible_openai, clave,
                                             configuracion.segundos_espera_llm)
    else:
        raise ValueError(f"Proveedor de modelo desconocido en TRIAJE_MODELO_LLM: {configuracion.modelo_llm!r}")

    if configuracion.modo_cache_llm == "desactivada":
        return modelo_real
    if configuracion.modo_cache_llm == "reproducir_o_consultar":
        grabadas = ModeloConCache(configuracion.carpeta_cache_llm, configuracion.modelo_grabado, modelo=None)
        return ModeloConRespaldo(grabadas, modelo_real)
    return ModeloConCache(configuracion.carpeta_cache_llm, configuracion.modelo_llm, modelo_real)


def crear_modelo_con_avance(configuracion: Configuracion, llamadas_previstas: int) -> ModeloConAvance:
    """Para corridas largas desde la terminal: muestra el avance cada 10 llamadas."""
    return ModeloConAvance(crear_modelo_lenguaje(configuracion), llamadas_previstas)


def crear_extractor(configuracion: Configuracion, modelo: ModeloLenguaje | None = None,
                    con_respaldo: bool = True) -> ExtractorClinico:
    """Con agentes y `con_respaldo`, si el servicio de IA no responde se usa la regla simple (R6)."""
    if configuracion.extractor == "lexico":
        return ExtractorLexico()
    agentes = ExtractorConAgentes(modelo or crear_modelo_lenguaje(configuracion),
                                  configuracion.maximo_intentos_extraccion)
    return ExtractorConRespaldo(agentes, ExtractorLexico()) if con_respaldo else agentes


def crear_procesador(configuracion: Configuracion, repositorio: RepositorioResultadosSql | None = None,
                     extractor: ExtractorClinico | None = None) -> ProcesarDerivaciones:
    return ProcesarDerivaciones(
        anonimizador=AnonimizadorRegex(),
        selector_texto_clinico=SelectorPorFrasesAdministrativas.desde_archivo(
            configuracion.ruta_frases_administrativas),
        extractor=extractor or crear_extractor(configuracion),
        repositorio=repositorio or crear_repositorio(configuracion),
        derivaciones_en_paralelo=configuracion.derivaciones_en_paralelo,
    )


def crear_procesador_de_evaluacion(configuracion: Configuracion, modelo: ModeloLenguaje | None = None,
                                   ) -> ProcesarDerivaciones:
    """Igual que el de producción, pero guarda en memoria: las evaluaciones no van a la base real."""
    # Sin respaldo: una falla del modelo detiene la evaluación (y se retoma) en vez de mezclar resultados
    return crear_procesador(configuracion, repositorio=crear_repositorio_en_memoria(),
                            extractor=crear_extractor(configuracion, modelo, con_respaldo=False))


def crear_verificador(modelo: ModeloLenguaje) -> AgenteLlm[RespuestaVerificador]:
    return AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, modelo)


def crear_api_desde_configuracion() -> FastAPI:
    """Punto de entrada de la API: uvicorn triaje.composicion:crear_api_desde_configuracion --factory"""
    configuracion = Configuracion()
    configurar_registros(configuracion.nivel_registro)
    configurar_trazas(configuracion.exportador_trazas)
    return crear_api(crear_procesador(configuracion), configuracion)
