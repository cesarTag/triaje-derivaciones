"""Extractor clínico con agentes: implementa el puerto ExtractorClinico con el grafo de LangGraph.

Entrega al dominio dos inferencias según las definiciones generales de la guía (la del extractor
y la del lector independiente), cada una con su cita literal. El dominio toma la más alta: si una
dice Urgente, la derivación es Urgente.

Además informa sus dudas, que el dominio convierte en Revisión humana si no hay una urgencia:
  * el verificador mantuvo objeciones graves después del último intento;
  * el lector independiente responde Revisión humana;
  * el lector cita un texto que no existe (su lectura no se usa).
"""
from triaje.adaptadores.extractor_agentes.agente import AgenteLlm
from triaje.adaptadores.extractor_agentes.grafo import construir_grafo
from triaje.adaptadores.extractor_agentes.respuestas import RespuestaExtractor, RespuestaLector, RespuestaVerificador
from triaje.adaptadores.extractor_agentes.skills import cargar_skill
from triaje.aplicacion.puertos import ModeloLenguaje
from triaje.dominio.modelos import ExtraccionClinica, Inferencia, Urgencia
from triaje.dominio.texto import es_cita_literal


class ExtractorConAgentes:
    def __init__(self, modelo: ModeloLenguaje, maximo_intentos_de_extraccion: int = 2) -> None:
        extractor = AgenteLlm(cargar_skill("extractor"), RespuestaExtractor, modelo)
        verificador = AgenteLlm(cargar_skill("verificador"), RespuestaVerificador, modelo)
        lector = AgenteLlm(cargar_skill("lector"), RespuestaLector, modelo)
        self.grafo = construir_grafo(extractor, verificador, lector, maximo_intentos_de_extraccion)
        skills = ",".join(agente.skill.identificador for agente in (extractor, verificador, lector))
        self.nombre = f"agentes[{skills}]/{modelo.nombre}"

    def extraer(self, texto_clinico: str) -> ExtraccionClinica:
        expediente = self.grafo.invoke({"texto_clinico": texto_clinico})
        extraccion = expediente["extraccion"].a_extraccion_clinica()
        lectura = expediente["lectura_independiente"]
        inferencia_del_lector, dudas = leer_expediente(texto_clinico, expediente["objeciones"], lectura)
        return extraccion.model_copy(update={
            "inferencias": extraccion.inferencias + inferencia_del_lector,
            "dudas": tuple(dudas),
            "pasos": tuple(expediente["pasos"]),
        })

    def diagrama_mermaid(self) -> str:
        return self.grafo.get_graph().draw_mermaid()


def leer_expediente(
    texto_clinico: str, objeciones: list[str], lectura: RespuestaLector,
) -> tuple[tuple[Inferencia, ...], list[str]]:
    """La inferencia del lector (si es usable) y las dudas que deja el expediente."""
    dudas = [f"el verificador mantuvo objeciones: {'; '.join(objeciones[:2])}"] if objeciones else []

    if lectura.urgencia == Urgencia.REVISION_HUMANA:
        return (), [*dudas, f"el lector independiente tiene dudas: {lectura.motivo}"]
    if not es_cita_literal(lectura.cita, texto_clinico):
        # Sin evidencia no se usa su lectura; si decía Urgente, eso no puede perderse en silencio
        if lectura.urgencia == Urgencia.URGENTE:
            dudas.append(f"el lector estima Urgente, pero su cita no está en el texto: {lectura.motivo}")
        return (), dudas
    inferencia = Inferencia(fuente="lector independiente", urgencia=lectura.urgencia, razon=lectura.motivo,
                            cita=lectura.cita)
    return (inferencia,), dudas
