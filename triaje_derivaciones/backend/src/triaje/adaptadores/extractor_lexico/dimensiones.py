"""Dimensiones clínicas generales detectadas con palabras clave.

Agudeza, intensidad y evolución se leen solo en el texto AFIRMADO (sin lo negado ni los
antecedentes): "sin dolor intenso" no indica intensidad alta. El tipo de consulta y la
especialidad mencionada se leen en el texto completo.

Cada lista se revisa en orden y gana la primera que coincide: así, si un texto dice "intenso"
y "leve", la intensidad es alta (ante la duda, lo más grave).
"""
import re

from triaje.dominio.modelos import Agudeza, Evolucion, Intensidad, TipoConsulta

AGUDEZA_POR_PATRON = [
    (Agudeza.HORAS, r"\bhoras?\b|esta manana|anoche|\bayer\b|\bhoy\b|subit\w*"),
    (Agudeza.DIAS, r"\bdias?\b"),
    (Agudeza.SEMANAS, r"\bsemanas?\b"),
    (Agudeza.MESES_O_MAS, r"\bmes(?:es)?\b|\banos?\b"),
]
INTENSIDAD_POR_PATRON = [
    (Intensidad.ALTA, r"intens\w*|opresiv\w*|extens\w*|\balta\b|expuest\w*|subit\w*|abundant\w*|grave\w*|sever\w*"),
    (Intensidad.LEVE, r"\bleve\b|ocasional\w*|molestia\w*"),
]
EVOLUCION_POR_PATRON = [
    (Evolucion.EMPEORA, r"progresiv\w*|crecio|empeor\w*|cambio de|aumenta\w*|\bnuev[oa]s?\b"),
    (Evolucion.PERSISTE_SIN_MEJORIA, r"sin mejoria|no responde|no baja|no mejora|persistente\w*|refractari\w*"
                                     r"|recurrente\w*|cada semana|frecuente\w*"),
    (Evolucion.ESTABLE_O_MEJORA, r"estable\w*|bien controlad\w*|\bmejora\b|buena movilidad"),
]
TIPO_CONSULTA_POR_PATRON = [
    (TipoConsulta.TAMIZAJE_O_CERTIFICADO, r"tamizaje|certificado|chequeo|preventiv\w*"),
    (TipoConsulta.CONTROL, r"^control\b|control (?:anual|de rutina|de la vista)|posoperatorio"),
]
IMPACTO_FUNCIONAL = re.compile(r"limita\w*|dificultad para (?!tragar)\w+|temor a salir|afecta\w*")
ESPECIALIDAD_MENCIONADA = re.compile(
    r"derivar a (?P<derivar_a>[a-z ]+?)(?=[.;,]|$)"
    r"|\b(?P<nombrada>cardiologia|traumatologia|dermatologia|gastroenterologia|salud mental|psiquiatria)\b")


def primera_coincidencia[Valor](texto: str, valores_por_patron: list[tuple[Valor, str]], por_defecto: Valor) -> Valor:
    return next((valor for valor, patron in valores_por_patron if re.search(patron, texto)), por_defecto)


def detectar_agudeza(texto_afirmado: str) -> Agudeza:
    return primera_coincidencia(texto_afirmado, AGUDEZA_POR_PATRON, Agudeza.NO_INDICADA)


def detectar_intensidad(texto_afirmado: str) -> Intensidad:
    return primera_coincidencia(texto_afirmado, INTENSIDAD_POR_PATRON, Intensidad.NO_INDICADA)


def detectar_evolucion(texto_afirmado: str) -> Evolucion:
    return primera_coincidencia(texto_afirmado, EVOLUCION_POR_PATRON, Evolucion.NO_INDICADA)


def detectar_tipo_consulta(texto: str) -> TipoConsulta:
    return primera_coincidencia(texto, TIPO_CONSULTA_POR_PATRON, TipoConsulta.SINTOMAS)


def detectar_impacto_funcional(texto_afirmado: str) -> bool:
    return bool(IMPACTO_FUNCIONAL.search(texto_afirmado))


def detectar_especialidad_mencionada(texto: str) -> str | None:
    coincidencia = ESPECIALIDAD_MENCIONADA.search(texto)
    if not coincidencia:
        return None
    return (coincidencia.group("derivar_a") or coincidencia.group("nombrada")).strip()
