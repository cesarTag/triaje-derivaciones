"""Decisión de urgencia y especialidad a partir de la extracción clínica.

El orden sigue la prioridad de la guía: primero lo que no se puede dejar pasar, después la duda
(Revisión humana) y al final Preferente o Regular. La regla es asimétrica: una urgencia nunca baja.

1. Urgente si se cumple una alarma de la guía (regla fija), o si un agente infiere, con una cita
   literal, que el texto cumple la definición de Urgente de la guía ("riesgo vital o daño grave en
   horas o días"). Las alarmas de la guía son ejemplos de esa definición, no una lista cerrada: por
   eso se usa un modelo de lenguaje y no solo reglas fijas.
2. Revisión humana ante una alarma incompleta (se muestra primero, por ser lo más grave), dudas de
   los agentes o falta de información clínica.
3. Preferente por los criterios de la guía o por inferencia; si no, Regular.

La confianza es una regla simple y explicable, no una probabilidad: depende del camino que llevó
a la decisión y de cuántas fuentes coinciden.
"""
from collections import Counter
from dataclasses import dataclass

from triaje.dominio.catalogo import (
    ESPECIALIDAD_POR_NOMBRE_EN_TEXTO,
    ESPECIALIDAD_POR_SISTEMA,
    sistema_de,
)
from triaje.dominio.guia_urgencia import alarmas_completas, alarmas_incompletas, criterios_de_preferente
from triaje.dominio.modelos import (
    Decision,
    Especialidad,
    EstadoHallazgo,
    ExtraccionClinica,
    Inferencia,
    SistemaCorporal,
    TipoConsulta,
    Urgencia,
)
from triaje.dominio.texto import normalizar

# Confianza según el camino de la decisión
CONFIANZA_ALARMA_DE_LA_GUIA = 0.95
CONFIANZA_URGENCIA_INFERIDA_CON_RESPALDO = 0.90   # dos agentes coinciden, o hay una alarma incompleta
CONFIANZA_URGENCIA_INFERIDA = 0.80
CONFIANZA_PREFERENTE_POR_CRITERIOS = 0.85
CONFIANZA_PREFERENTE_INFERIDO = 0.75
CONFIANZA_REGULAR = 0.80
CONFIANZA_REVISION = 0.50


@dataclass(frozen=True)
class DecisionDeUrgencia:
    urgencia: Urgencia
    motivo: str
    evidencia: str | None
    confianza: float


@dataclass(frozen=True)
class DecisionDeEspecialidad:
    especialidad: Especialidad
    confianza: float


def decidir(extraccion: ExtraccionClinica) -> Decision:
    urgencia = decidir_urgencia(extraccion)
    especialidad = decidir_especialidad(extraccion)
    confianza = min(urgencia.confianza, especialidad.confianza)
    # Si el servicio de IA no respondió, la explicación lo dice: es la regla simple (R6 del desafío)
    motivo = f"respaldo con regla simple, {urgencia.motivo}" if extraccion.respaldo else urgencia.motivo
    return Decision(
        urgencia=urgencia.urgencia,
        especialidad=especialidad.especialidad,
        motivo=motivo,
        evidencia=urgencia.evidencia,
        confianza=round(confianza, 2),
    )


def decidir_urgencia(extraccion: ExtraccionClinica) -> DecisionDeUrgencia:
    afirmados = extraccion.hallazgos_afirmados()
    incompletas = alarmas_incompletas(extraccion)

    completas = alarmas_completas(extraccion)
    if completas:
        alarma = completas[0]
        return DecisionDeUrgencia(
            urgencia=Urgencia.URGENTE,
            motivo=f"alarma de la guía ({alarma.nombre})",
            evidencia=_primera_cita(extraccion, alarma.hallazgos_presentes(afirmados)),
            confianza=CONFIANZA_ALARMA_DE_LA_GUIA,
        )

    urgentes = extraccion.inferencias_de(Urgencia.URGENTE)
    if urgentes:   # ni las dudas ni un desacuerdo bajan una urgencia: solo bajan la confianza
        respaldada = len({inferencia.fuente for inferencia in urgentes}) > 1 or bool(incompletas)
        return DecisionDeUrgencia(
            urgencia=Urgencia.URGENTE,
            motivo=_motivo_inferido(urgentes),
            evidencia=urgentes[0].cita,
            confianza=CONFIANZA_URGENCIA_INFERIDA_CON_RESPALDO if respaldada else CONFIANZA_URGENCIA_INFERIDA,
        )

    if incompletas:   # antes que las dudas: en la revisión se debe ver primero lo más grave
        alarma = incompletas[0]
        presentes = alarma.hallazgos_presentes(afirmados)
        return DecisionDeUrgencia(
            urgencia=Urgencia.REVISION_HUMANA,
            motivo=f"posible alarma incompleta ({alarma.nombre}), solo con {' y '.join(presentes)}",
            evidencia=_primera_cita(extraccion, presentes),
            confianza=CONFIANZA_REVISION,
        )

    if extraccion.dudas:
        return DecisionDeUrgencia(
            urgencia=Urgencia.REVISION_HUMANA,
            motivo=f"lectura automática con dudas ({extraccion.dudas[0]})",
            evidencia=None,
            confianza=CONFIANZA_REVISION,
        )

    sin_hallazgos = not extraccion.hallazgos and not extraccion.otros_hallazgos
    if sin_hallazgos and extraccion.tipo_consulta == TipoConsulta.SINTOMAS:
        return DecisionDeUrgencia(
            urgencia=Urgencia.REVISION_HUMANA,
            motivo="no se identificó información clínica suficiente",
            evidencia=None,
            confianza=CONFIANZA_REVISION,
        )

    evidencia_general = _primera_cita(extraccion, [hallazgo.nombre for hallazgo in extraccion.hallazgos])
    criterios = criterios_de_preferente(extraccion)
    if criterios:
        return DecisionDeUrgencia(
            urgencia=Urgencia.PREFERENTE,
            motivo=f"sin alarma, pero {' y '.join(criterios)}",
            evidencia=evidencia_general,
            confianza=CONFIANZA_PREFERENTE_POR_CRITERIOS,
        )

    preferentes = extraccion.inferencias_de(Urgencia.PREFERENTE)
    if preferentes:
        return DecisionDeUrgencia(
            urgencia=Urgencia.PREFERENTE,
            motivo=_motivo_inferido(preferentes),
            evidencia=preferentes[0].cita,
            confianza=CONFIANZA_PREFERENTE_INFERIDO,
        )

    return DecisionDeUrgencia(
        urgencia=Urgencia.REGULAR,
        motivo=f"sin alarma ni criterios de preferente ({extraccion.tipo_consulta.value})",
        evidencia=evidencia_general,
        confianza=CONFIANZA_REGULAR,
    )


def _motivo_inferido(inferencias: list[Inferencia]) -> str:
    """P. ej. "Urgente por inferencia (extractor y lector independiente) — ideación suicida activa"."""
    fuentes = " y ".join(dict.fromkeys(inferencia.fuente for inferencia in inferencias))
    return f"{inferencias[0].urgencia} por inferencia ({fuentes}) — {inferencias[0].razon}"


def decidir_especialidad(extraccion: ExtraccionClinica) -> DecisionDeEspecialidad:
    """Primero la especialidad nombrada en el texto; si no hay, el sistema corporal más
    mencionado (hallazgos del catálogo y fuera de él): primero entre los afirmados y, si no hay,
    entre los negados y antecedentes ("sin dolor de pecho" orienta a Cardiología)."""
    if extraccion.especialidad_mencionada:
        nombre = normalizar(extraccion.especialidad_mencionada).strip()
        return DecisionDeEspecialidad(ESPECIALIDAD_POR_NOMBRE_EN_TEXTO.get(nombre, Especialidad.OTRA), 1.0)

    for estados in ({EstadoHallazgo.AFIRMADO}, {EstadoHallazgo.NEGADO, EstadoHallazgo.ANTECEDENTE}):
        sistemas = [sistema_de(h.nombre) for h in extraccion.hallazgos if h.estado in estados]
        # Los hallazgos fuera del catálogo también orientan, salvo "otro", que no apunta a ninguna
        sistemas += [h.sistema for h in extraccion.otros_hallazgos
                     if h.estado in estados and h.sistema != SistemaCorporal.OTRO]
        conteo = Counter(sistema for sistema in sistemas if sistema is not None)
        if not conteo:
            continue
        # most_common conserva el orden de aparición ante empates: la decisión es determinista
        (sistema_principal, veces), *resto = conteo.most_common()
        hay_empate = bool(resto) and resto[0][1] == veces
        return DecisionDeEspecialidad(ESPECIALIDAD_POR_SISTEMA[sistema_principal], 0.6 if hay_empate else 0.9)

    return DecisionDeEspecialidad(Especialidad.OTRA, 0.6)


def _primera_cita(extraccion: ExtraccionClinica, nombres: list[str]) -> str | None:
    return next((cita for nombre in nombres if (cita := extraccion.cita_de(nombre))), None)
