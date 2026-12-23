"""Avance de una corrida larga, contado en llamadas al modelo.

Envuelve a otro ModeloLenguaje (normalmente la caché) y, cada `cada` llamadas, escribe una línea
como esta en stderr:

    [ 40/454 llamadas] 40 guardadas (25 de la caché, 15 nuevas) · 0 fallidas · 7,9 s por llamada nueva · faltan ~52 min

"Guardadas" son las respuestas que ya están en disco: si la corrida se corta, volver a correr el
mismo comando las reutiliza desde la caché y solo consulta al modelo por las que faltan.

El tiempo restante supone que lo que falta son llamadas nuevas (al reanudar, las de la caché
salen primero y casi sin costo, así que la estimación se ajusta sola).
"""
import sys
import time
from collections.abc import Callable
from threading import Lock
from typing import Any

from triaje.aplicacion.puertos import ModeloLenguaje, RespuestaDelModelo


def escribir_en_stderr(linea: str) -> None:
    print(linea, file=sys.stderr, flush=True)


class ModeloConAvance:
    def __init__(
        self,
        modelo: ModeloLenguaje,
        llamadas_previstas: int | None = None,
        cada: int = 10,
        escribir: Callable[[str], None] = escribir_en_stderr,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.nombre = modelo.nombre
        self.modelo = modelo
        self.llamadas_previstas = llamadas_previstas
        self.cada = cada
        self.escribir = escribir
        self.reloj = reloj
        self._candado = Lock()   # las llamadas llegan desde varios hilos
        self._inicio: float | None = None
        self.llamadas = 0
        self.de_la_cache = 0
        self.nuevas = 0
        self.fallidas = 0

    def generar_json(self, instrucciones: str, mensaje: str, esquema: dict[str, Any]) -> RespuestaDelModelo:
        with self._candado:
            if self._inicio is None:
                self._inicio = self.reloj()
        try:
            respuesta = self.modelo.generar_json(instrucciones, mensaje, esquema)
        except Exception:
            self._contar(fallida=True)
            raise
        self._contar(desde_cache=respuesta.desde_cache)
        return respuesta

    def resumen(self) -> str:
        minutos = (self.reloj() - self._inicio) / 60 if self._inicio is not None else 0
        return (f"Llamadas al modelo: {self.llamadas} ({self.de_la_cache} de la caché, {self.nuevas} nuevas, "
                f"{self.fallidas} fallidas) en {minutos:.0f} min.")

    def _contar(self, desde_cache: bool = False, fallida: bool = False) -> None:
        with self._candado:
            self.llamadas += 1
            if fallida:
                self.fallidas += 1
            elif desde_cache:
                self.de_la_cache += 1
            else:
                self.nuevas += 1
            if self.llamadas % self.cada == 0:
                self.escribir(self._linea_de_avance())

    def _linea_de_avance(self) -> str:
        previstas = self.llamadas_previstas
        contador = f"[{self.llamadas:>4}/{previstas} llamadas]" if previstas else f"[{self.llamadas:>4} llamadas]"
        partes = [
            f"{self.de_la_cache + self.nuevas} guardadas ({self.de_la_cache} de la caché, {self.nuevas} nuevas)",
            f"{self.fallidas} fallidas",
        ]
        if self.nuevas:
            segundos_por_llamada = (self.reloj() - self._inicio) / self.nuevas
            partes.append(f"{segundos_por_llamada:.1f} s por llamada nueva".replace(".", ","))
            if previstas and previstas > self.llamadas:
                minutos_restantes = (previstas - self.llamadas) * segundos_por_llamada / 60
                partes.append(f"faltan ~{minutos_restantes:.0f} min" if minutos_restantes >= 1 else "falta <1 min")
        return f"{contador} " + " · ".join(partes)
