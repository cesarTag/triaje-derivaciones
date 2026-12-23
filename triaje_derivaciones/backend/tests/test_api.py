"""API de la demo, con el extractor léxico y una base en memoria."""
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tests.conftest import RUTA_DERIVACIONES, RUTA_DORADO, RUTA_ROBUSTEZ
from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.api.app import _url_de_la_traza, crear_api
from triaje.adaptadores.archivos_csv import leer_derivaciones
from triaje.adaptadores.archivos_evaluacion import guardar_informe, leer_conjunto_dorado, leer_conjunto_robustez
from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.adaptadores.persistencia.repositorio_sql import RepositorioResultadosSql, crear_motor
from triaje.adaptadores.persistencia.tablas import Base
from triaje.adaptadores.selector_texto_clinico import SelectorPorFrasesAdministrativas, aprender_frases_administrativas
from triaje.aplicacion.evaluacion.evaluar_calidad import evaluar_calidad
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.configuracion import Configuracion
from triaje.dominio.modelos import PRIORIDAD_EN_LA_BANDEJA, Ejecucion, EstadoEjecucion, Urgencia


@pytest.fixture
def procesador(tmp_path) -> ProcesarDerivaciones:
    """SQLite en archivo (no en memoria): la API lee mientras el lote escribe desde otro hilo."""
    motor = crear_motor(f"sqlite:///{tmp_path / 'demo.db'}")
    Base.metadata.create_all(motor)
    anonimizador = AnonimizadorRegex()
    textos = [anonimizador.anonimizar(d.texto).texto for d in leer_derivaciones(RUTA_DERIVACIONES)]
    selector = SelectorPorFrasesAdministrativas(aprender_frases_administrativas(textos, 10))
    return ProcesarDerivaciones(anonimizador, selector, ExtractorLexico(), RepositorioResultadosSql(motor),
                                derivaciones_en_paralelo=4)


@pytest.fixture
def cliente(procesador, tmp_path) -> TestClient:
    configuracion = Configuracion(ruta_derivaciones_demo=RUTA_DERIVACIONES, carpeta_evaluaciones=tmp_path / "informes",
                                  url_trazas="http://langfuse.local/trazas")
    return TestClient(crear_api(procesador, configuracion))


def procesar_y_esperar(cliente: TestClient, **peticion) -> dict:
    respuesta = cliente.post("/api/ejecuciones", **peticion)
    assert respuesta.status_code == 202, respuesta.text
    ejecucion = respuesta.json()
    for _ in range(200):
        ejecucion = cliente.get(f"/api/ejecuciones/{ejecucion['id']}").json()
        if ejecucion["estado"] != "en curso":
            return ejecucion
        time.sleep(0.05)
    raise AssertionError("el lote no terminó a tiempo")


def test_procesa_los_datos_del_desafio_y_muestra_el_avance(cliente):
    ejecucion = procesar_y_esperar(cliente)
    assert ejecucion["estado"] == "terminada"
    assert ejecucion["procesadas"] == ejecucion["total"] == 120
    assert cliente.get("/api/ejecuciones").json()[0]["id"] == ejecucion["id"]


def test_la_bandeja_va_ordenada_por_prioridad(cliente):
    ejecucion = procesar_y_esperar(cliente)
    bandeja = cliente.get(f"/api/ejecuciones/{ejecucion['id']}/bandeja").json()
    prioridades = [PRIORIDAD_EN_LA_BANDEJA[Urgencia(e["urgencia"])] for e in bandeja]
    assert len(bandeja) == 120 and prioridades == sorted(prioridades)
    assert bandeja[0]["urgencia"] == "Urgente"


def test_el_detalle_trae_hallazgos_pasos_y_el_enlace_a_la_traza(cliente):
    ejecucion = procesar_y_esperar(cliente)
    detalle = cliente.get(f"/api/ejecuciones/{ejecucion['id']}/derivaciones/DER-006").json()
    extraccion = detalle["resultado"]["extraccion"]
    assert {"nombre": "vómitos con sangre", "estado": "afirmado"} in [
        {"nombre": h["nombre"], "estado": h["estado"]} for h in extraccion["hallazgos"]]
    assert extraccion["pasos"][0].startswith("extractor léxico")
    assert detalle["revision"] is None
    assert cliente.get(f"/api/ejecuciones/{ejecucion['id']}/derivaciones/NO-EXISTE").status_code == 404


def test_una_revision_humana_cambia_la_bandeja_sin_borrar_la_decision_del_sistema(cliente):
    ejecucion = procesar_y_esperar(cliente)
    ruta = f"/api/ejecuciones/{ejecucion['id']}/derivaciones/DER-024"
    respuesta = cliente.post(f"{ruta}/revision", json={"urgencia": "Preferente", "especialidad": "Traumatología",
                                                       "comentario": "bloqueo al caminar limita la marcha"})
    assert respuesta.status_code == 201

    [elemento] = [e for e in cliente.get(f"/api/ejecuciones/{ejecucion['id']}/bandeja").json()
                  if e["derivacion_id"] == "DER-024"]
    assert elemento["revisada"] and elemento["urgencia"] == "Preferente"
    assert elemento["urgencia_del_sistema"] == "Regular"
    assert cliente.get(ruta).json()["revision"]["comentario"] == "bloqueo al caminar limita la marcha"


def test_la_revision_debe_decidir_y_la_derivacion_debe_existir(cliente):
    ejecucion = procesar_y_esperar(cliente)
    base = f"/api/ejecuciones/{ejecucion['id']}/derivaciones"
    revision = {"urgencia": "Revisión humana", "especialidad": "Otra"}
    assert cliente.post(f"{base}/DER-006/revision", json=revision).status_code == 422
    assert cliente.post(f"{base}/NO-EXISTE/revision", json={**revision, "urgencia": "Regular"}).status_code == 404


def test_descarga_la_salida_con_el_formato_del_desafio(cliente):
    ejecucion = procesar_y_esperar(cliente)
    respuesta = cliente.get(f"/api/ejecuciones/{ejecucion['id']}/salida.csv")
    lineas = respuesta.text.strip().splitlines()
    assert lineas[0] == "derivacion_id,especialidad,urgencia,explicacion,confianza"
    assert len(lineas) == 121 and "attachment" in respuesta.headers["content-disposition"]


def test_procesa_un_csv_subido_y_rechaza_uno_sin_las_columnas(cliente):
    csv = "derivacion_id,texto\nX-1,Vómitos con sangre desde anoche.\nX-2,Control anual de acné leve.\n"
    ejecucion = procesar_y_esperar(cliente, files={"archivo": ("lote.csv", csv, "text/csv")})
    assert ejecucion["procesadas"] == 2
    invalido = cliente.post("/api/ejecuciones", files={"archivo": ("x.csv", "id,contenido\n1,hola\n", "text/csv")})
    assert invalido.status_code == 422


def test_analizar_un_texto_no_devuelve_datos_personales(cliente):
    texto = "Paciente Ana Pérez Soto, desmayo súbito con palpitaciones."
    resultado = cliente.post("/api/analizar", json={"texto": texto}).json()["resultado"]
    texto_devuelto = resultado["texto_anonimizado"]["texto"]
    assert resultado["decision"]["urgencia"] == "Urgente"
    assert "Ana" not in texto_devuelto and "[NOMBRE]" in texto_devuelto


def test_muestra_el_ultimo_informe_de_calidad(cliente, procesador, tmp_path):
    assert cliente.get("/api/evaluaciones").json() == []
    informe = evaluar_calidad(procesador, leer_conjunto_dorado(RUTA_DORADO), leer_conjunto_robustez(RUTA_ROBUSTEZ))
    guardar_informe(tmp_path / "informes", informe)
    [evaluacion] = cliente.get("/api/evaluaciones").json()
    assert evaluacion["extractor"] == "lexico@1.0.0" and evaluacion["aprobado"] is False
    assert any(c["cumple"] is False for c in evaluacion["criterios"])


def test_el_enlace_a_la_traza_usa_la_url_configurada_y_el_trace_id_del_lote():
    ejecucion = Ejecucion(id="e1", iniciada_en=datetime.now(UTC), estado=EstadoEjecucion.TERMINADA,
                          version_sistema="0", extractor="x", trace_id="abc123")
    con_url = Configuracion(url_trazas="http://langfuse.local/trazas/")
    assert _url_de_la_traza(con_url, ejecucion) == "http://langfuse.local/trazas/abc123"
    assert _url_de_la_traza(Configuracion(url_trazas=None), ejecucion) is None
