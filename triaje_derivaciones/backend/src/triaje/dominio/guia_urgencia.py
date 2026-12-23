"""Reglas de la guía de urgencia, expresadas sobre hallazgos canónicos AFIRMADOS.

Un hallazgo negado ("sin dolor de pecho") o un antecedente ("fractura operada hace dos años")
nunca activa una alarma: la guía dice que el síntoma negado no cuenta, y un antecedente no es
un riesgo actual.
"""
from dataclasses import dataclass

from triaje.dominio.modelos import EstadoHallazgo, Evolucion, ExtraccionClinica


@dataclass(frozen=True)
class AlarmaDeLaGuia:
    nombre: str
    requiere_todos: frozenset[str] = frozenset()
    requiere_alguno: frozenset[str] = frozenset()
    sugerida_por: frozenset[str] = frozenset()
    """Hallazgos que, presentes sin el resto de la alarma, justifican que la revise una persona."""

    def esta_completa(self, afirmados: set[str]) -> bool:
        tiene_todos = self.requiere_todos <= afirmados
        tiene_alguno = not self.requiere_alguno or bool(self.requiere_alguno & afirmados)
        return tiene_todos and tiene_alguno

    def esta_sugerida_sin_completar(self, afirmados: set[str], negados: set[str] = frozenset()) -> bool:
        """Sugerida y sin completar, salvo que el texto niegue lo que le falta: "aftas, sin fiebre"
        ya no puede ser una erupción con fiebre. Lo que falta sin mencionarse sí deja la duda."""
        if not (self.sugerida_por & afirmados) or self.esta_completa(afirmados):
            return False
        falta_y_esta_negado = bool((self.requiere_todos - afirmados) & negados)
        ninguno_posible = bool(self.requiere_alguno) and self.requiere_alguno <= negados
        return not (falta_y_esta_negado or ninguno_posible)

    def hallazgos_presentes(self, afirmados: set[str]) -> list[str]:
        involucrados = self.requiere_todos | self.requiere_alguno | self.sugerida_por
        return sorted(involucrados & afirmados)


ALARMAS_DE_LA_GUIA = (
    AlarmaDeLaGuia(
        nombre="sangrado digestivo",
        requiere_alguno=frozenset({"vómitos con sangre", "deposiciones negras"}),
    ),
    AlarmaDeLaGuia(
        nombre="dolor de pecho opresivo con síntomas",
        requiere_todos=frozenset({"dolor torácico opresivo"}),
        requiere_alguno=frozenset({"sudoración", "náuseas", "falta de aire", "desmayo"}),
        sugerida_por=frozenset({"dolor torácico opresivo"}),
    ),
    AlarmaDeLaGuia(
        nombre="desmayo con palpitaciones",
        requiere_todos=frozenset({"desmayo", "palpitaciones"}),
        sugerida_por=frozenset({"desmayo"}),
    ),
    AlarmaDeLaGuia(
        nombre="pérdida de fuerza con compromiso de esfínteres",
        requiere_todos=frozenset({"pérdida de fuerza", "incontinencia"}),
        sugerida_por=frozenset({"pérdida de fuerza"}),
    ),
    AlarmaDeLaGuia(
        nombre="fractura expuesta",
        requiere_todos=frozenset({"fractura expuesta"}),
    ),
    AlarmaDeLaGuia(
        nombre="ideas de suicidio con plan",
        requiere_todos=frozenset({"ideación suicida con plan"}),
        sugerida_por=frozenset({"ideación suicida"}),
    ),
    AlarmaDeLaGuia(
        nombre="erupción con fiebre y compromiso de mucosas",
        requiere_todos=frozenset({"fiebre", "lesiones en mucosas"}),
        sugerida_por=frozenset({"lesiones en mucosas"}),
    ),
)


def alarmas_completas(extraccion: ExtraccionClinica) -> list[AlarmaDeLaGuia]:
    afirmados = extraccion.hallazgos_afirmados()
    return [alarma for alarma in ALARMAS_DE_LA_GUIA if alarma.esta_completa(afirmados)]


def alarmas_incompletas(extraccion: ExtraccionClinica) -> list[AlarmaDeLaGuia]:
    afirmados = extraccion.hallazgos_afirmados()
    negados = {h.nombre for h in extraccion.hallazgos if h.estado == EstadoHallazgo.NEGADO}
    return [alarma for alarma in ALARMAS_DE_LA_GUIA if alarma.esta_sugerida_sin_completar(afirmados, negados)]


def criterios_de_preferente(extraccion: ExtraccionClinica) -> list[str]:
    """Criterios de la guía para Preferente: síntomas que limitan la vida diaria o que cambian
    con rapidez, sin riesgo inmediato. Los ejemplos de la guía (dolor que no mejora, lunar que
    cambia, disfagia progresiva, hipertensión sin control) son casos de estos criterios."""
    criterios = []
    if extraccion.impacto_funcional:
        criterios.append("limita la vida diaria")
    if extraccion.evolucion == Evolucion.EMPEORA:
        criterios.append("cambia o progresa")
    if extraccion.evolucion == Evolucion.PERSISTE_SIN_MEJORIA:
        criterios.append("persiste o no mejora con tratamiento")
    if "baja de peso" in extraccion.hallazgos_afirmados():
        criterios.append("baja de peso")
    return criterios
