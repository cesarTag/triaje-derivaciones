"""Harness de agentes con un modelo guionado: el test decide qué responde cada agente."""
import json

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.extractor_agentes.agente import RespuestaInvalida
from triaje.adaptadores.extractor_agentes.extractor import ExtractorConAgentes
from triaje.adaptadores.extractor_agentes.grafo import objeciones_que_piden_un_cambio
from triaje.adaptadores.extractor_agentes.respuestas import RespuestaExtractor, RespuestaVerificador
from triaje.adaptadores.extractor_agentes.skills import cargar_skill
from triaje.adaptadores.selector_texto_clinico import SelectorPorFrasesAdministrativas
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.aplicacion.puertos import RespuestaDelModelo
from triaje.dominio.decision import decidir
from triaje.dominio.modelos import Derivacion, Especialidad, Urgencia

exportador_de_spans = InMemorySpanExporter()
proveedor_de_trazas = TracerProvider()
proveedor_de_trazas.add_span_processor(SimpleSpanProcessor(exportador_de_spans))
trace.set_tracer_provider(proveedor_de_trazas)


class ModeloGuionado:
    """Responde, en orden, las respuestas preparadas para cada esquema (extractor, verificador, lector)."""
    nombre = "guion/prueba"

    def __init__(self, respuestas_por_esquema: dict[str, list]) -> None:
        self.pendientes = {esquema: list(respuestas) for esquema, respuestas in respuestas_por_esquema.items()}
        self.llamadas: list[tuple[str, str]] = []

    def generar_json(self, instrucciones, mensaje, esquema):
        self.llamadas.append((esquema["title"], mensaje))
        respuesta = self.pendientes[esquema["title"]].pop(0)
        contenido = respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False)
        return RespuestaDelModelo(contenido=contenido, tokens_entrada=100, tokens_salida=20)


def extraccion(*hallazgos: tuple[str, str, str], segun_la_guia: str = "Regular", otros: tuple = (),
               **dimensiones) -> dict:
    """La lectura de la guía cita el primer hallazgo, para que la cita exista en el texto."""
    return {
        "hallazgos": [{"nombre": nombre, "estado": estado, "cita": cita} for nombre, estado, cita in hallazgos],
        "otros_hallazgos": [{"descripcion": d, "estado": e, "cita": c, "sistema": s} for d, e, c, s in otros],
        "agudeza": "horas", "intensidad": "alta", "evolucion": "no indicada", "impacto_funcional": False,
        "tipo_consulta": "síntomas", "especialidad_mencionada": None,
        "lectura_de_la_guia": {"razon": "según la guía", "cita": hallazgos[0][2], "urgencia": segun_la_guia},
        **dimensiones,
    }


SIN_OBJECIONES = {"analisis": "la extracción es correcta", "objeciones": []}
UNA_OBJECION = {"analisis": "un estado no corresponde", "objeciones": [
    {"tipo": "estado incorrecto", "sobre": "reflujo", "cita": "Reflujo ocasional", "deberia_ser": "negado",
     "detalle": "el reflujo está negado"}]}


def lectura(urgencia: str, cita: str, motivo: str = "según la guía") -> dict:
    return {"motivo": motivo, "cita": cita, "urgencia": urgencia}


TEXTO_URGENTE = "Vómitos con sangre y dolor abdominal intenso desde anoche."
EXTRACCION_URGENTE = extraccion(("vómitos con sangre", "afirmado", "Vómitos con sangre"),
                                ("dolor abdominal", "afirmado", "dolor abdominal intenso desde anoche"),
                                segun_la_guia="Urgente")
LECTURA_URGENTE = lectura("Urgente", "Vómitos con sangre")


def test_sin_objeciones_ni_desacuerdo_no_hay_dudas():
    modelo = ModeloGuionado({"RespuestaExtractor": [EXTRACCION_URGENTE], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [LECTURA_URGENTE]})
    resultado = ExtractorConAgentes(modelo).extraer(TEXTO_URGENTE)

    assert [esquema for esquema, _ in modelo.llamadas] == ["RespuestaExtractor", "RespuestaVerificador",
                                                           "RespuestaLector"]
    assert resultado.dudas == ()
    assert [i.fuente for i in resultado.inferencias] == ["extractor", "lector independiente"]
    assert decidir(resultado).urgencia == Urgencia.URGENTE


def test_una_cita_inventada_se_objeta_en_codigo_y_se_corrige():
    inventada = extraccion(("vómitos con sangre", "afirmado", "vomitó sangre roja a chorros"))
    modelo = ModeloGuionado({"RespuestaExtractor": [inventada, EXTRACCION_URGENTE],
                             "RespuestaVerificador": [SIN_OBJECIONES], "RespuestaLector": [LECTURA_URGENTE]})
    resultado = ExtractorConAgentes(modelo).extraer(TEXTO_URGENTE)

    esquemas = [esquema for esquema, _ in modelo.llamadas]
    assert esquemas == ["RespuestaExtractor", "RespuestaExtractor", "RespuestaVerificador", "RespuestaLector"]
    assert "cita inexistente" in modelo.llamadas[1][1]   # el reintento recibe la objeción
    assert resultado.dudas == ()


def test_objeciones_que_persisten_generan_una_duda_y_revision_humana():
    texto = "Reflujo ocasional que mejora con la dieta."
    reflujo = extraccion(("reflujo", "afirmado", "Reflujo ocasional"), intensidad="leve")
    modelo = ModeloGuionado({"RespuestaExtractor": [reflujo, reflujo],
                             "RespuestaVerificador": [UNA_OBJECION, UNA_OBJECION],
                             "RespuestaLector": [lectura("Regular", "Reflujo ocasional")]})
    resultado = ExtractorConAgentes(modelo, maximo_intentos_de_extraccion=2).extraer(texto)

    assert len([1 for esquema, _ in modelo.llamadas if esquema == "RespuestaExtractor"]) == 2
    assert "verificador mantuvo objeciones" in resultado.dudas[0]
    assert decidir(resultado).urgencia == Urgencia.REVISION_HUMANA


def test_si_solo_el_lector_estima_urgente_con_una_cita_la_derivacion_es_urgente():
    texto = "Ahogo de inicio súbito con labios morados."
    ahogo = extraccion(("falta de aire", "afirmado", "Ahogo de inicio súbito con labios morados"))
    modelo = ModeloGuionado({"RespuestaExtractor": [ahogo], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [lectura("Urgente", "labios morados", "posible falta de oxígeno")]})
    decision = decidir(ExtractorConAgentes(modelo).extraer(texto))

    assert decision.urgencia == Urgencia.URGENTE   # antes iba a Revisión humana
    assert decision.evidencia == "labios morados" and decision.confianza == 0.80


def test_un_lector_que_estima_urgente_sin_una_cita_real_deja_una_duda():
    texto = "Ahogo de inicio súbito con labios morados."
    ahogo = extraccion(("falta de aire", "afirmado", "Ahogo de inicio súbito con labios morados"))
    modelo = ModeloGuionado({"RespuestaExtractor": [ahogo], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [lectura("Urgente", "cianosis central", "falta de oxígeno")]})
    resultado = ExtractorConAgentes(modelo).extraer(texto)

    assert "su cita no está en el texto" in resultado.dudas[0]
    assert decidir(resultado).urgencia == Urgencia.REVISION_HUMANA   # no se pierde en silencio


def test_el_caso_de_ideacion_suicida_sin_plan_es_urgente():
    texto = "sudor excesivo, temblores, insomnio, con pensamientos suicidas."
    leida = extraccion(("ideación suicida", "afirmado", "con pensamientos suicidas"),
                       ("insomnio", "afirmado", "insomnio"), ("sudoración", "afirmado", "sudor excesivo"),
                       otros=(("temblores", "afirmado", "temblores", "otro"),), segun_la_guia="Urgente")
    modelo = ModeloGuionado({"RespuestaExtractor": [leida], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [lectura("Urgente", "con pensamientos suicidas", "ideación activa")]})
    resultado = ExtractorConAgentes(modelo).extraer(texto)
    decision = decidir(resultado)

    assert decision.urgencia == Urgencia.URGENTE and decision.confianza == 0.90
    assert decision.especialidad == Especialidad.SALUD_MENTAL
    assert decision.evidencia == "con pensamientos suicidas"
    assert "fuera del catálogo: temblores (afirmado)" in resultado.pasos[0]


def test_una_objecion_menor_queda_anotada_sin_reintentar():
    texto = "Reflujo ocasional que mejora con la dieta."
    reflujo = extraccion(("reflujo", "afirmado", "Reflujo ocasional"), intensidad="leve")
    menor = {"analisis": "falta un dato menor", "objeciones": [
        {"tipo": "hallazgo omitido", "sobre": "dieta", "cita": "mejora con la dieta", "deberia_ser": "registrarlo",
         "detalle": "la dieta"}]}
    modelo = ModeloGuionado({"RespuestaExtractor": [reflujo], "RespuestaVerificador": [menor],
                             "RespuestaLector": [lectura("Regular", "Reflujo ocasional")]})
    resultado = ExtractorConAgentes(modelo).extraer(texto)

    assert [esquema for esquema, _ in modelo.llamadas].count("RespuestaExtractor") == 1
    assert resultado.dudas == ()
    assert "observaciones menores: hallazgo omitido: la dieta" in resultado.pasos[1]


def test_preferente_inferido_por_el_lector_sube_una_regular():
    texto = "Reflujo ocasional que mejora con la dieta."
    reflujo = extraccion(("reflujo", "afirmado", "Reflujo ocasional"), intensidad="leve")
    modelo = ModeloGuionado({"RespuestaExtractor": [reflujo], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [lectura("Preferente", "Reflujo ocasional")]})
    resultado = ExtractorConAgentes(modelo).extraer(texto)
    assert resultado.dudas == ()
    assert decidir(resultado).urgencia == Urgencia.PREFERENTE


def test_una_respuesta_fuera_de_esquema_se_reintenta_una_vez():
    fuera_de_catalogo = extraccion(("tos", "afirmado", "Vómitos con sangre"))
    modelo = ModeloGuionado({"RespuestaExtractor": [fuera_de_catalogo, EXTRACCION_URGENTE],
                             "RespuestaVerificador": [SIN_OBJECIONES], "RespuestaLector": [LECTURA_URGENTE]})
    ExtractorConAgentes(modelo).extraer(TEXTO_URGENTE)
    assert "no cumplía el formato" in modelo.llamadas[1][1]


def test_dos_respuestas_invalidas_seguidas_detienen_la_extraccion():
    modelo = ModeloGuionado({"RespuestaExtractor": ["no es JSON", "{}"]})
    with pytest.raises(RespuestaInvalida):
        ExtractorConAgentes(modelo).extraer(TEXTO_URGENTE)


def test_los_skills_se_cargan_con_version_y_sin_marcadores_pendientes():
    for nombre, version in (("extractor", "2.1.0"), ("verificador", "2.1.0"), ("lector", "1.1.0")):
        skill = cargar_skill(nombre)
        assert skill.version == version
        assert "{{" not in skill.instrucciones
    assert "dolor torácico opresivo" in cargar_skill("extractor").instrucciones


def test_las_llamadas_al_modelo_quedan_en_la_traza_de_la_derivacion():
    exportador_de_spans.clear()
    modelo = ModeloGuionado({"RespuestaExtractor": [EXTRACCION_URGENTE], "RespuestaVerificador": [SIN_OBJECIONES],
                             "RespuestaLector": [LECTURA_URGENTE]})
    procesador = ProcesarDerivaciones(AnonimizadorRegex(), SelectorPorFrasesAdministrativas([]),
                                      ExtractorConAgentes(modelo), repositorio=None)
    procesador.procesar_derivacion(Derivacion(id="DER-1", texto=TEXTO_URGENTE))

    spans = {span.name: span for span in exportador_de_spans.get_finished_spans()}
    derivacion, agente = spans["procesar_derivacion"], spans["agente extractor"]
    assert agente.context.trace_id == derivacion.context.trace_id   # el contexto cruza LangGraph
    assert agente.attributes["gen_ai.request.model"] == "guion/prueba"
    assert agente.attributes["gen_ai.usage.input_tokens"] == 100
    assert agente.attributes["skill"] == "extractor@2.1.0"
    assert {"agente verificador", "agente lector", "validar citas"} <= spans.keys()


def revision(*objeciones: tuple[str, str, str, str]) -> RespuestaVerificador:
    return RespuestaVerificador(analisis="revisión", objeciones=[
        {"tipo": tipo, "sobre": sobre, "cita": cita, "deberia_ser": deberia_ser, "detalle": "detalle"}
        for tipo, sobre, cita, deberia_ser in objeciones])


def test_se_descartan_las_objeciones_que_no_piden_un_cambio_real():
    """Casos del informe con Gemma: el verificador "objetaba" mientras concluía que estaba bien."""
    texto = "Dolor lumbar crónico que mejora con ejercicios, sin pérdida de fuerza."
    leida = RespuestaExtractor.model_validate(extraccion(
        ("dolor lumbar", "afirmado", "Dolor lumbar crónico"), ("pérdida de fuerza", "negado", "sin pérdida de fuerza")))

    descartadas = revision(
        ("estado incorrecto", "pérdida de fuerza", "sin pérdida de fuerza", "negado"),   # ya está negado (ROB-N13)
        ("lectura de la guía incorrecta", "lectura de la guía", "Dolor lumbar crónico", "Regular"),   # ya es Regular
        ("hallazgo omitido", "dolor lumbar", "Dolor lumbar crónico", "afirmado"),   # ya está registrado
        ("estado incorrecto", "dolor lumbar", "dolor de espalda intenso", "negado"),   # cita que no existe
        ("estado incorrecto", "dolor lumbar", "Dolor lumbar crónico", "Urgente"),   # valor que no es un estado
    )
    assert objeciones_que_piden_un_cambio(descartadas, leida, texto) == []

    valida = revision(("lectura de la guía incorrecta", "lectura de la guía", "Dolor lumbar crónico", "Preferente"))
    assert len(objeciones_que_piden_un_cambio(valida, leida, texto)) == 1


def test_una_especialidad_mencionada_que_no_esta_en_el_texto_se_objeta_en_codigo():
    """DER-100 salía como "Otra" porque el modelo inventaba una especialidad mencionada."""
    texto = "Control por palpitaciones frecuentes, electrocardiograma con extrasístoles."
    palpitaciones = extraccion(("palpitaciones", "afirmado", "palpitaciones frecuentes"))
    corregida = dict(palpitaciones, especialidad_mencionada=None)
    modelo = ModeloGuionado({
        "RespuestaExtractor": [dict(palpitaciones, especialidad_mencionada="medicina general"), corregida],
        "RespuestaVerificador": [SIN_OBJECIONES], "RespuestaLector": [lectura("Regular", "palpitaciones frecuentes")]})
    resultado = ExtractorConAgentes(modelo).extraer(texto)

    assert "«medicina general» (especialidad mencionada) no aparece" in resultado.pasos[1]
    assert decidir(resultado).especialidad == Especialidad.CARDIOLOGIA
