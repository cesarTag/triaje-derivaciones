"""Caso de uso: evaluar la calidad de un extractor con los conjuntos dorado y de robustez.

Procesa los textos con el mismo flujo que producción (ProcesarDerivaciones, con paralelismo y
trazas), pero guarda los resultados en un repositorio aparte para no mezclar evaluaciones con
ejecuciones reales. Medidas adicionales (p. ej., del verificador) se suman al informe.
"""
from dataclasses import dataclass, field
from datetime import UTC, datetime

from triaje.aplicacion.evaluacion.conjuntos import CasoDorado, CasoRobustez, Medida
from triaje.aplicacion.evaluacion.criterios import ResultadoDeCriterio, revisar_criterios
from triaje.aplicacion.evaluacion.metricas import Detalles, Medidas, medir_dorado, medir_robustez
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.dominio.modelos import Derivacion


@dataclass
class InformeDeCalidad:
    extractor: str
    fecha: datetime
    medidas: dict[str, Medida]
    detalles: Detalles = field(default_factory=dict)

    @property
    def criterios(self) -> list[ResultadoDeCriterio]:
        return revisar_criterios(self.medidas)

    @property
    def aprobado(self) -> bool:
        return all(resultado.cumple is not False for resultado in self.criterios)


def evaluar_calidad(
    procesador: ProcesarDerivaciones,
    dorado: list[CasoDorado],
    robustez: list[CasoRobustez],
    medidas_adicionales: tuple[Medidas, Detalles] | None = None,
) -> InformeDeCalidad:
    derivaciones = [Derivacion(id=caso.id, texto=caso.texto) for caso in [*dorado, *robustez]]
    ejecucion = procesador.procesar_lote(derivaciones)
    resultados = {r.derivacion_id: r for r in procesador.repositorio.resultados_de(ejecucion.id)}

    medidas, detalles = medir_dorado(dorado, resultados)
    medidas_robustez, detalles_robustez = medir_robustez(robustez, resultados)
    medidas |= medidas_robustez
    detalles |= detalles_robustez
    if medidas_adicionales:
        medidas |= medidas_adicionales[0]
        detalles |= medidas_adicionales[1]

    return InformeDeCalidad(extractor=procesador.extractor.nombre, fecha=datetime.now(UTC),
                            medidas=medidas, detalles=detalles)
