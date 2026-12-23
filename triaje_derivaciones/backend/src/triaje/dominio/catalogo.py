"""Catálogo de hallazgos clínicos: nombre canónico y sistema corporal.

Cualquier extractor (léxico o LLM) debe usar estos nombres, para que las reglas de la guía
no dependan de cómo se escribió el texto. Un hallazgo sin sistema (fiebre, mareos) aporta a
la urgencia, pero no a la especialidad.
"""
from triaje.dominio.modelos import Especialidad, SistemaCorporal

SISTEMA_POR_HALLAZGO: dict[str, SistemaCorporal | None] = {
    # cardiovascular
    "dolor torácico opresivo": SistemaCorporal.CARDIOVASCULAR,
    "dolor torácico": SistemaCorporal.CARDIOVASCULAR,
    "falta de aire": SistemaCorporal.CARDIOVASCULAR,
    "palpitaciones": SistemaCorporal.CARDIOVASCULAR,
    "desmayo": SistemaCorporal.CARDIOVASCULAR,
    "soplo cardíaco": SistemaCorporal.CARDIOVASCULAR,
    "hipertensión": SistemaCorporal.CARDIOVASCULAR,
    "infarto": SistemaCorporal.CARDIOVASCULAR,
    "extrasístoles": SistemaCorporal.CARDIOVASCULAR,
    # digestivo
    "vómitos con sangre": SistemaCorporal.DIGESTIVO,
    "deposiciones negras": SistemaCorporal.DIGESTIVO,
    "vómitos": SistemaCorporal.DIGESTIVO,
    "dolor abdominal": SistemaCorporal.DIGESTIVO,
    "dificultad para tragar": SistemaCorporal.DIGESTIVO,
    "reflujo": SistemaCorporal.DIGESTIVO,
    "colon irritable": SistemaCorporal.DIGESTIVO,
    "colonoscopía": SistemaCorporal.DIGESTIVO,
    # piel
    "lesiones en mucosas": SistemaCorporal.PIEL,
    "verrugas": SistemaCorporal.PIEL,
    "acné": SistemaCorporal.PIEL,
    "lunar": SistemaCorporal.PIEL,
    "psoriasis": SistemaCorporal.PIEL,
    "dermatitis": SistemaCorporal.PIEL,
    "erupción": SistemaCorporal.PIEL,
    "ampollas": SistemaCorporal.PIEL,
    # musculoesquelético y columna
    "fractura expuesta": SistemaCorporal.MUSCULOESQUELETICO,
    "fractura": SistemaCorporal.MUSCULOESQUELETICO,
    "deformidad": SistemaCorporal.MUSCULOESQUELETICO,
    "esguince": SistemaCorporal.MUSCULOESQUELETICO,
    "lesión de menisco": SistemaCorporal.MUSCULOESQUELETICO,
    "bloqueo articular": SistemaCorporal.MUSCULOESQUELETICO,
    "cirugía de rodilla": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor de rodilla": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor de hombro": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor lumbar": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor irradiado a la pierna": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor de talón": SistemaCorporal.MUSCULOESQUELETICO,
    "dolor de codo": SistemaCorporal.MUSCULOESQUELETICO,
    "pérdida de fuerza": SistemaCorporal.MUSCULOESQUELETICO,
    "incontinencia": SistemaCorporal.MUSCULOESQUELETICO,
    # salud mental
    "ideación suicida con plan": SistemaCorporal.SALUD_MENTAL,
    "ideación suicida": SistemaCorporal.SALUD_MENTAL,
    "ideas de hacerse daño": SistemaCorporal.SALUD_MENTAL,
    "ánimo bajo": SistemaCorporal.SALUD_MENTAL,
    "insomnio": SistemaCorporal.SALUD_MENTAL,
    "crisis de angustia": SistemaCorporal.SALUD_MENTAL,
    "temor a salir": SistemaCorporal.SALUD_MENTAL,
    "estrés": SistemaCorporal.SALUD_MENTAL,
    "depresión": SistemaCorporal.SALUD_MENTAL,
    # otras especialidades
    "zumbido de oído": SistemaCorporal.OTRO,
    "pérdida de audición": SistemaCorporal.OTRO,
    "miopía": SistemaCorporal.OTRO,
    "rinitis": SistemaCorporal.OTRO,
    "bocio": SistemaCorporal.OTRO,
    "colesterol elevado": SistemaCorporal.OTRO,
    # generales: sin sistema corporal propio
    "fiebre": None,
    "sudoración": None,
    "náuseas": None,
    "mareos": None,
    "hemoglobina baja": None,
    "baja de peso": None,
    "sangrado": None,
    "dolor": None,
    "síntomas": None,
}

ESPECIALIDAD_POR_SISTEMA: dict[SistemaCorporal, Especialidad] = {
    SistemaCorporal.CARDIOVASCULAR: Especialidad.CARDIOLOGIA,
    SistemaCorporal.DIGESTIVO: Especialidad.GASTROENTEROLOGIA,
    SistemaCorporal.PIEL: Especialidad.DERMATOLOGIA,
    SistemaCorporal.MUSCULOESQUELETICO: Especialidad.TRAUMATOLOGIA,
    SistemaCorporal.SALUD_MENTAL: Especialidad.SALUD_MENTAL,
    SistemaCorporal.OTRO: Especialidad.OTRA,
}

# Cómo se nombran en el texto las especialidades de la lista cerrada (sin tildes, minúsculas).
# Cualquier otra especialidad mencionada ("inmunología") corresponde a "Otra".
ESPECIALIDAD_POR_NOMBRE_EN_TEXTO: dict[str, Especialidad] = {
    "cardiologia": Especialidad.CARDIOLOGIA,
    "traumatologia": Especialidad.TRAUMATOLOGIA,
    "dermatologia": Especialidad.DERMATOLOGIA,
    "gastroenterologia": Especialidad.GASTROENTEROLOGIA,
    "salud mental": Especialidad.SALUD_MENTAL,
    "psiquiatria": Especialidad.SALUD_MENTAL,
}


def sistema_de(nombre_hallazgo: str) -> SistemaCorporal | None:
    """Sistema corporal de un hallazgo; los que no están en el catálogo no aportan sistema."""
    return SISTEMA_POR_HALLAZGO.get(nombre_hallazgo)
