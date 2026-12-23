"""Selector del texto clínico: quita el relleno administrativo y los datos de contacto.

En este conjunto de datos cada derivación mezcla una frase clínica con frases administrativas
que se repiten en muchas derivaciones ("Derivación desde atención primaria."). Una frase que
aparece en muchas derivaciones distintas no describe al paciente: es relleno.

El catálogo de frases administrativas se aprende una vez del corpus y se guarda en un archivo
de texto versionado, para que procesar una derivación nueva no dependa del resto del lote.
"""
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from triaje.dominio.texto import normalizar

FIN_DE_ORACION = re.compile(r"(?<=[.!?])\s+")
MARCADOR_DE_DATO_PERSONAL = re.compile(r"\[[A-Z_]+\]")
MAXIMO_PALABRAS_FRASE_DE_CONTACTO = 4


def dividir_en_oraciones(texto: str) -> list[str]:
    return [oracion.strip() for oracion in FIN_DE_ORACION.split(texto.strip()) if oracion.strip()]


def clave_de_oracion(oracion: str) -> str:
    return " ".join(normalizar(oracion).split())


def es_frase_de_contacto(oracion: str) -> bool:
    """Una oración con datos personales y casi nada más ("RUT [RUT].", "Escribir a [CORREO].").
    Si además trae información clínica ("Paciente [NOMBRE], refiere desmayo...") se conserva."""
    if not MARCADOR_DE_DATO_PERSONAL.search(oracion):
        return False
    palabras_sin_marcadores = re.findall(r"\w+", MARCADOR_DE_DATO_PERSONAL.sub(" ", oracion))
    return len(palabras_sin_marcadores) <= MAXIMO_PALABRAS_FRASE_DE_CONTACTO


def aprender_frases_administrativas(textos_anonimizados: Iterable[str], minimo_repeticiones: int) -> list[str]:
    """Frases que aparecen en al menos `minimo_repeticiones` derivaciones distintas."""
    derivaciones_por_frase: Counter[str] = Counter()
    ejemplo_por_clave: dict[str, str] = {}
    for texto in textos_anonimizados:
        oraciones_unicas = {clave_de_oracion(oracion): oracion for oracion in dividir_en_oraciones(texto)}
        derivaciones_por_frase.update(oraciones_unicas.keys())
        ejemplo_por_clave.update(oraciones_unicas)
    return sorted(ejemplo_por_clave[clave] for clave, veces in derivaciones_por_frase.items()
                  if veces >= minimo_repeticiones)


class SelectorPorFrasesAdministrativas:
    def __init__(self, frases_administrativas: Iterable[str]) -> None:
        self.claves_administrativas = {clave_de_oracion(frase) for frase in frases_administrativas}

    @classmethod
    def desde_archivo(cls, ruta: Path) -> "SelectorPorFrasesAdministrativas":
        if not ruta.exists():
            raise FileNotFoundError(
                f"No existe el catálogo de frases administrativas '{ruta}'. "
                "Genéralo con: triaje aprender-frases-administrativas <derivaciones.csv>")
        lineas = ruta.read_text(encoding="utf-8").splitlines()
        return cls(linea for linea in lineas if linea.strip() and not linea.startswith("#"))

    def seleccionar(self, texto_anonimizado: str) -> str:
        oraciones_clinicas = [
            oracion for oracion in dividir_en_oraciones(texto_anonimizado)
            if clave_de_oracion(oracion) not in self.claves_administrativas and not es_frase_de_contacto(oracion)
        ]
        return " ".join(oraciones_clinicas)
