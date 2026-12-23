"""Lo que cambia en producción (Vercel): lote dentro de la petición, respuestas grabadas con
respaldo remoto, URL de Neon y el punto de entrada api_vercel.py."""
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import RUTA_DERIVACIONES
from tests.test_api import procesador  # noqa: F401  (fixture: lote léxico sobre SQLite en archivo)
from triaje.adaptadores.api.app import crear_api
from triaje.adaptadores.llm.cache import ModeloConCache
from triaje.adaptadores.llm.compatible_openai import ModeloCompatibleOpenAI
from triaje.adaptadores.llm.respaldo import ModeloConRespaldo
from triaje.aplicacion.bandeja import consultar_avance
from triaje.aplicacion.puertos import RespuestaDelModelo, ServicioNoDisponible
from triaje.configuracion import Configuracion
from triaje.dominio.modelos import EstadoEjecucion

CARPETA_BACKEND = Path(__file__).resolve().parents[1]
ESQUEMA = {"title": "Prueba", "type": "object"}


@pytest.fixture
def cliente_como_en_vercel(procesador, tmp_path) -> TestClient:  # noqa: F811
    configuracion = Configuracion(ruta_derivaciones_demo=RUTA_DERIVACIONES, carpeta_evaluaciones=tmp_path,
                                  procesar_en_segundo_plano=False)
    return TestClient(crear_api(procesador, configuracion))


def test_en_vercel_el_lote_se_procesa_dentro_de_la_peticion_con_el_id_propuesto(cliente_como_en_vercel):
    ejecucion_id = str(uuid.uuid4())
    respuesta = cliente_como_en_vercel.post("/api/ejecuciones", data={"ejecucion_id": ejecucion_id})

    assert respuesta.status_code == 201, respuesta.text   # responde al terminar, no al empezar
    ejecucion = respuesta.json()
    assert ejecucion["id"] == ejecucion_id
    assert ejecucion["estado"] == "terminada" and ejecucion["procesadas"] == 120


def test_el_id_propuesto_debe_ser_un_uuid_nuevo(cliente_como_en_vercel):
    assert cliente_como_en_vercel.post("/api/ejecuciones", data={"ejecucion_id": "DER-001"}).status_code == 422
    ejecucion_id = str(uuid.uuid4())
    assert cliente_como_en_vercel.post("/api/ejecuciones", data={"ejecucion_id": ejecucion_id}).status_code == 201
    assert cliente_como_en_vercel.post("/api/ejecuciones", data={"ejecucion_id": ejecucion_id}).status_code == 409


def test_en_local_el_id_propuesto_tambien_se_respeta(procesador, tmp_path):  # noqa: F811
    cliente = TestClient(crear_api(procesador, Configuracion(ruta_derivaciones_demo=RUTA_DERIVACIONES,
                                                             carpeta_evaluaciones=tmp_path)))
    ejecucion_id = str(uuid.uuid4())
    respuesta = cliente.post("/api/ejecuciones", data={"ejecucion_id": ejecucion_id})
    assert respuesta.status_code == 202 and respuesta.json()["id"] == ejecucion_id


def test_un_lote_cortado_por_la_duracion_maxima_se_marca_como_fallido(procesador):  # noqa: F811
    repositorio = procesador.repositorio
    ejecucion = repositorio.iniciar_ejecucion("prueba", "léxico", None, total_derivaciones=120)

    reciente = consultar_avance(repositorio, ejecucion.id, timedelta(minutes=5))
    assert reciente.ejecucion.estado == EstadoEjecucion.EN_CURSO
    cortado = consultar_avance(repositorio, ejecucion.id, timedelta(seconds=-1))   # ya pasó el máximo
    assert cortado.ejecucion.estado == EstadoEjecucion.FALLIDA


class ModeloRemotoDePrueba:
    nombre = "openai_compatible/remoto"

    def __init__(self):
        self.mensajes = []

    def generar_json(self, instrucciones, mensaje, esquema):
        self.mensajes.append(mensaje)
        return RespuestaDelModelo(contenido='{"remoto": true}')


def test_lo_grabado_sale_de_disco_y_solo_lo_nuevo_va_al_modelo_remoto_sin_grabarse(tmp_path):
    class ModeloLocal:
        nombre = "ollama/local"

        def generar_json(self, instrucciones, mensaje, esquema):
            return RespuestaDelModelo(contenido='{"grabado": true}')

    ModeloConCache(tmp_path, "ollama/local", ModeloLocal()).generar_json("instrucciones", "ya visto", ESQUEMA)
    remoto = ModeloRemotoDePrueba()
    modelo = ModeloConRespaldo(ModeloConCache(tmp_path, "ollama/local", modelo=None), remoto)

    assert json.loads(modelo.generar_json("instrucciones", "ya visto", ESQUEMA).contenido) == {"grabado": True}
    assert json.loads(modelo.generar_json("instrucciones", "nuevo", ESQUEMA).contenido) == {"remoto": True}
    assert remoto.mensajes == ["nuevo"]
    assert len(list(tmp_path.glob("*.json"))) == 1   # lo nuevo no se graba (en Vercel el disco es de solo lectura)
    assert modelo.nombre == "ollama/local (grabado), si no openai_compatible/remoto"


def test_sin_conexion_con_el_proveedor_remoto_el_servicio_no_esta_disponible():
    def sin_red(peticion):
        raise httpx.ConnectError("sin red", request=peticion)

    modelo = ModeloCompatibleOpenAI("google/gemma", "https://ai-gateway.local/v1",
                                    cliente=httpx.Client(transport=httpx.MockTransport(sin_red)))
    with pytest.raises(ServicioNoDisponible, match="No se pudo conectar"):
        modelo.generar_json("instrucciones", "mensaje", ESQUEMA)


def test_acepta_la_url_y_la_clave_con_los_nombres_que_crea_vercel(monkeypatch):
    monkeypatch.delenv("TRIAJE_URL_BASE_DATOS", raising=False)
    monkeypatch.delenv("TRIAJE_CLAVE_API_LLM", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://usuario:clave@ep-demo-pooler.neon.tech/neondb?sslmode=require")
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "clave-del-gateway")

    configuracion = Configuracion(_env_file=None)
    assert configuracion.url_base_datos == (
        "postgresql+psycopg://usuario:clave@ep-demo-pooler.neon.tech/neondb?sslmode=require")
    assert configuracion.clave_api_llm.get_secret_value() == "clave-del-gateway"


def test_el_punto_de_entrada_de_vercel_carga_la_api_con_los_valores_de_produccion(tmp_path):
    """En otro proceso: api_vercel.py fija variables de entorno al importarse."""
    codigo = (
        "import api_vercel, json, os\n"
        "from triaje.configuracion import Configuracion\n"
        "c = Configuracion()\n"
        "rutas = {r.path for r in api_vercel.app.routes}\n"
        "print(json.dumps({'rutas': '/api/ejecuciones' in rutas, 'segundo_plano': c.procesar_en_segundo_plano,"
        " 'modo': c.modo_cache_llm, 'cache': str(c.carpeta_cache_llm), 'extractor': c.extractor}))\n"
    )
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'vercel.db'}",
               # los datos sin publicar (make preparar-despliegue) se toman del repositorio
               "TRIAJE_RUTA_FRASES_ADMINISTRATIVAS": str(CARPETA_BACKEND.parent / "datos/frases_administrativas.txt"),
               "TRIAJE_EXTRACTOR": "lexico"}   # una variable del panel de Vercel gana a los valores del archivo
    entorno.pop("TRIAJE_URL_BASE_DATOS", None)
    salida = subprocess.run([sys.executable, "-c", codigo], cwd=CARPETA_BACKEND, env=entorno,
                            capture_output=True, text=True, check=True)
    valores = json.loads(salida.stdout.strip().splitlines()[-1])

    assert valores["rutas"] is True
    assert valores["segundo_plano"] is False and valores["modo"] == "reproducir_o_consultar"
    assert valores["cache"] == str(CARPETA_BACKEND / "datos_publicados" / "respuestas_llm")
    assert valores["extractor"] == "lexico"


def test_las_fechas_sin_zona_horaria_de_sqlite_se_comparan_bien(procesador):  # noqa: F811
    """SQLite devuelve fechas sin zona; el cierre de lotes cortados no debe fallar por eso."""
    ejecucion = procesador.repositorio.iniciar_ejecucion("prueba", "léxico", None)
    assert procesador.repositorio.obtener_ejecucion(ejecucion.id).iniciada_en.tzinfo in (None, UTC)
    assert consultar_avance(procesador.repositorio, ejecucion.id, timedelta(hours=1)) is not None
