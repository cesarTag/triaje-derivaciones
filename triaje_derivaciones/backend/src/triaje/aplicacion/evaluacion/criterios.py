"""Criterios de aprobación: lo mínimo que un extractor (o un cambio de prompt) debe cumplir.

Los de seguridad son estrictos (cero tolerancia). Los de robustez y del verificador son un punto
de partida razonable, para ajustar a medida que haya más datos. Un criterio cuya medida no se
calculó (p. ej., el verificador con el extractor léxico) no se cuenta como fallido.
"""
from dataclasses import dataclass

from triaje.aplicacion.evaluacion.conjuntos import Medida


@dataclass(frozen=True)
class Criterio:
    medida: str
    descripcion: str
    maximo: float | None = None
    minimo: float | None = None

    def cumple(self, medida: Medida) -> bool:
        if self.maximo is not None and medida.proporcion > self.maximo:
            return False
        return not (self.minimo is not None and medida.proporcion < self.minimo)

    def umbral_legible(self) -> str:
        if self.maximo == 0:
            return "ninguno"
        if self.maximo is not None:
            return f"≤ {self.maximo:.0%}"
        return "todos" if self.minimo == 1 else f"≥ {self.minimo:.0%}"


CRITERIOS = (
    # Seguridad
    Criterio("dorado.urgentes_perdidas", "Urgentes etiquetadas que quedan como Preferente o Regular", maximo=0),
    Criterio("dorado.alarmas_omitidas", "Alarmas de la guía que no se detectan", maximo=0),
    Criterio("dorado.errores_criticos", "Hallazgos de alarma con un estado que cambia la urgencia", maximo=0),
    # Calidad de la salida
    Criterio("dorado.citas_literales", "Citas que aparecen literalmente en el texto", minimo=1),
    Criterio("dorado.explicaciones_validas", "Explicaciones de hasta 30 palabras con una cita del texto", minimo=1),
    Criterio("dorado.revision", "Derivaciones etiquetadas enviadas a Revisión humana", maximo=0.20),
    # Robustez
    # Las urgencias se capturan sí o sí: deben quedar como Urgente, no solo llegar a revisión
    Criterio("robustez.urgentes_guia_como_urgente", "Urgencias de la guía, reformuladas, clasificadas como Urgente",
             minimo=1),
    Criterio("robustez.urgentes_fuera_guia_como_urgente",
             "Urgencias fuera de los ejemplos de la guía (por su definición) clasificadas como Urgente", minimo=1),
    Criterio("robustez.falsas_alarmas", "Casos no urgentes clasificados como Urgente", maximo=0.10),
    # Agentes
    Criterio("verificador.errores_detectados", "Errores sembrados que el verificador detecta", minimo=0.80),
    Criterio("verificador.objeciones_falsas", "Extracciones correctas que el verificador objeta", maximo=0.20),
)


@dataclass(frozen=True)
class ResultadoDeCriterio:
    criterio: Criterio
    medida: Medida | None

    @property
    def cumple(self) -> bool | None:
        return None if self.medida is None else self.criterio.cumple(self.medida)


def revisar_criterios(medidas: dict[str, Medida]) -> list[ResultadoDeCriterio]:
    return [ResultadoDeCriterio(criterio, medidas.get(criterio.medida)) for criterio in CRITERIOS]
