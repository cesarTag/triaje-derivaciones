"""Modelos del dominio: el vocabulario común de todas las capas.

Son inmutables (frozen) para que un resultado no cambie después de calculado.
No dependen de bases de datos, LLM ni frameworks web.
"""
from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

MAXIMO_PALABRAS_EXPLICACION = 30


class ModeloInmutable(BaseModel):
    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Valores cerrados (los que exige el formato de salida y la guía)
# ---------------------------------------------------------------------------
class Urgencia(StrEnum):
    URGENTE = "Urgente"
    PREFERENTE = "Preferente"
    REGULAR = "Regular"
    REVISION_HUMANA = "Revisión humana"


class Especialidad(StrEnum):
    CARDIOLOGIA = "Cardiología"
    TRAUMATOLOGIA = "Traumatología"
    DERMATOLOGIA = "Dermatología"
    GASTROENTEROLOGIA = "Gastroenterología"
    SALUD_MENTAL = "Salud mental"
    OTRA = "Otra"


class SistemaCorporal(StrEnum):
    CARDIOVASCULAR = "cardiovascular"
    DIGESTIVO = "digestivo"
    PIEL = "piel"
    MUSCULOESQUELETICO = "musculoesquelético"
    SALUD_MENTAL = "salud mental"
    OTRO = "otro"


class EstadoHallazgo(StrEnum):
    AFIRMADO = "afirmado"          # está presente ahora
    NEGADO = "negado"              # "sin dolor de pecho"
    ANTECEDENTE = "antecedente"    # "fractura operada hace dos años"


class Agudeza(StrEnum):
    HORAS = "horas"
    DIAS = "días"
    SEMANAS = "semanas"
    MESES_O_MAS = "meses o más"
    NO_INDICADA = "no indicada"


class Intensidad(StrEnum):
    LEVE = "leve"
    ALTA = "alta"
    NO_INDICADA = "no indicada"


class Evolucion(StrEnum):
    EMPEORA = "empeora o cambia"
    PERSISTE_SIN_MEJORIA = "persiste o no mejora con tratamiento"
    ESTABLE_O_MEJORA = "estable o en mejoría"
    NO_INDICADA = "no indicada"


class TipoConsulta(StrEnum):
    SINTOMAS = "síntomas"
    CONTROL = "control"
    TAMIZAJE_O_CERTIFICADO = "tamizaje o certificado"


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------
class Derivacion(ModeloInmutable):
    """Derivación tal como llega. Su texto PUEDE contener datos personales:
    solo el anonimizador la lee y nunca se persiste ni se envía a trazas."""
    id: str
    texto: str


class TextoAnonimizado(ModeloInmutable):
    texto: str
    entidades_ocultadas: dict[str, int] = Field(
        default_factory=dict, description="Cantidad ocultada por tipo, p. ej. {'TELEFONO': 1}. Nunca los valores.")


# ---------------------------------------------------------------------------
# Extracción clínica (la produce un extractor: léxico ahora, LLM después)
# ---------------------------------------------------------------------------
class Hallazgo(ModeloInmutable):
    nombre: str = Field(description="Nombre canónico del catálogo, p. ej. 'dolor torácico'.")
    estado: EstadoHallazgo
    cita: str = Field(description="Fragmento literal del texto clínico que respalda el hallazgo.")


class HallazgoFueraDeCatalogo(ModeloInmutable):
    """Algo que el texto describe y el catálogo no nombra ("temblores"). No se descarta: orienta la
    especialidad por su sistema corporal y el verificador lo revisa como cualquier hallazgo."""
    descripcion: str = Field(description="El hallazgo en pocas palabras, p. ej. 'temblores'.")
    estado: EstadoHallazgo
    cita: str = Field(description="Fragmento literal del texto clínico.")
    sistema: SistemaCorporal


class Inferencia(ModeloInmutable):
    """Lectura del texto contra las definiciones generales de la guía, más allá de su lista de
    ejemplos ("ideas de suicidio con plan" es un ejemplo de riesgo vital, no la única forma).
    Siempre anclada a una cita literal, que se valida antes de llegar aquí."""
    fuente: str = Field(description="Quién la hizo: 'extractor' o 'lector independiente'.")
    urgencia: Urgencia = Field(description="Urgente, Preferente o Regular según las definiciones de la guía.")
    razon: str = Field(description="Por qué, en una frase breve.")
    cita: str


class ExtraccionClinica(ModeloInmutable):
    hallazgos: tuple[Hallazgo, ...] = ()
    agudeza: Agudeza = Agudeza.NO_INDICADA
    intensidad: Intensidad = Intensidad.NO_INDICADA
    evolucion: Evolucion = Evolucion.NO_INDICADA
    impacto_funcional: bool = False
    tipo_consulta: TipoConsulta = TipoConsulta.SINTOMAS
    especialidad_mencionada: str | None = Field(
        default=None, description="Especialidad nombrada en el texto ('derivar a inmunología' -> 'inmunología').")
    otros_hallazgos: tuple[HallazgoFueraDeCatalogo, ...] = Field(
        default=(), description="Lo que el texto describe fuera del catálogo. Lo informa el extractor con LLM.")
    inferencias: tuple[Inferencia, ...] = Field(
        default=(), description="Lecturas de los agentes según las definiciones generales de la guía.")
    respaldo: str | None = Field(
        default=None, description="Si el servicio de IA no respondió y se usó la regla simple, por qué.")
    dudas: tuple[str, ...] = Field(
        default=(), description="Motivos por los que la extracción no es confiable (p. ej., los agentes no coinciden).")
    pasos: tuple[str, ...] = Field(
        default=(), description="Cómo se obtuvo la extracción, paso a paso y en palabras simples (para la demo).")

    def nombres_con_estado(self, estado: EstadoHallazgo) -> set[str]:
        return {hallazgo.nombre for hallazgo in self.hallazgos if hallazgo.estado == estado}

    def hallazgos_afirmados(self) -> set[str]:
        return self.nombres_con_estado(EstadoHallazgo.AFIRMADO)

    def inferencias_de(self, urgencia: "Urgencia") -> list["Inferencia"]:
        return [inferencia for inferencia in self.inferencias if inferencia.urgencia == urgencia]

    def cita_de(self, nombre: str) -> str | None:
        return next((hallazgo.cita for hallazgo in self.hallazgos if hallazgo.nombre == nombre), None)


def resumir_hallazgos(hallazgos: Iterable[Hallazgo]) -> str:
    """P. ej. "afirmados: desmayo, palpitaciones; antecedente: infarto"."""
    por_estado: dict[EstadoHallazgo, list[str]] = {}
    for hallazgo in hallazgos:
        por_estado.setdefault(hallazgo.estado, []).append(hallazgo.nombre)
    if not por_estado:
        return "sin hallazgos"
    etiquetas = {EstadoHallazgo.AFIRMADO: "afirmados", EstadoHallazgo.NEGADO: "negados",
                 EstadoHallazgo.ANTECEDENTE: "antecedentes"}
    return "; ".join(f"{etiquetas[estado]}: {', '.join(nombres)}" for estado, nombres in por_estado.items())


# ---------------------------------------------------------------------------
# Decisión y resultado
# ---------------------------------------------------------------------------
class Decision(ModeloInmutable):
    urgencia: Urgencia
    especialidad: Especialidad
    motivo: str = Field(description="Por qué se decidió, en palabras simples.")
    evidencia: str | None = Field(default=None, description="Cita del texto que sostiene la decisión.")
    confianza: float = Field(ge=0, le=1)


class ResultadoDerivacion(ModeloInmutable):
    derivacion_id: str
    texto_anonimizado: TextoAnonimizado
    texto_clinico: str
    extraccion: ExtraccionClinica
    decision: Decision
    explicacion: str
    extractor: str = Field(description="Nombre y versión del extractor que produjo la extracción.")


class EstadoEjecucion(StrEnum):
    EN_CURSO = "en curso"
    TERMINADA = "terminada"
    FALLIDA = "fallida"


class Ejecucion(ModeloInmutable):
    """Una corrida sobre un lote. Reprocesar crea una ejecución nueva: nada se sobrescribe."""
    id: str
    iniciada_en: datetime
    finalizada_en: datetime | None = None
    estado: EstadoEjecucion
    version_sistema: str
    extractor: str
    trace_id: str | None = None
    total_derivaciones: int | None = None


class RevisionHumana(ModeloInmutable):
    """Decisión de una persona sobre una derivación. No borra la del sistema: ambas quedan guardadas."""
    derivacion_id: str
    urgencia: Urgencia
    especialidad: Especialidad
    comentario: str = ""
    revisada_en: datetime


# La bandeja muestra primero lo que no puede esperar y lo que necesita a una persona
PRIORIDAD_EN_LA_BANDEJA = {
    Urgencia.URGENTE: 0,
    Urgencia.REVISION_HUMANA: 1,
    Urgencia.PREFERENTE: 2,
    Urgencia.REGULAR: 3,
}
