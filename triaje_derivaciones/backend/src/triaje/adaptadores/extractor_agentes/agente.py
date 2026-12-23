"""Un agente = un skill (instrucciones versionadas) + un esquema de respuesta + un modelo.

Cada llamada queda como un span con atributos gen_ai.* (Langfuse los muestra como una
"generación", con modelo y tokens) y con el mensaje y la respuesta, que ya están anonimizados.
Si la respuesta no cumple el esquema, se reintenta una vez indicando el error al modelo.
"""
from opentelemetry import trace
from pydantic import BaseModel, ValidationError

from triaje.adaptadores.extractor_agentes.skills import Skill
from triaje.aplicacion.puertos import ModeloLenguaje, RespuestaDelModelo

trazador = trace.get_tracer("triaje.agentes")


class RespuestaInvalida(ValueError):
    pass


class AgenteLlm[Respuesta: BaseModel]:
    def __init__(self, skill: Skill, esquema_de_respuesta: type[Respuesta], modelo: ModeloLenguaje) -> None:
        self.skill = skill
        self.esquema_de_respuesta = esquema_de_respuesta
        self.modelo = modelo

    def responder(self, mensaje: str) -> Respuesta:
        try:
            return self._llamar(mensaje)
        except ValidationError as error:
            correccion = (f"{mensaje}\n\nTu respuesta anterior no cumplía el formato pedido "
                          f"({error.error_count()} errores, el primero: {error.errors()[0]['msg']}). "
                          "Responde de nuevo con un JSON que cumpla el esquema.")
            try:
                return self._llamar(correccion)
            except ValidationError as segundo_error:
                mensaje_de_error = f"El agente {self.skill.identificador} no devolvió un JSON válido en dos intentos"
                raise RespuestaInvalida(mensaje_de_error) from segundo_error

    def _llamar(self, mensaje: str) -> Respuesta:
        with trazador.start_as_current_span(f"agente {self.skill.nombre}") as span:
            proveedor = self.modelo.nombre.split("/", 1)[0]
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.system", proveedor)
            span.set_attribute("gen_ai.request.model", self.modelo.nombre)
            span.set_attribute("skill", self.skill.identificador)
            span.set_attribute("langfuse.observation.input", mensaje)

            respuesta = self.modelo.generar_json(
                self.skill.instrucciones, mensaje, self.esquema_de_respuesta.model_json_schema())

            _registrar_respuesta(span, respuesta)
            return self.esquema_de_respuesta.model_validate_json(respuesta.contenido)


def _registrar_respuesta(span: trace.Span, respuesta: RespuestaDelModelo) -> None:
    span.set_attribute("langfuse.observation.output", respuesta.contenido)
    span.set_attribute("llm.desde_cache", respuesta.desde_cache)
    if respuesta.tokens_entrada is not None:
        span.set_attribute("gen_ai.usage.input_tokens", respuesta.tokens_entrada)
    if respuesta.tokens_salida is not None:
        span.set_attribute("gen_ai.usage.output_tokens", respuesta.tokens_salida)
