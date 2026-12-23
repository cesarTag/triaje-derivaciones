"""Casos de evaluación y la unidad de medida de todas las métricas.

  * Conjunto dorado: las 40 oraciones etiquetadas, con los hallazgos que deben extraerse (nombre
    y estado), la alarma de la guía que corresponde y las etiquetas oficiales.
  * Conjunto de robustez: urgencias escritas de otra forma (sinónimos, abreviaturas, signos
    fuera de la guía) y casos no urgentes difíciles (negados, leves, antecedentes, mismo tema).
"""
from dataclasses import dataclass

from triaje.dominio.modelos import Especialidad, EstadoHallazgo, Urgencia


@dataclass(frozen=True)
class HallazgoEsperado:
    nombre: str
    estado: EstadoHallazgo


@dataclass(frozen=True)
class CasoDorado:
    id: str
    texto: str
    urgencia: Urgencia
    especialidad: Especialidad
    alarma: str | None
    hallazgos: tuple[HallazgoEsperado, ...]


@dataclass(frozen=True)
class CasoRobustez:
    id: str
    texto: str
    urgente: bool
    grupo: str
    """Urgentes: "guía" o "fuera de guía". No urgentes: "negado", "leve", "antecedente" o "mismo tema"."""


@dataclass(frozen=True)
class Medida:
    """Una métrica como "x de n", para que el informe muestre cantidades y no solo porcentajes."""
    cantidad: int
    total: int

    @property
    def proporcion(self) -> float:
        return self.cantidad / self.total if self.total else 0.0

    def __str__(self) -> str:
        return f"{self.cantidad} de {self.total}"
