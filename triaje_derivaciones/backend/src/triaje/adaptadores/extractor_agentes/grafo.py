"""Harness de agentes con LangGraph: quién actúa, en qué orden y cuándo se repite.

    START -> extraer -> verificar --(objeciones y quedan intentos)--> extraer
                            |
                            +--(sin objeciones o sin más intentos)--> leer_independiente -> END

  * extraer:            el agente extractor lee el texto (y, si es un reintento, las objeciones).
  * verificar:          primero, en código, que cada cita exista en el texto; si alguna no existe,
                        esa es la objeción y no se gasta una llamada al verificador. Si las citas
                        están bien, el agente verificador revisa la extracción. Solo las objeciones
                        graves (las que pueden cambiar la urgencia) piden otro intento; las menores
                        quedan anotadas en los pasos.
  * leer_independiente: el agente lector clasifica la urgencia leyendo solo el texto.

El grafo es secuencial a propósito (KISS): con un modelo local, las llamadas en paralelo no
aceleran, y el lector es independiente porque nunca recibe la extracción.
"""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from opentelemetry import trace

from triaje.adaptadores.extractor_agentes.agente import AgenteLlm
from triaje.adaptadores.extractor_agentes.respuestas import (
    VALORES_POR_TIPO,
    Objecion,
    RespuestaExtractor,
    RespuestaLector,
    RespuestaVerificador,
)
from triaje.dominio.modelos import resumir_hallazgos
from triaje.dominio.texto import es_cita_literal, forma_comparable

trazador = trace.get_tracer("triaje.agentes")


class Expediente(TypedDict, total=False):
    """Estado compartido del grafo para una derivación."""
    texto_clinico: str
    extraccion: RespuestaExtractor
    objeciones: list[str]
    intentos_de_extraccion: int
    lectura_independiente: RespuestaLector
    pasos: Annotated[list[str], operator.add]   # cada nodo agrega su paso; LangGraph los acumula


def construir_grafo(
    extractor: AgenteLlm[RespuestaExtractor],
    verificador: AgenteLlm[RespuestaVerificador],
    lector: AgenteLlm[RespuestaLector],
    maximo_intentos_de_extraccion: int,
):
    def extraer(expediente: Expediente) -> Expediente:
        mensaje = mensaje_para_extractor(expediente["texto_clinico"], expediente.get("objeciones", []))
        extraccion = extractor.responder(mensaje)
        intento = expediente.get("intentos_de_extraccion", 0) + 1
        hallazgos = extraccion.a_extraccion_clinica().hallazgos
        otros = ", ".join(f"{h.descripcion} ({h.estado})" for h in extraccion.otros_hallazgos)
        lectura = extraccion.lectura_de_la_guia
        paso = f"extractor (intento {intento}): {resumir_hallazgos(hallazgos)}"
        if otros:
            paso += f"; fuera del catálogo: {otros}"
        paso += f"; según la guía: {lectura.urgencia} ({lectura.razon})"
        return {"extraccion": extraccion, "intentos_de_extraccion": intento, "pasos": [paso]}

    def verificar(expediente: Expediente) -> Expediente:
        with trazador.start_as_current_span("validar citas") as span:
            objeciones = objeciones_por_citas(expediente["extraccion"], expediente["texto_clinico"])
            span.set_attribute("objeciones", len(objeciones))
        if objeciones:
            return {"objeciones": objeciones, "pasos": [f"validación de citas: {'; '.join(objeciones)}"]}

        mensaje = mensaje_para_verificador(expediente["texto_clinico"], expediente["extraccion"])
        revision = verificador.responder(mensaje)
        validas = objeciones_que_piden_un_cambio(revision, expediente["extraccion"], expediente["texto_clinico"])
        graves = [str(objecion) for objecion in validas if objecion.es_grave()]
        menores = [str(objecion) for objecion in validas if not objecion.es_grave()]
        resumen = "; ".join(graves) if graves else "sin objeciones graves"
        if menores:
            resumen += f" (observaciones menores: {'; '.join(menores)})"
        if descartadas := len(revision.objeciones) - len(validas):
            resumen += f" ({descartadas} descartadas por no pedir un cambio)"
        return {"objeciones": graves, "pasos": [f"verificador: {resumen}"]}

    def siguiente_paso_tras_verificar(expediente: Expediente) -> str:
        quedan_intentos = expediente["intentos_de_extraccion"] < maximo_intentos_de_extraccion
        return "extraer" if expediente["objeciones"] and quedan_intentos else "leer_independiente"

    def leer_independiente(expediente: Expediente) -> Expediente:
        lectura = lector.responder(mensaje_para_lector(expediente["texto_clinico"]))
        return {"lectura_independiente": lectura,
                "pasos": [f"lector independiente: {lectura.urgencia} ({lectura.motivo})"]}

    grafo = StateGraph(Expediente)
    grafo.add_node("extraer", extraer)
    grafo.add_node("verificar", verificar)
    grafo.add_node("leer_independiente", leer_independiente)
    grafo.add_edge(START, "extraer")
    grafo.add_edge("extraer", "verificar")
    grafo.add_conditional_edges("verificar", siguiente_paso_tras_verificar, ["extraer", "leer_independiente"])
    grafo.add_edge("leer_independiente", END)
    return grafo.compile()


def objeciones_que_piden_un_cambio(
    revision: RespuestaVerificador, extraccion: RespuestaExtractor, texto_clinico: str,
) -> list[Objecion]:
    """Descarta, en código, las objeciones que no piden un cambio real. Un modelo pequeño tiende a
    "objetar" mientras razona ("el estado es correcto, pero..."); estas reglas lo filtran:
      * sin una cita literal que la pruebe;
      * con un "deberia_ser" que no corresponde a su tipo (p. ej., "Urgente" en un estado);
      * un estado o una lectura de la guía que ya es lo que propone;
      * una omisión de algo que ya está registrado."""
    registrados = {forma_comparable(h.nombre): h.estado.value for h in extraccion.hallazgos}
    registrados |= {forma_comparable(h.descripcion): h.estado.value for h in extraccion.otros_hallazgos}
    validas = []
    for objecion in revision.objeciones:
        sobre = forma_comparable(objecion.sobre)
        sin_evidencia = not es_cita_literal(objecion.cita, texto_clinico)
        incoherente = objecion.tipo in VALORES_POR_TIPO and objecion.deberia_ser not in VALORES_POR_TIPO[objecion.tipo]
        ya_es_asi = (
            (objecion.tipo == "estado incorrecto" and registrados.get(sobre) == objecion.deberia_ser)
            or (objecion.tipo == "lectura de la guía incorrecta"
                and objecion.deberia_ser == extraccion.lectura_de_la_guia.urgencia)
            or (objecion.tipo in ("signo grave omitido", "hallazgo omitido") and sobre in registrados)
        )
        if not (sin_evidencia or incoherente or ya_es_asi):
            validas.append(objecion)
    return validas


def objeciones_por_citas(extraccion: RespuestaExtractor, texto_clinico: str) -> list[str]:
    """Una cita que no aparece en el texto delata un hallazgo o una inferencia inventada o mal leída."""
    return [f"cita inexistente: «{cita}» ({que}) no aparece literalmente en el texto"
            for que, cita in extraccion.citas() if not es_cita_literal(cita, texto_clinico)]


def mensaje_para_extractor(texto_clinico: str, objeciones: list[str]) -> str:
    mensaje = f"<texto>{texto_clinico}</texto>"
    if objeciones:
        lista = "\n".join(f"- {objecion}" for objecion in objeciones)
        mensaje += f"\n\nUna revisión encontró estos problemas en tu extracción anterior. Corrígelos:\n{lista}"
    return mensaje


def mensaje_para_verificador(texto_clinico: str, extraccion: RespuestaExtractor) -> str:
    return f"<texto>{texto_clinico}</texto>\n\n<extraccion>{extraccion.model_dump_json()}</extraccion>"


def mensaje_para_lector(texto_clinico: str) -> str:
    return f"<texto>{texto_clinico}</texto>"
