"""Formato de salida del desafío: el endpoint de una sola llamada, la validación de la entrada y
el validador de salida.csv (que además funciona como test de contrato)."""
import csv
import io

import pytest
from fastapi.testclient import TestClient

from tests.conftest import RUTA_DERIVACIONES
from tests.test_api import procesador  # noqa: F401  (fixture: lote léxico sobre SQLite en archivo)
from triaje.adaptadores.api.app import crear_api
from triaje.adaptadores.archivos_csv import FormatoDeArchivoInvalido, leer_derivaciones, leer_derivaciones_desde_texto
from triaje.adaptadores.validar_salida import revisar_salida
from triaje.configuracion import Configuracion

DERIVACIONES = leer_derivaciones(RUTA_DERIVACIONES)


@pytest.fixture
def cliente(procesador, tmp_path) -> TestClient:  # noqa: F811
    configuracion = Configuracion(ruta_derivaciones_demo=RUTA_DERIVACIONES, carpeta_evaluaciones=tmp_path,
                                  maximo_derivaciones_por_lote=150)
    return TestClient(crear_api(procesador, configuracion))


def csv_de(filas: list[tuple[str, str]]) -> bytes:
    destino = io.StringIO()
    escritor = csv.writer(destino, lineterminator="\n")
    escritor.writerow(["derivacion_id", "texto"])
    escritor.writerows(filas)
    return destino.getvalue().encode("utf-8")


def test_en_una_sola_llamada_entrega_un_salida_csv_valido_y_en_el_orden_de_la_entrada(cliente):
    respuesta = cliente.post("/api/salida.csv", files={"archivo": RUTA_DERIVACIONES.read_bytes()})

    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["content-type"].startswith("text/csv")
    assert revisar_salida(respuesta.text, DERIVACIONES) == []   # formato, ids, orden y citas
    ejecucion_id = respuesta.headers["x-ejecucion-id"]
    assert cliente.get(f"/api/ejecuciones/{ejecucion_id}").json()["estado"] == "terminada"   # queda guardado


def test_sin_archivo_procesa_los_datos_del_desafio(cliente):
    respuesta = cliente.post("/api/salida.csv")
    assert respuesta.status_code == 200 and len(respuesta.text.splitlines()) == 121


def test_rechaza_ids_repetidos_textos_vacios_y_lotes_demasiado_grandes(cliente):
    repetidos = csv_de([("A-1", "dolor de rodilla"), ("A-1", "fiebre")])
    assert "repetidos: A-1" in cliente.post("/api/salida.csv", files={"archivo": repetidos}).json()["detail"]

    vacio = csv_de([("A-1", "dolor de rodilla"), ("A-2", "  ")])
    assert "Línea 3" in cliente.post("/api/salida.csv", files={"archivo": vacio}).json()["detail"]

    grande = csv_de([(f"A-{i}", "dolor de rodilla") for i in range(151)])
    respuesta = cliente.post("/api/salida.csv", files={"archivo": grande})
    assert respuesta.status_code == 422 and "el máximo en esta demo es 150" in respuesta.json()["detail"]


def test_la_lectura_de_la_entrada_valida_ids_y_textos():
    with pytest.raises(FormatoDeArchivoInvalido, match="Línea 2"):
        leer_derivaciones_desde_texto("derivacion_id,texto\n,texto sin id\n")
    assert [d.id for d in leer_derivaciones_desde_texto("derivacion_id,texto\n X-1 , fiebre \n")] == ["X-1"]


def test_el_validador_detecta_cada_regla_del_formato():
    entrada = leer_derivaciones_desde_texto("derivacion_id,texto\nA,Dolor de rodilla al caminar.\nB,Fiebre alta.\n")
    salida = ("derivacion_id,especialidad,urgencia,explicacion,confianza\n"
              "A,Neurología,Muy urgente,Sin cita,1.5\n"
              "A,Otra,Regular,\"Motivo: «Dolor de rodilla»\",alta\n")

    problemas = "\n".join(revisar_salida(salida, entrada))
    for esperado in ("especialidad fuera de la lista", "urgencia fuera de la lista", "no cita un dato",
                     "confianza inválida", "repetidos: A", "no están en la salida (1): B"):
        assert esperado in problemas
    assert revisar_salida("id,urgencia\n") != []   # columnas equivocadas


def test_el_validador_acepta_citas_acortadas_y_textos_con_datos_personales_ocultos():
    entrada = leer_derivaciones_desde_texto(
        "derivacion_id,texto\nA,Paciente Ana Pérez Soto refiere dolor de rodilla intenso al subir escaleras.\n")
    salida = ("derivacion_id,especialidad,urgencia,explicacion,confianza\n"
              "A,Traumatología,Preferente,\"Motivo: «[NOMBRE] refiere dolor de rodilla…»\",0.85\n")
    assert revisar_salida(salida, entrada) == []
