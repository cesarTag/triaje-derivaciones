"""Criterios de aceptación del desafío que dependen del modelo de IA:
CA2 (ningún dato personal llega al modelo ni a la salida) y CA4 (respaldo con la regla simple)."""
import re

from tests.conftest import RUTA_DERIVACIONES
from tests.test_evaluacion import ModeloQueRespondeComoElLexico
from tests.test_procesar_derivaciones import crear_procesador
from triaje.adaptadores.archivos_csv import leer_derivaciones, salida_como_texto
from triaje.adaptadores.extractor_agentes.extractor import ExtractorConAgentes
from triaje.adaptadores.extractor_con_respaldo import ExtractorConRespaldo
from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.adaptadores.validar_salida import revisar_salida

DERIVACIONES = leer_derivaciones(RUTA_DERIVACIONES)
# Los datos personales inventados del conjunto: correos, teléfonos chilenos y RUT
DATO_PERSONAL = re.compile(r"[\w.]+@[\w.-]+|\+56[\d ]{8,12}\d|\d{1,2}\.\d{3}\.\d{3}-[\dkK]")


class ModeloQueGuardaLoQueRecibe(ModeloQueRespondeComoElLexico):
    def __init__(self):
        self.recibido: list[str] = []

    def generar_json(self, instrucciones, mensaje, esquema):
        self.recibido.append(instrucciones + mensaje)
        return super().generar_json(instrucciones, mensaje, esquema)


def test_ca2_ningun_dato_personal_llega_al_modelo_ni_a_la_salida(repositorio_en_memoria):
    con_datos_personales = [d for d in DERIVACIONES if DATO_PERSONAL.search(d.texto)]
    datos = {dato for d in con_datos_personales for dato in DATO_PERSONAL.findall(d.texto)}
    assert len(con_datos_personales) == 10 and datos

    modelo = ModeloQueGuardaLoQueRecibe()
    procesador = crear_procesador(repositorio_en_memoria, extractor=ExtractorConAgentes(modelo))
    ejecucion = procesador.procesar_lote(con_datos_personales)
    salida = salida_como_texto(repositorio_en_memoria.resultados_de(ejecucion.id))

    enviado = "\n".join(modelo.recibido)
    assert modelo.recibido   # sí hubo llamadas al modelo
    assert not [dato for dato in datos if dato in enviado or dato in salida]


class ModeloSinRespuesta:
    nombre = "ollama/apagado"

    def generar_json(self, instrucciones, mensaje, esquema):
        raise ErrorDelModelo("No se pudo conectar con Ollama")


def test_ca4_si_el_servicio_de_ia_no_responde_se_usa_la_regla_simple_y_se_indica(repositorio_en_memoria):
    extractor = ExtractorConRespaldo(ExtractorConAgentes(ModeloSinRespuesta()), ExtractorLexico())
    procesador = crear_procesador(repositorio_en_memoria, extractor=extractor)
    ejecucion = procesador.procesar_lote(DERIVACIONES)   # el lote termina: no se detiene
    resultados = repositorio_en_memoria.resultados_de(ejecucion.id)

    assert len(resultados) == 120
    assert all(r.explicacion.startswith("Respaldo con regla simple") for r in resultados)
    assert all(r.extraccion.respaldo for r in resultados)
    assert revisar_salida(salida_como_texto(resultados), DERIVACIONES) == []   # formato y 30 palabras

    lexico = crear_procesador(repositorio_en_memoria).procesar_derivacion(DERIVACIONES[5])
    con_respaldo = next(r for r in resultados if r.derivacion_id == DERIVACIONES[5].id)
    assert con_respaldo.decision.urgencia == lexico.decision.urgencia   # es la misma regla simple
