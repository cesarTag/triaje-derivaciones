"""Evaluación de calidad: conjuntos, métricas, criterios, informe y verificador con errores sembrados."""
import json
import re
from threading import Lock

import pytest

from tests.conftest import RUTA_DORADO, RUTA_ROBUSTEZ
from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.archivos_evaluacion import (
    guardar_informe,
    leer_conjunto_dorado,
    leer_conjunto_robustez,
    leer_informe,
    ultimo_informe_por_extractor,
)
from triaje.adaptadores.extractor_agentes.agente import AgenteLlm
from triaje.adaptadores.extractor_agentes.evaluacion_verificador import casos_para_verificador, evaluar_verificador
from triaje.adaptadores.extractor_agentes.extractor import ExtractorConAgentes
from triaje.adaptadores.extractor_agentes.respuestas import RespuestaVerificador
from triaje.adaptadores.extractor_agentes.skills import cargar_skill
from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.adaptadores.llm.cache import ModeloConCache
from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.adaptadores.persistencia.repositorio_sql import crear_repositorio_en_memoria
from triaje.adaptadores.selector_texto_clinico import SelectorPorFrasesAdministrativas
from triaje.aplicacion.evaluacion.evaluar_calidad import evaluar_calidad
from triaje.aplicacion.evaluacion.informe import a_markdown, tabla_comparativa
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.aplicacion.puertos import RespuestaDelModelo, ServicioNoDisponible
from triaje.dominio.decision import decidir
from triaje.dominio.modelos import Urgencia

dorado = leer_conjunto_dorado(RUTA_DORADO)
robustez = leer_conjunto_robustez(RUTA_ROBUSTEZ)
lexico = ExtractorLexico()


def procesador_con(extractor, repositorio) -> ProcesarDerivaciones:
    return ProcesarDerivaciones(AnonimizadorRegex(), SelectorPorFrasesAdministrativas([]), extractor, repositorio,
                                derivaciones_en_paralelo=4)


class ModeloQueRespondeComoElLexico:
    """Modelo simulado: extrae como el léxico, objeta si un estado no coincide con el léxico y
    clasifica la urgencia con las reglas. Sirve para probar el camino completo con agentes."""
    nombre = "simulado/lexico"

    def generar_json(self, instrucciones, mensaje, esquema):
        texto = re.search(r"<texto>(.*?)</texto>", mensaje, re.S).group(1)
        extraccion = lexico.extraer(texto)
        if esquema["title"] == "RespuestaExtractor":
            respuesta = extraccion.model_dump(mode="json", exclude={"dudas", "pasos", "inferencias"})
            urgencia = decidir(extraccion).urgencia   # la lectura de la guía no admite Revisión humana
            cita = extraccion.hallazgos[0].cita if extraccion.hallazgos else texto
            respuesta["lectura_de_la_guia"] = {
                "razon": "según las reglas", "cita": cita,
                "urgencia": "Regular" if urgencia == Urgencia.REVISION_HUMANA else urgencia.value}
        elif esquema["title"] == "RespuestaVerificador":
            revisada = json.loads(re.search(r"<extraccion>(.*?)</extraccion>", mensaje, re.S).group(1))
            correcto = {h.nombre: h.estado.value for h in extraccion.hallazgos}
            respuesta = {"analisis": "comparada con las reglas", "objeciones": [
                {"tipo": "estado incorrecto", "sobre": h["nombre"], "cita": h["cita"],
                 "deberia_ser": correcto[h["nombre"]], "detalle": f"{h['nombre']} está {correcto[h['nombre']]}"}
                for h in revisada["hallazgos"] if h["nombre"] in correcto and correcto[h["nombre"]] != h["estado"]]}
        else:
            respuesta = {"motivo": "según las reglas", "cita": texto, "urgencia": decidir(extraccion).urgencia.value}
        return RespuestaDelModelo(contenido=json.dumps(respuesta, ensure_ascii=False))


def test_los_conjuntos_tienen_los_casos_esperados():
    assert len(dorado) == 40 and sum(c.alarma is not None for c in dorado) == 8
    assert len(robustez) == 86 and sum(c.urgente for c in robustez) == 43


def test_la_linea_base_lexica_cumple_seguridad_pero_no_robustez(repositorio_en_memoria):
    informe = evaluar_calidad(procesador_con(lexico, repositorio_en_memoria), dorado, robustez)
    cumple = {r.criterio.medida: r.cumple for r in informe.criterios}

    assert cumple["dorado.urgentes_perdidas"] and cumple["dorado.alarmas_omitidas"]
    assert cumple["dorado.errores_criticos"] and cumple["dorado.citas_literales"]
    assert cumple["robustez.urgentes_guia_como_urgente"] is False   # el léxico no reconoce reformulaciones
    assert cumple["verificador.errores_detectados"] is None       # sin agentes no se mide
    assert not informe.aprobado
    assert "urgencias que no quedaron como Urgente" in informe.detalles


def test_el_verificador_se_evalua_con_errores_sembrados():
    casos = casos_para_verificador(dorado)
    assert sum(c.tiene_error for c in casos) == sum(not c.tiene_error for c in casos) == 38

    verificador = AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, ModeloQueRespondeComoElLexico())
    medidas, detalles = evaluar_verificador(verificador, dorado, en_paralelo=4)
    assert medidas["verificador.errores_detectados"].proporcion == 1.0
    assert medidas["verificador.objeciones_falsas"].cantidad == 0
    assert detalles == {}


def test_el_camino_con_agentes_produce_un_informe_completo(repositorio_en_memoria):
    modelo = ModeloQueRespondeComoElLexico()
    informe = evaluar_calidad(
        procesador_con(ExtractorConAgentes(modelo), repositorio_en_memoria), dorado, robustez,
        evaluar_verificador(AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, modelo), dorado))

    assert informe.extractor.startswith("agentes[")
    assert informe.medidas["dorado.hallazgos_correctos"].proporcion == 1.0
    assert all(r.medida is not None for r in informe.criterios)   # con agentes se miden todos


def test_el_informe_se_guarda_y_se_compara(tmp_path, repositorio_en_memoria):
    informe = evaluar_calidad(procesador_con(lexico, repositorio_en_memoria), dorado, robustez)
    ruta_markdown, ruta_json = guardar_informe(tmp_path, informe)

    assert ruta_json.name.endswith("_lexico-1.0.0.json")
    assert "NO APROBADO" in ruta_markdown.read_text(encoding="utf-8") == a_markdown(informe)
    assert leer_informe(ruta_json).medidas == informe.medidas
    [ultimo] = ultimo_informe_por_extractor(tmp_path)
    assert "`lexico@1.0.0`" in tabla_comparativa([ultimo])


class ModeloQueSeCaeTras:
    """Responde como el léxico, pero después de `respuestas` llamadas Ollama "se cae"."""

    def __init__(self, respuestas: int | None = None):
        self.modelo = ModeloQueRespondeComoElLexico()
        self.nombre = self.modelo.nombre
        self.respuestas = respuestas
        self.llamadas = 0
        self.candado = Lock()

    def generar_json(self, instrucciones, mensaje, esquema):
        with self.candado:
            self.llamadas += 1
            if self.respuestas is not None and self.llamadas > self.respuestas:
                raise ErrorDelModelo("No se pudo conectar con Ollama")
        return self.modelo.generar_json(instrucciones, mensaje, esquema)


def evaluar_con_agentes(modelo):
    """Mismo orden que `triaje evaluar-calidad` con agentes: verificador y después los conjuntos."""
    medidas_del_verificador = evaluar_verificador(
        AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, modelo), dorado, en_paralelo=4)
    procesador = procesador_con(ExtractorConAgentes(modelo), crear_repositorio_en_memoria())
    return evaluar_calidad(procesador, dorado, robustez, medidas_del_verificador)


def test_una_evaluacion_cortada_se_retoma_sin_repetir_llamadas(tmp_path):
    primera = ModeloQueSeCaeTras(respuestas=200)
    with pytest.raises(ServicioNoDisponible):
        evaluar_con_agentes(ModeloConCache(tmp_path, "simulado/lexico", primera))
    guardadas_antes_del_corte = len(list(tmp_path.glob("*.json")))
    assert guardadas_antes_del_corte == 200

    segunda = ModeloQueSeCaeTras()
    informe = evaluar_con_agentes(ModeloConCache(tmp_path, "simulado/lexico", segunda))

    llamadas_de_una_evaluacion = len(casos_para_verificador(dorado)) + 3 * len(dorado + robustez)   # 454
    assert segunda.llamadas == llamadas_de_una_evaluacion - 200   # solo lo que faltaba
    sin_cortes = evaluar_con_agentes(ModeloQueSeCaeTras())
    assert informe.medidas == sin_cortes.medidas


class VerificadorQueFallaEnUnCaso(ModeloQueRespondeComoElLexico):
    def generar_json(self, instrucciones, mensaje, esquema):
        if "Vómitos con sangre" in mensaje:
            return RespuestaDelModelo(contenido="esto no es JSON")
        return super().generar_json(instrucciones, mensaje, esquema)


def test_una_respuesta_invalida_del_verificador_cuenta_en_contra_sin_botar_la_evaluacion():
    verificador = AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, VerificadorQueFallaEnUnCaso())
    medidas, detalles = evaluar_verificador(verificador, dorado, en_paralelo=4)

    casos_fallidos = detalles["verificador sin respuesta válida"]
    assert casos_fallidos   # se lista para revisarlo
    assert medidas["verificador.errores_detectados"].cantidad == 38 - len(casos_fallidos) // 2
    assert medidas["verificador.objeciones_falsas"].cantidad == len(casos_fallidos) // 2
