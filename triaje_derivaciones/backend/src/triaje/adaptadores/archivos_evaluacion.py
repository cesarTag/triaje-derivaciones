"""Lectura de los conjuntos de evaluación (JSON Lines) y guardado de los informes de calidad."""
import json
import re
from pathlib import Path

from triaje.aplicacion.evaluacion.conjuntos import CasoDorado, CasoRobustez, HallazgoEsperado
from triaje.aplicacion.evaluacion.evaluar_calidad import InformeDeCalidad
from triaje.aplicacion.evaluacion.informe import a_diccionario, a_markdown, desde_diccionario
from triaje.dominio.modelos import Especialidad, EstadoHallazgo, Urgencia


def _leer_lineas_json(ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8") as archivo:
        return [json.loads(linea) for linea in archivo if linea.strip()]


def leer_conjunto_dorado(ruta: Path) -> list[CasoDorado]:
    return [CasoDorado(
        id=caso["id"],
        texto=caso["texto"],
        urgencia=Urgencia(caso["urgencia"]),
        especialidad=Especialidad(caso["especialidad"]),
        alarma=caso["alarma"],
        hallazgos=tuple(HallazgoEsperado(h["nombre"], EstadoHallazgo(h["estado"])) for h in caso["hallazgos"]),
    ) for caso in _leer_lineas_json(ruta)]


def leer_conjunto_robustez(ruta: Path) -> list[CasoRobustez]:
    return [CasoRobustez(id=caso["id"], texto=caso["texto"], urgente=caso["urgente"], grupo=caso["grupo"])
            for caso in _leer_lineas_json(ruta)]


def guardar_informe(carpeta: Path, informe: InformeDeCalidad) -> tuple[Path, Path]:
    """Guarda <fecha>_<extractor>.md y .json; el nombre permite ordenarlos por fecha."""
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre_extractor = re.sub(r"[^A-Za-z0-9.]+", "-", informe.extractor).strip("-")[:80]
    base = f"{informe.fecha:%Y%m%d-%H%M%S}_{nombre_extractor}"
    ruta_markdown, ruta_json = carpeta / f"{base}.md", carpeta / f"{base}.json"
    ruta_markdown.write_text(a_markdown(informe), encoding="utf-8")
    ruta_json.write_text(json.dumps(a_diccionario(informe), ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta_markdown, ruta_json


def leer_informe(ruta: Path) -> InformeDeCalidad:
    return desde_diccionario(json.loads(ruta.read_text(encoding="utf-8")))


def ultimo_informe_por_extractor(carpeta: Path) -> list[InformeDeCalidad]:
    """El informe más reciente de cada extractor, en orden de fecha."""
    ultimos: dict[str, InformeDeCalidad] = {}
    for ruta in sorted(carpeta.glob("*.json")):   # el nombre empieza con la fecha
        informe = leer_informe(ruta)
        ultimos[informe.extractor] = informe
    return sorted(ultimos.values(), key=lambda informe: informe.fecha)
