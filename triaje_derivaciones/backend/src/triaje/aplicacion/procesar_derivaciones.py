"""Caso de uso: procesar un lote de derivaciones y guardar cada resultado.

Pasos por derivación (cada uno es un span de la traza):
  anonimizar -> seleccionar texto clínico -> extraer -> decidir -> explicar

Paralelismo: se procesan varias derivaciones a la vez (`derivaciones_en_paralelo`), porque con un
modelo de lenguaje cada una espera varios segundos la respuesta. Los resultados se guardan desde
el hilo principal y en el orden original, y el mismo texto clínico se extrae una sola vez por lote.

Reglas de seguridad:
  * A partir de la anonimización solo circula texto enmascarado: el texto original no se
    persiste, no se registra en logs y no entra en atributos de la traza.
  * Si la extracción o la decisión fallan en una derivación, esta pasa a Revisión humana en vez
    de detener el lote (la guía pide el resultado seguro ante la duda).
  * Si un servicio externo no está disponible (p. ej., el modelo no existe), el lote se detiene
    y la ejecución queda como fallida: no es un problema de una derivación, sino de configuración.
"""
import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from opentelemetry import context as contexto_otel
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from triaje import VERSION_SISTEMA
from triaje.aplicacion.extracciones_compartidas import ExtraccionesCompartidas, ExtraccionYDecision
from triaje.aplicacion.puertos import (
    Anonimizador,
    ExtractorClinico,
    RepositorioResultados,
    SelectorTextoClinico,
    ServicioNoDisponible,
)
from triaje.dominio.decision import decidir, decidir_especialidad
from triaje.dominio.explicacion import redactar_explicacion
from triaje.dominio.modelos import (
    Decision,
    Derivacion,
    Ejecucion,
    ExtraccionClinica,
    ResultadoDerivacion,
    Urgencia,
)

registro = logging.getLogger(__name__)
trazador = trace.get_tracer("triaje.procesar_derivaciones")


class ProcesarDerivaciones:
    def __init__(
        self,
        anonimizador: Anonimizador,
        selector_texto_clinico: SelectorTextoClinico,
        extractor: ExtractorClinico,
        repositorio: RepositorioResultados,
        derivaciones_en_paralelo: int = 1,
    ) -> None:
        self.anonimizador = anonimizador
        self.selector_texto_clinico = selector_texto_clinico
        self.extractor = extractor
        self.repositorio = repositorio
        self.derivaciones_en_paralelo = max(1, derivaciones_en_paralelo)

    def procesar_lote(
        self, derivaciones: Sequence[Derivacion], al_iniciar: Callable[[Ejecucion], None] | None = None,
        ejecucion_id: str | None = None,
    ) -> Ejecucion:
        """Procesa el lote completo. `al_iniciar` se llama apenas existe la ejecución (la API lo usa
        para responder de inmediato mientras el lote sigue procesándose). `ejecucion_id` permite
        que quien pide el lote conozca su id antes de que termine (la interfaz lo usa en Vercel)."""
        with trazador.start_as_current_span("procesar_lote") as span:
            span.set_attribute("lote.cantidad_derivaciones", len(derivaciones))
            span.set_attribute("lote.derivaciones_en_paralelo", self.derivaciones_en_paralelo)
            span.set_attribute("extractor", self.extractor.nombre)
            ejecucion = self.repositorio.iniciar_ejecucion(
                version_sistema=VERSION_SISTEMA, extractor=self.extractor.nombre, trace_id=_trace_id_actual(),
                total_derivaciones=len(derivaciones), ejecucion_id=ejecucion_id)
            span.set_attribute("ejecucion.id", ejecucion.id)
            if al_iniciar:
                al_iniciar(ejecucion)
            registro.info("Ejecución iniciada", extra={
                "ejecucion_id": ejecucion.id, "cantidad": len(derivaciones),
                "en_paralelo": self.derivaciones_en_paralelo})

            extracciones = ExtraccionesCompartidas()
            contexto_del_lote = contexto_otel.get_current()   # para que los hilos cuelguen de esta traza
            lote_detenido = Event()   # tras un servicio no disponible, no se empieza ninguna derivación más

            def procesar_en_hilo(derivacion: Derivacion) -> ResultadoDerivacion:
                if lote_detenido.is_set():
                    raise ServicioNoDisponible("lote detenido por un servicio no disponible")
                marca = contexto_otel.attach(contexto_del_lote)
                try:
                    return self.procesar_derivacion(derivacion, extracciones)
                except ServicioNoDisponible:
                    lote_detenido.set()
                    raise
                finally:
                    contexto_otel.detach(marca)

            hilos = ThreadPoolExecutor(max_workers=self.derivaciones_en_paralelo, thread_name_prefix="derivacion")
            try:
                # map entrega los resultados en el orden de entrada, aunque terminen en otro orden
                for resultado in hilos.map(procesar_en_hilo, derivaciones):
                    self.repositorio.guardar_resultado(ejecucion.id, resultado)
            except ServicioNoDisponible as error:
                self.repositorio.finalizar_ejecucion(ejecucion.id, fallida=True)
                registro.error("Ejecución detenida: servicio no disponible",
                               extra={"ejecucion_id": ejecucion.id, "error": str(error)})
                raise
            except (Exception, KeyboardInterrupt):   # Ctrl+C incluido: la ejecución no queda "en curso" para siempre
                self.repositorio.finalizar_ejecucion(ejecucion.id, fallida=True)
                registro.exception("Ejecución fallida", extra={"ejecucion_id": ejecucion.id})
                raise
            finally:
                # si algo falló, no inicia las pendientes; las que están en curso terminan (y quedan en la caché)
                hilos.shutdown(wait=True, cancel_futures=True)

            ejecucion = self.repositorio.finalizar_ejecucion(ejecucion.id)
            registro.info("Ejecución terminada", extra={"ejecucion_id": ejecucion.id})
            return ejecucion

    def procesar_derivacion(
        self, derivacion: Derivacion, extracciones: ExtraccionesCompartidas | None = None,
    ) -> ResultadoDerivacion:
        extracciones = extracciones or ExtraccionesCompartidas()
        with trazador.start_as_current_span("procesar_derivacion") as span:
            span.set_attribute("derivacion.id", derivacion.id)

            with trazador.start_as_current_span("anonimizar") as paso:
                texto_anonimizado = self.anonimizador.anonimizar(derivacion.texto)
                paso.set_attribute("datos_personales.ocultados", sum(texto_anonimizado.entidades_ocultadas.values()))

            with trazador.start_as_current_span("seleccionar_texto_clinico") as paso:
                texto_clinico = self.selector_texto_clinico.seleccionar(texto_anonimizado.texto)
                paso.set_attribute("texto_clinico.palabras", len(texto_clinico.split()))

            try:
                (extraccion, decision), reutilizada = extracciones.obtener(
                    texto_clinico, lambda: self._extraer_y_decidir(texto_clinico))
                span.set_attribute("extraccion.reutilizada", reutilizada)
            except ServicioNoDisponible:
                raise   # problema de configuración: lo maneja procesar_lote
            except Exception as error:   # el resultado seguro ante cualquier falla es la revisión humana
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR, "falló la extracción o la decisión"))
                registro.exception("Falló el procesamiento; pasa a revisión humana",
                                   extra={"derivacion_id": derivacion.id})
                extraccion = ExtraccionClinica()
                decision = _decision_por_falla(extraccion)

            # Si no quedó texto clínico, la explicación cita el texto anonimizado completo
            explicacion = redactar_explicacion(decision, texto_clinico or texto_anonimizado.texto)
            span.set_attribute("decision.urgencia", decision.urgencia.value)
            span.set_attribute("decision.especialidad", decision.especialidad.value)
            span.set_attribute("decision.confianza", decision.confianza)
            registro.debug("Derivación procesada", extra={
                "derivacion_id": derivacion.id, "urgencia": decision.urgencia.value,
                "especialidad": decision.especialidad.value, "confianza": decision.confianza})

            return ResultadoDerivacion(
                derivacion_id=derivacion.id,
                texto_anonimizado=texto_anonimizado,
                texto_clinico=texto_clinico,
                extraccion=extraccion,
                decision=decision,
                explicacion=explicacion,
                extractor=self.extractor.nombre,
            )

    def _extraer_y_decidir(self, texto_clinico: str) -> ExtraccionYDecision:
        with trazador.start_as_current_span("extraer") as paso:
            paso.set_attribute("extractor", self.extractor.nombre)
            extraccion = self.extractor.extraer(texto_clinico)
            paso.set_attribute("extraccion.hallazgos", len(extraccion.hallazgos))

        with trazador.start_as_current_span("decidir") as paso:
            decision = decidir(extraccion)
            paso.set_attribute("decision.motivo", decision.motivo)
        return extraccion, decision


def _decision_por_falla(extraccion: ExtraccionClinica) -> Decision:
    return Decision(
        urgencia=Urgencia.REVISION_HUMANA,
        especialidad=decidir_especialidad(extraccion).especialidad,
        motivo="no se pudo procesar automáticamente",
        confianza=0.0,
    )


def _trace_id_actual() -> str | None:
    contexto = trace.get_current_span().get_span_context()
    return format(contexto.trace_id, "032x") if contexto.is_valid else None
