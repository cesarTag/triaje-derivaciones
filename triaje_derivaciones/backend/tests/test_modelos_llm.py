"""Adaptadores de modelos de lenguaje, probados sin red con un transporte HTTP simulado."""
import contextlib
import json

import httpx
import pytest

from triaje.adaptadores.llm.avance import ModeloConAvance
from triaje.adaptadores.llm.cache import ModeloConCache, RespuestaNoGrabada
from triaje.adaptadores.llm.compatible_openai import ModeloCompatibleOpenAI
from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.adaptadores.llm.ollama import ModeloOllama
from triaje.aplicacion.puertos import RespuestaDelModelo

ESQUEMA = {"title": "Prueba", "type": "object", "properties": {"ok": {"type": "boolean"}}}


def cliente_simulado(responder) -> tuple[httpx.Client, list[httpx.Request]]:
    peticiones: list[httpx.Request] = []

    def manejar(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return responder(peticion)

    return httpx.Client(transport=httpx.MockTransport(manejar)), peticiones


def test_ollama_envia_el_esquema_con_temperatura_cero_y_lee_los_tokens():
    cliente, peticiones = cliente_simulado(lambda _: httpx.Response(200, json={
        "message": {"content": '{"ok": true}'}, "prompt_eval_count": 50, "eval_count": 7}))
    respuesta = ModeloOllama("gemma4:e4b", cliente=cliente).generar_json("instrucciones", "mensaje", ESQUEMA)

    cuerpo = json.loads(peticiones[0].content)
    assert peticiones[0].url.path == "/api/chat"
    assert cuerpo["model"] == "gemma4:e4b"
    assert cuerpo["format"] == ESQUEMA
    assert cuerpo["options"]["temperature"] == 0
    assert "think" not in cuerpo
    assert respuesta == RespuestaDelModelo(contenido='{"ok": true}', tokens_entrada=50, tokens_salida=7)


def test_ollama_explica_como_resolver_un_error_de_conexion():
    def sin_servidor(peticion):
        raise httpx.ConnectError("conexión rechazada", request=peticion)

    cliente, _ = cliente_simulado(sin_servidor)
    with pytest.raises(ErrorDelModelo, match="ollama pull gemma4:e4b"):
        ModeloOllama("gemma4:e4b", cliente=cliente).generar_json("i", "m", ESQUEMA)


def test_compatible_openai_pide_json_schema_y_lee_el_uso():
    cliente, peticiones = cliente_simulado(lambda _: httpx.Response(200, json={
        "choices": [{"message": {"content": '{"ok": false}'}}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}))
    respuesta = ModeloCompatibleOpenAI("un-modelo", "https://api.ejemplo/v1", cliente=cliente).generar_json(
        "instrucciones", "mensaje", ESQUEMA)

    cuerpo = json.loads(peticiones[0].content)
    assert peticiones[0].url.path == "/v1/chat/completions"
    assert cuerpo["response_format"]["json_schema"]["schema"] == ESQUEMA
    assert respuesta.tokens_entrada == 9 and respuesta.contenido == '{"ok": false}'


class ModeloContador:
    nombre = "contador/prueba"

    def __init__(self):
        self.llamadas = 0

    def generar_json(self, instrucciones, mensaje, esquema):
        self.llamadas += 1
        return RespuestaDelModelo(contenido='{"ok": true}', tokens_entrada=1, tokens_salida=1)


def test_la_cache_graba_y_despues_reproduce_sin_modelo(tmp_path):
    modelo = ModeloContador()
    con_cache = ModeloConCache(tmp_path, "contador/prueba", modelo)
    con_cache.generar_json("instrucciones", "mensaje", ESQUEMA)
    segunda = con_cache.generar_json("instrucciones", "mensaje", ESQUEMA)
    assert modelo.llamadas == 1 and segunda.desde_cache

    reproductor = ModeloConCache(tmp_path, "contador/prueba", modelo=None)
    assert reproductor.generar_json("instrucciones", "mensaje", ESQUEMA).contenido == '{"ok": true}'


def test_cambiar_las_instrucciones_invalida_la_respuesta_grabada(tmp_path):
    ModeloConCache(tmp_path, "contador/prueba", ModeloContador()).generar_json("versión 1", "mensaje", ESQUEMA)
    reproductor = ModeloConCache(tmp_path, "contador/prueba", modelo=None)
    with pytest.raises(RespuestaNoGrabada):
        reproductor.generar_json("versión 2", "mensaje", ESQUEMA)


def test_ollama_sin_el_modelo_dice_cuales_hay_y_como_resolverlo():
    def responder(peticion):
        if peticion.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma4:latest"}]})
        return httpx.Response(404, json={"error": "model 'gemma4:e4b' not found"})

    cliente, _ = cliente_simulado(responder)
    with pytest.raises(ErrorDelModelo, match=r"Modelos instalados: gemma4:latest.*ollama pull gemma4:e4b"):
        ModeloOllama("gemma4:e4b", cliente=cliente).generar_json("i", "m", ESQUEMA)


def test_un_archivo_truncado_por_un_corte_se_vuelve_a_consultar(tmp_path):
    modelo = ModeloContador()
    con_cache = ModeloConCache(tmp_path, "contador/prueba", modelo)
    con_cache.generar_json("instrucciones", "mensaje", ESQUEMA)
    (archivo,) = tmp_path.glob("*.json")
    archivo.write_text('{"contenido": "{\\"ok', encoding="utf-8")   # como si se hubiera cortado al escribir

    respuesta = con_cache.generar_json("instrucciones", "mensaje", ESQUEMA)
    assert modelo.llamadas == 2 and not respuesta.desde_cache
    assert json.loads(archivo.read_text(encoding="utf-8"))["contenido"] == '{"ok": true}'
    assert not list(tmp_path.glob("*.tmp"))   # la escritura pasa por un temporal que se renombra


class RelojDePrueba:
    def __init__(self):
        self.segundos = 0.0

    def __call__(self) -> float:
        return self.segundos


class ModeloQueRespondeSegunElMensaje:
    """Responde desde "la caché" si el mensaje lo dice, y falla si lo pide."""
    nombre = "simulado/avance"

    def __init__(self, reloj: RelojDePrueba):
        self.reloj = reloj

    def generar_json(self, instrucciones, mensaje, esquema):
        if mensaje == "falla":
            raise ValueError("respuesta inválida")
        if mensaje == "nueva":
            self.reloj.segundos += 6   # cada llamada nueva toma 6 s
        return RespuestaDelModelo(contenido="{}", desde_cache=mensaje == "cache")


def test_el_avance_se_informa_cada_10_llamadas_con_lo_guardado_y_lo_que_falta():
    reloj, lineas = RelojDePrueba(), []
    modelo = ModeloConAvance(ModeloQueRespondeSegunElMensaje(reloj), llamadas_previstas=40,
                             escribir=lineas.append, reloj=reloj)
    for mensaje in ["cache"] * 10 + ["nueva"] * 9 + ["falla"]:
        with contextlib.suppress(ValueError):   # la llamada que falla también se cuenta
            modelo.generar_json("instrucciones", mensaje, ESQUEMA)

    assert lineas == [
        "[  10/40 llamadas] 10 guardadas (10 de la caché, 0 nuevas) · 0 fallidas",
        "[  20/40 llamadas] 19 guardadas (10 de la caché, 9 nuevas) · 1 fallidas · "
        "6,0 s por llamada nueva · faltan ~2 min",   # 20 llamadas restantes x 6 s
    ]
    assert modelo.resumen() == "Llamadas al modelo: 20 (10 de la caché, 9 nuevas, 1 fallidas) en 1 min."
