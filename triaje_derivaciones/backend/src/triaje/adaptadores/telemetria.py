"""Configuración de trazas (OpenTelemetry) y registros (logs en JSON con el trace_id).

El código de la aplicación solo usa la API de OpenTelemetry. Aquí se elige a dónde van los spans:
  * "ninguno": no se exporta nada (la API funciona igual, sin costo).
  * "consola": los spans se escriben en la salida de errores; útil para depurar.
  * "otlp":    se envían por OTLP/HTTP. El destino se configura con las variables estándar
               OTEL_EXPORTER_OTLP_ENDPOINT y OTEL_EXPORTER_OTLP_HEADERS (p. ej., Langfuse).

Los registros incluyen trace_id y span_id para unir cada línea de log con su traza.
"""
import atexit
import json
import logging
import sys
from datetime import UTC, datetime

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from triaje import VERSION_SISTEMA

NOMBRE_SERVICIO = "triaje-derivaciones"
_CAMPOS_PROPIOS_DE_LOGGING = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def configurar_trazas(exportador: str) -> None:
    if exportador == "ninguno":
        return
    if exportador == "consola":
        exportador_de_spans = ConsoleSpanExporter(out=sys.stderr)
    elif exportador == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        exportador_de_spans = OTLPSpanExporter()
    else:
        raise ValueError(f"Exportador de trazas desconocido: {exportador!r}")

    recurso = Resource.create({"service.name": NOMBRE_SERVICIO, "service.version": VERSION_SISTEMA})
    proveedor = TracerProvider(resource=recurso)
    proveedor.add_span_processor(BatchSpanProcessor(exportador_de_spans))
    trace.set_tracer_provider(proveedor)
    atexit.register(proveedor.shutdown)   # envía los spans pendientes antes de terminar


class FormateadorJson(logging.Formatter):
    def format(self, registro: logging.LogRecord) -> str:
        datos = {
            "momento": datetime.fromtimestamp(registro.created, UTC).isoformat(),
            "nivel": registro.levelname,
            "modulo": registro.name,
            "mensaje": registro.getMessage(),
        }
        contexto = trace.get_current_span().get_span_context()
        if contexto.is_valid:
            datos["trace_id"] = format(contexto.trace_id, "032x")
            datos["span_id"] = format(contexto.span_id, "016x")
        datos.update({campo: valor for campo, valor in vars(registro).items()
                      if campo not in _CAMPOS_PROPIOS_DE_LOGGING})
        if registro.exc_info:
            datos["error"] = self.formatException(registro.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_registros(nivel: str) -> None:
    manejador = logging.StreamHandler(sys.stderr)
    manejador.setFormatter(FormateadorJson())
    logging.basicConfig(level=nivel, handlers=[manejador], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)   # sin una línea por cada petición HTTP
