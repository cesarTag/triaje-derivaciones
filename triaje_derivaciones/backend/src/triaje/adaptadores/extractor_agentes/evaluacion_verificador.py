"""Evaluación del agente verificador con errores sembrados.

A partir del conjunto dorado se arman dos extracciones por caso:
  * la correcta (los hallazgos esperados, citando el texto completo): no debería objetarla;
  * la misma con un error sembrado: se cambia el estado de un hallazgo (de preferencia uno que
    forma una alarma), y debería objetarla.

Se mide si objeta o no, sin revisar si la objeción apunta exactamente al hallazgo cambiado.

Si el verificador no da una respuesta válida en un caso, ese caso cuenta en contra en ambas
medidas (error no detectado, o correcta objetada) y se lista en el detalle: una falla nunca puede
mejorar la nota, y tampoco debe botar la evaluación completa.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event

from triaje.adaptadores.extractor_agentes.agente import AgenteLlm
from triaje.adaptadores.extractor_agentes.grafo import mensaje_para_verificador, objeciones_que_piden_un_cambio
from triaje.adaptadores.extractor_agentes.respuestas import (
    HallazgoExtraido,
    LecturaDeLaGuia,
    RespuestaExtractor,
    RespuestaVerificador,
)
from triaje.aplicacion.evaluacion.conjuntos import CasoDorado, HallazgoEsperado, Medida
from triaje.aplicacion.evaluacion.metricas import HALLAZGOS_DE_ALARMA, Detalles, Medidas
from triaje.aplicacion.puertos import ServicioNoDisponible
from triaje.dominio.modelos import Agudeza, EstadoHallazgo, Evolucion, Intensidad, TipoConsulta

registro = logging.getLogger(__name__)

# En estos casos el conjunto dorado deja fuera, a propósito, un hallazgo de estado discutible
# (cirugía de rodilla, colonoscopía): el verificador podría objetarlo con razón.
CASOS_CON_HALLAZGOS_EXCLUIDOS = {"DER-004", "DER-113"}

ESTADO_SEMBRADO = {
    EstadoHallazgo.AFIRMADO: EstadoHallazgo.NEGADO,
    EstadoHallazgo.NEGADO: EstadoHallazgo.AFIRMADO,
    EstadoHallazgo.ANTECEDENTE: EstadoHallazgo.AFIRMADO,
}


@dataclass(frozen=True)
class CasoParaVerificador:
    id: str
    texto: str
    extraccion: RespuestaExtractor
    tiene_error: bool
    descripcion_del_error: str = ""


def casos_para_verificador(dorado: list[CasoDorado]) -> list[CasoParaVerificador]:
    casos = []
    for caso in dorado:
        if caso.id in CASOS_CON_HALLAZGOS_EXCLUIDOS or not caso.hallazgos:
            continue
        casos.append(CasoParaVerificador(caso.id, caso.texto, _extraccion(caso, caso.hallazgos), tiene_error=False))

        cambiado = next((h for h in caso.hallazgos if h.nombre in HALLAZGOS_DE_ALARMA), caso.hallazgos[0])
        con_error = tuple(HallazgoEsperado(h.nombre, ESTADO_SEMBRADO[h.estado]) if h == cambiado else h
                          for h in caso.hallazgos)
        descripcion = f"«{cambiado.nombre}» como {ESTADO_SEMBRADO[cambiado.estado]} en vez de {cambiado.estado}"
        casos.append(CasoParaVerificador(caso.id, caso.texto, _extraccion(caso, con_error), True, descripcion))
    return casos


def evaluar_verificador(
    verificador: AgenteLlm[RespuestaVerificador], dorado: list[CasoDorado], en_paralelo: int = 1,
) -> tuple[Medidas, Detalles]:
    casos = casos_para_verificador(dorado)
    evaluacion_detenida = Event()   # tras un servicio no disponible, no se revisa ningún caso más

    def revisar(caso: CasoParaVerificador) -> bool | None:
        """True si objeta, False si no, None si no dio una respuesta válida."""
        if evaluacion_detenida.is_set():
            raise ServicioNoDisponible("evaluación detenida por un servicio no disponible")
        try:
            respuesta = verificador.responder(mensaje_para_verificador(caso.texto, caso.extraccion))
        except ServicioNoDisponible:
            evaluacion_detenida.set()
            raise
        except Exception:
            registro.exception("El verificador no dio una respuesta válida", extra={"caso": caso.id})
            return None
        # Igual que en el grafo: solo cuentan las graves que piden un cambio real
        validas = objeciones_que_piden_un_cambio(respuesta, caso.extraccion, caso.texto)
        return any(objecion.es_grave() for objecion in validas)

    hilos = ThreadPoolExecutor(max_workers=max(1, en_paralelo), thread_name_prefix="verificador")
    try:
        objetados = list(hilos.map(revisar, casos))
    finally:
        hilos.shutdown(wait=True, cancel_futures=True)   # ante un error o Ctrl+C, no inicia los pendientes

    con_error = [(c, objetado) for c, objetado in zip(casos, objetados, strict=True) if c.tiene_error]
    correctos = [(c, objetado) for c, objetado in zip(casos, objetados, strict=True) if not c.tiene_error]
    detectados = [objetado is True for _, objetado in con_error]
    objetados_sin_razon = [objetado is not False for _, objetado in correctos]   # sin respuesta cuenta en contra
    detalles: Detalles = {
        "verificador no detectó": [f"{c.id}: {c.descripcion_del_error}" for c, objetado in con_error
                                   if objetado is False],
        "verificador objetó correctas": [f"{c.id}: {c.texto}" for c, objetado in correctos if objetado is True],
        "verificador sin respuesta válida": [c.id for c, objetado in zip(casos, objetados, strict=True)
                                             if objetado is None],
    }
    medidas = {
        "verificador.errores_detectados": Medida(sum(detectados), len(con_error)),
        "verificador.objeciones_falsas": Medida(sum(objetados_sin_razon), len(correctos)),
    }
    return medidas, {tema: casos for tema, casos in detalles.items() if casos}


def _extraccion(caso: CasoDorado, hallazgos: tuple[HallazgoEsperado, ...]) -> RespuestaExtractor:
    return RespuestaExtractor(
        hallazgos=[HallazgoExtraido(nombre=h.nombre, estado=h.estado, cita=caso.texto) for h in hallazgos],
        agudeza=Agudeza.NO_INDICADA, intensidad=Intensidad.NO_INDICADA, evolucion=Evolucion.NO_INDICADA,
        impacto_funcional=False, tipo_consulta=TipoConsulta.SINTOMAS,
        especialidad_mencionada=None,
        # La lectura correcta según la etiqueta: el error sembrado está en un estado, no aquí
        lectura_de_la_guia=LecturaDeLaGuia(razon="según lo que el texto afirma ahora", cita=caso.texto,
                                           urgencia=caso.urgencia),
        otros_hallazgos=[],
    )
