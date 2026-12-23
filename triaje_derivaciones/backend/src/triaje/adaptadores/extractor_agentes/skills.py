"""Carga de skills: cada agente tiene una carpeta en triaje/skills/<nombre>/ con

  SKILL.md          ficha del skill (rol, alcance, evaluación) con su versión en el encabezado
  instrucciones.md  el prompt de sistema, con marcadores que se completan al cargar

Los marcadores se completan desde una única fuente de verdad: el catálogo del dominio y la guía
de urgencia del desafío. Así el prompt no puede desincronizarse del vocabulario de las reglas.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from importlib.resources import files

from triaje.dominio.catalogo import SISTEMA_POR_HALLAZGO

CARPETA_DE_SKILLS = files("triaje.skills")
VERSION_EN_FICHA = re.compile(r"^version:\s*(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Skill:
    nombre: str
    version: str
    instrucciones: str

    @property
    def identificador(self) -> str:
        return f"{self.nombre}@{self.version}"


def cargar_skill(nombre: str) -> Skill:
    carpeta = CARPETA_DE_SKILLS / nombre
    ficha = (carpeta / "SKILL.md").read_text(encoding="utf-8")
    version = VERSION_EN_FICHA.search(ficha)
    if version is None:
        raise ValueError(f"El skill '{nombre}' no declara 'version:' en su SKILL.md")

    instrucciones = (carpeta / "instrucciones.md").read_text(encoding="utf-8")
    instrucciones = instrucciones.replace("{{CATALOGO_DE_HALLAZGOS}}", catalogo_como_texto())
    instrucciones = instrucciones.replace("{{GUIA_DE_URGENCIA}}", guia_de_urgencia())
    return Skill(nombre=nombre, version=version.group(1), instrucciones=instrucciones)


def catalogo_como_texto() -> str:
    """Una línea por sistema corporal con sus hallazgos, p. ej. '- cardiovascular: dolor torácico, ...'."""
    hallazgos_por_sistema: dict[str, list[str]] = defaultdict(list)
    for hallazgo, sistema in SISTEMA_POR_HALLAZGO.items():
        hallazgos_por_sistema[sistema.value if sistema else "generales"].append(hallazgo)
    return "\n".join(f"- {sistema}: {', '.join(hallazgos)}" for sistema, hallazgos in hallazgos_por_sistema.items())


def guia_de_urgencia() -> str:
    return (CARPETA_DE_SKILLS / "guia_urgencia.md").read_text(encoding="utf-8").strip()
