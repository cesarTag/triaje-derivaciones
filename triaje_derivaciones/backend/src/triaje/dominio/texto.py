"""Normalización de texto compartida por las reglas del dominio y los adaptadores."""
import unicodedata


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes. Conserva el largo del texto (si viene en forma NFC), de modo que
    una posición encontrada en el texto normalizado sirve para citar el texto original."""
    descompuesto = unicodedata.normalize("NFD", unicodedata.normalize("NFC", texto).lower())
    return "".join(caracter for caracter in descompuesto if not unicodedata.combining(caracter))


def forma_comparable(texto: str) -> str:
    """Para comparar citas con el texto: sin mayúsculas, tildes ni espacios repetidos."""
    return " ".join(normalizar(texto).split())


def es_cita_literal(cita: str, texto: str) -> bool:
    return bool(cita.strip()) and forma_comparable(cita) in forma_comparable(texto)


def contar_palabras(texto: str) -> int:
    return len(texto.split())
