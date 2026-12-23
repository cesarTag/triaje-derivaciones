"""Extracciones compartidas dentro de un lote: el mismo texto clínico se extrae una sola vez.

Las derivaciones de un caso suelen repetir el texto clínico con distinto relleno o datos de
contacto: en el desafío, 120 derivaciones tienen 49 textos clínicos distintos. La extracción
depende solo del texto clínico, así que se calcula una vez y se reutiliza. Si dos hilos llegan
a la vez con el mismo texto, el segundo espera el resultado del primero en vez de repetir las
llamadas al modelo.

Esto ahorra llamadas y, además, garantiza que derivaciones con el mismo texto reciban la misma
decisión.
"""
from collections.abc import Callable
from concurrent.futures import Future
from threading import Lock

from triaje.dominio.modelos import Decision, ExtraccionClinica

ExtraccionYDecision = tuple[ExtraccionClinica, Decision]


class ExtraccionesCompartidas:
    def __init__(self) -> None:
        self._candado = Lock()
        self._por_texto: dict[str, Future[ExtraccionYDecision]] = {}

    def obtener(
        self, texto_clinico: str, calcular: Callable[[], ExtraccionYDecision],
    ) -> tuple[ExtraccionYDecision, bool]:
        """Devuelve (resultado, reutilizado). Solo el primer hilo con un texto llama a `calcular`;
        si `calcular` falla, el error se entrega a todos los que esperaban ese texto."""
        with self._candado:
            futuro = self._por_texto.get(texto_clinico)
            soy_el_primero = futuro is None
            if soy_el_primero:
                futuro = Future()
                self._por_texto[texto_clinico] = futuro

        if soy_el_primero:
            try:
                futuro.set_result(calcular())
            except BaseException as error:
                futuro.set_exception(error)
        return futuro.result(), not soy_el_primero
