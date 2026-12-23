"""Revisa un salida.csv contra el formato de evaluación del desafío (datos/formato_salida.md).

Sirve para comprobar el archivo antes de entregarlo (`triaje validar-salida`) y como test de
contrato: si un cambio rompe el formato, falla. Devuelve la lista de problemas; vacía si está bien.

Reglas del formato:
  * columnas exactas: derivacion_id, especialidad, urgencia, explicacion, confianza;
  * especialidad y urgencia dentro de sus listas cerradas;
  * explicación de hasta 30 palabras con al menos un dato del texto (aquí: una cita «…» que
    aparece en el texto de la derivación, ya anonimizado, porque la cita sale de ese texto);
  * confianza entre 0 y 1 (o alta/media/baja);
  * con la entrada: una fila por derivación, sin repetidos, en el mismo orden.
"""
import csv
import io
import re

from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.archivos_csv import COLUMNAS_DE_SALIDA
from triaje.dominio.modelos import MAXIMO_PALABRAS_EXPLICACION, Derivacion, Especialidad, Urgencia
from triaje.dominio.texto import contar_palabras, es_cita_literal

CONFIANZA_EN_PALABRAS = {"alta", "media", "baja"}
CITA = re.compile(r"«(.+?)»")


def revisar_salida(contenido: str, derivaciones: list[Derivacion] | None = None) -> list[str]:
    lector = csv.DictReader(io.StringIO(contenido))
    if lector.fieldnames != COLUMNAS_DE_SALIDA:
        return [f"columnas {lector.fieldnames}; se esperaban exactamente {COLUMNAS_DE_SALIDA}"]

    filas = list(lector)
    textos = _textos_anonimizados(derivaciones) if derivaciones else {}
    problemas: list[str] = []
    for numero_de_linea, fila in enumerate(filas, start=2):
        problemas += [f"línea {numero_de_linea} ({fila['derivacion_id']}): {problema}"
                      for problema in _problemas_de_la_fila(fila, textos.get(fila["derivacion_id"]))]
    if derivaciones is not None:
        problemas += _problemas_de_los_ids([fila["derivacion_id"] for fila in filas],
                                           [derivacion.id for derivacion in derivaciones])
    return problemas


def _problemas_de_la_fila(fila: dict[str, str], texto_de_la_derivacion: str | None) -> list[str]:
    problemas = []
    if fila["especialidad"] not in {especialidad.value for especialidad in Especialidad}:
        problemas.append(f"especialidad fuera de la lista: {fila['especialidad']!r}")
    if fila["urgencia"] not in {urgencia.value for urgencia in Urgencia}:
        problemas.append(f"urgencia fuera de la lista: {fila['urgencia']!r}")

    explicacion = fila["explicacion"] or ""
    if contar_palabras(explicacion) > MAXIMO_PALABRAS_EXPLICACION:
        problemas.append(f"explicación de {contar_palabras(explicacion)} palabras (máximo "
                         f"{MAXIMO_PALABRAS_EXPLICACION})")
    cita = CITA.search(explicacion)
    if cita is None:
        problemas.append("la explicación no cita un dato del texto («…»)")
    elif texto_de_la_derivacion is not None:
        sin_puntos_suspensivos = cita.group(1).rstrip("…").strip()   # las citas largas se acortan con …
        if not es_cita_literal(sin_puntos_suspensivos, texto_de_la_derivacion):
            problemas.append(f"la cita «{cita.group(1)}» no aparece en el texto de la derivación")

    if not _confianza_valida(fila["confianza"] or ""):
        problemas.append(f"confianza inválida: {fila['confianza']!r} (número entre 0 y 1, o alta/media/baja)")
    return problemas


def _confianza_valida(confianza: str) -> bool:
    if confianza.strip().lower() in CONFIANZA_EN_PALABRAS:
        return True
    try:
        return 0 <= float(confianza) <= 1
    except ValueError:
        return False


def _problemas_de_los_ids(obtenidos: list[str], esperados: list[str]) -> list[str]:
    problemas = []
    repetidos = sorted({derivacion_id for derivacion_id in obtenidos if obtenidos.count(derivacion_id) > 1})
    if repetidos:
        problemas.append(f"derivacion_id repetidos: {', '.join(repetidos[:5])}")
    faltantes = [derivacion_id for derivacion_id in esperados if derivacion_id not in set(obtenidos)]
    if faltantes:
        problemas.append(f"derivaciones de la entrada que no están en la salida ({len(faltantes)}): "
                         f"{', '.join(faltantes[:5])}")
    sobrantes = [derivacion_id for derivacion_id in obtenidos if derivacion_id not in set(esperados)]
    if sobrantes:
        problemas.append(f"derivaciones de la salida que no están en la entrada ({len(sobrantes)}): "
                         f"{', '.join(sobrantes[:5])}")
    if not (repetidos or faltantes or sobrantes) and obtenidos != esperados:
        problemas.append("las filas no siguen el orden de la entrada")
    return problemas


def _textos_anonimizados(derivaciones: list[Derivacion]) -> dict[str, str]:
    anonimizador = AnonimizadorRegex()
    return {derivacion.id: anonimizador.anonimizar(derivacion.texto).texto for derivacion in derivaciones}

