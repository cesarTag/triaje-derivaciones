"""Anonimizador determinista con expresiones regulares.

Reemplaza cada dato personal por un marcador ([CORREO], [RUT], [TELEFONO], [NOMBRE]).
Los correos y RUT van primero, para que sus dígitos no se confundan con teléfonos.

Limitación conocida: los nombres se detectan como 2 a 4 palabras con mayúscula inicial que no
empiezan la oración. Basta para este conjunto de datos; con texto libre real conviene sumar un
modelo de reconocimiento de entidades.
"""
import re

from triaje.dominio.modelos import TextoAnonimizado

PATRONES_DE_DATOS_PERSONALES: list[tuple[str, re.Pattern]] = [
    ("CORREO", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("RUT", re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b")),
    ("TELEFONO", re.compile(r"(?:\+?56\s?)?9\s?\d{4}\s?\d{4}\b")),
    # Palabras con mayúscula precedidas de minúscula, coma o dos puntos: no son inicio de oración.
    ("NOMBRE", re.compile(r"(?<=[a-záéíóúñ,:] )[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?: [A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,3}")),
]


class AnonimizadorRegex:
    def anonimizar(self, texto: str) -> TextoAnonimizado:
        entidades_ocultadas: dict[str, int] = {}
        for tipo, patron in PATRONES_DE_DATOS_PERSONALES:
            texto, cantidad = patron.subn(f"[{tipo}]", texto)
            if cantidad:
                entidades_ocultadas[tipo] = cantidad
        return TextoAnonimizado(texto=texto, entidades_ocultadas=entidades_ocultadas)
