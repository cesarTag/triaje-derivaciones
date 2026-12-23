"""Alcance de la negación y de los antecedentes dentro del texto normalizado.

Negación: "sin", "no", "niega" y "ni" niegan lo que sigue hasta el final de la frase o hasta un
conector ("y", "con", "pero"). Si lo que sigue es una enumeración cerrada con "ni" u "o"
("sin fiebre, tos ni dolor"; "niega dolor, sudoración o desmayos"), se niega la enumeración
completa. "Sin mejoría", "no responde", "no baja" y "no mejora" no niegan un síntoma: describen
la evolución, así que no abren alcance de negación.

Antecedente: una cláusula (tramo entre comas, punto y coma o punto) que habla del pasado
("antecedente de", "hace dos años", "operada", "consolidada") describe algo que ya no ocurre.
"""
import re

Tramo = tuple[int, int]

DISPARADOR_DE_NEGACION = re.compile(r"\b(?:sin|no|niega|ni)\b(?! (?:mejoria|responde|baja|mejora|cede)\b)")
FIN_DE_FRASE = re.compile(r"[;.]")
FIN_DE_ALCANCE_SIMPLE = re.compile(r",| y | con | pero | que ")
_ELEMENTO = r"(?!con |pero |y )[^,;.]+?"
ENUMERACION_NEGADA = re.compile(rf"\w+ {_ELEMENTO}(?:, {_ELEMENTO})+ (?:ni|o) [^,;.]+?(?=$| y | con | pero |[,;.])")

MARCADOR_DE_ANTECEDENTE = re.compile(
    r"\bantecedentes?\b|\bhistoria de\b|\bprevi[oa]s?\b|\boperad[oa]s?\b|\bconsolidad[oa]s?\b"
    r"|\bhace (?:\d+|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince|veinte|varios|muchos) anos?\b")
SEPARADOR_DE_CLAUSULAS = re.compile(r"[,;.]")


def tramos_negados(texto: str) -> list[Tramo]:
    tramos = []
    for disparador in DISPARADOR_DE_NEGACION.finditer(texto):
        inicio = disparador.start()
        fin_de_frase = _posicion_o_final(FIN_DE_FRASE, texto, inicio)
        frase = texto[inicio:fin_de_frase]

        enumeracion = ENUMERACION_NEGADA.match(frase)
        if enumeracion:
            tramos.append((inicio, inicio + enumeracion.end()))
            continue
        fin_simple = FIN_DE_ALCANCE_SIMPLE.search(frase, disparador.end() - inicio)
        tramos.append((inicio, inicio + fin_simple.start() if fin_simple else fin_de_frase))
    return tramos


def clausulas(texto: str) -> list[Tramo]:
    limites = [0] + [separador.end() for separador in SEPARADOR_DE_CLAUSULAS.finditer(texto)] + [len(texto)]
    return [(inicio, fin) for inicio, fin in zip(limites, limites[1:], strict=False) if texto[inicio:fin].strip()]


def tramos_de_antecedente(texto: str) -> list[Tramo]:
    return [(inicio, fin) for inicio, fin in clausulas(texto) if MARCADOR_DE_ANTECEDENTE.search(texto[inicio:fin])]


def clausula_que_contiene(texto: str, posicion: int) -> str:
    """Texto de la cláusula que contiene la posición, sin espacios ni separadores en los bordes."""
    for inicio, fin in clausulas(texto):
        if inicio <= posicion < fin:
            return texto[inicio:fin].strip(" ,;.")
    return texto.strip()


def esta_dentro(posicion: int, tramos: list[Tramo]) -> bool:
    return any(inicio <= posicion < fin for inicio, fin in tramos)


def ocultar_tramos(texto: str, tramos: list[Tramo]) -> str:
    """Reemplaza los tramos por espacios, conservando las posiciones del resto del texto."""
    caracteres = list(texto)
    for inicio, fin in tramos:
        caracteres[inicio:fin] = " " * (fin - inicio)
    return "".join(caracteres)


def _posicion_o_final(patron: re.Pattern, texto: str, desde: int) -> int:
    encontrado = patron.search(texto, desde)
    return encontrado.start() if encontrado else len(texto)
