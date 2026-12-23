"""Prueba de integración contra Postgres real (las migraciones ya aplicadas).

Se salta si no se define TRIAJE_URL_BASE_DATOS_PRUEBAS, por ejemplo:
    TRIAJE_URL_BASE_DATOS_PRUEBAS=postgresql+psycopg://triaje:triaje@localhost:5433/triaje pytest
"""
import os

import pytest

from triaje.adaptadores.persistencia.repositorio_sql import RepositorioResultadosSql, crear_motor
from triaje.dominio.modelos import (
    Decision,
    Especialidad,
    EstadoEjecucion,
    EstadoHallazgo,
    ExtraccionClinica,
    Hallazgo,
    ResultadoDerivacion,
    TextoAnonimizado,
    Urgencia,
)

URL = os.environ.get("TRIAJE_URL_BASE_DATOS_PRUEBAS")
pytestmark = pytest.mark.skipif(not URL, reason="sin TRIAJE_URL_BASE_DATOS_PRUEBAS")


def test_guarda_y_recupera_un_resultado_identico():
    repositorio = RepositorioResultadosSql(crear_motor(URL))
    resultado = ResultadoDerivacion(
        derivacion_id="DER-PRUEBA",
        texto_anonimizado=TextoAnonimizado(texto="Paciente [NOMBRE]. Vómitos con sangre.",
                                           entidades_ocultadas={"NOMBRE": 1}),
        texto_clinico="Vómitos con sangre.",
        extraccion=ExtraccionClinica(hallazgos=(
            Hallazgo(nombre="vómitos con sangre", estado=EstadoHallazgo.AFIRMADO, cita="Vómitos con sangre"),)),
        decision=Decision(urgencia=Urgencia.URGENTE, especialidad=Especialidad.GASTROENTEROLOGIA,
                          motivo="signo de alarma", evidencia="Vómitos con sangre", confianza=0.95),
        explicacion="Signo de alarma: «Vómitos con sangre»",
        extractor="prueba@0",
    )
    ejecucion = repositorio.iniciar_ejecucion(version_sistema="0.0.0", extractor="prueba@0", trace_id=None)
    repositorio.guardar_resultado(ejecucion.id, resultado)
    terminada = repositorio.finalizar_ejecucion(ejecucion.id)

    assert terminada.estado == EstadoEjecucion.TERMINADA
    assert repositorio.resultados_de(ejecucion.id) == [resultado]
