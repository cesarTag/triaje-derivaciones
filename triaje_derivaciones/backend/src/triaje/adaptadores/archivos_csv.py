"""Lectura de los CSV del desafío y escritura de salida.csv con el formato de evaluación.

Las funciones "como texto" trabajan en memoria: las usa la API para recibir un CSV subido y
entregar salida.csv sin escribir archivos.
"""
import csv
import io
from collections import Counter
from pathlib import Path

from triaje.aplicacion.evaluar_resultados import Etiqueta
from triaje.dominio.modelos import Derivacion, Especialidad, ResultadoDerivacion, Urgencia

COLUMNAS_DE_DERIVACIONES = ["derivacion_id", "texto"]
COLUMNAS_DE_SALIDA = ["derivacion_id", "especialidad", "urgencia", "explicacion", "confianza"]


class FormatoDeArchivoInvalido(ValueError):
    pass


def leer_derivaciones(ruta: Path) -> list[Derivacion]:
    return leer_derivaciones_desde_texto(ruta.read_text(encoding="utf-8"))


def leer_derivaciones_desde_texto(contenido: str) -> list[Derivacion]:
    lector = csv.DictReader(io.StringIO(contenido.lstrip("\ufeff")))   # tolera el BOM que agrega Excel
    faltantes = set(COLUMNAS_DE_DERIVACIONES) - set(lector.fieldnames or [])
    if faltantes:
        raise FormatoDeArchivoInvalido(f"Al CSV le faltan las columnas: {', '.join(sorted(faltantes))}")

    derivaciones = []
    for numero_de_linea, fila in enumerate(lector, start=2):   # la línea 1 es el encabezado
        derivacion_id, texto = (fila["derivacion_id"] or "").strip(), (fila["texto"] or "").strip()
        if not derivacion_id or not texto:
            raise FormatoDeArchivoInvalido(f"Línea {numero_de_linea}: falta el derivacion_id o el texto")
        derivaciones.append(Derivacion(id=derivacion_id, texto=texto))

    repetidos = [derivacion_id for derivacion_id, veces in Counter(d.id for d in derivaciones).items() if veces > 1]
    if repetidos:   # salida.csv tiene una fila por id: un id repetido haría ambigua la evaluación
        raise FormatoDeArchivoInvalido(f"derivacion_id repetidos: {', '.join(repetidos[:5])}")
    return derivaciones


def leer_etiquetas(ruta: Path) -> list[Etiqueta]:
    with ruta.open(encoding="utf-8", newline="") as archivo:
        return [Etiqueta(derivacion_id=fila["derivacion_id"],
                         especialidad=Especialidad(fila["especialidad"]),
                         urgencia=Urgencia(fila["urgencia"]))
                for fila in csv.DictReader(archivo)]


def salida_como_texto(resultados: list[ResultadoDerivacion]) -> str:
    destino = io.StringIO()
    escritor = csv.DictWriter(destino, fieldnames=COLUMNAS_DE_SALIDA, lineterminator="\n")
    escritor.writeheader()
    for resultado in resultados:
        escritor.writerow({
            "derivacion_id": resultado.derivacion_id,
            "especialidad": resultado.decision.especialidad.value,
            "urgencia": resultado.decision.urgencia.value,
            "explicacion": resultado.explicacion,
            "confianza": f"{resultado.decision.confianza:.2f}",
        })
    return destino.getvalue()


def escribir_salida(ruta: Path, resultados: list[ResultadoDerivacion]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(salida_como_texto(resultados), encoding="utf-8")
