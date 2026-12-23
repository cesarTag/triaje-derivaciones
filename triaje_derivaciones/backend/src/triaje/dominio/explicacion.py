"""Explicación breve para el formato de salida: hasta 30 palabras y al menos un dato del texto."""
from triaje.dominio.modelos import MAXIMO_PALABRAS_EXPLICACION, Decision
from triaje.dominio.texto import contar_palabras


def redactar_explicacion(decision: Decision, texto_clinico: str) -> str:
    """Formato: "<motivo>: «<cita>»". La cita sale del texto ya anonimizado, así que no puede
    contener datos personales. Si no hay evidencia específica, se cita el texto clínico."""
    motivo = decision.motivo[0].upper() + decision.motivo[1:]
    cita = decision.evidencia or texto_clinico
    palabras_disponibles = MAXIMO_PALABRAS_EXPLICACION - contar_palabras(motivo)

    if palabras_disponibles < 3:   # el motivo solo ya ocupa casi todo: se acorta el motivo
        motivo = " ".join(motivo.split()[: MAXIMO_PALABRAS_EXPLICACION - 6])
        palabras_disponibles = MAXIMO_PALABRAS_EXPLICACION - contar_palabras(motivo)

    palabras_cita = cita.strip().rstrip(".").split()
    if len(palabras_cita) > palabras_disponibles:
        cita = " ".join(palabras_cita[:palabras_disponibles]) + "…"
    else:
        cita = " ".join(palabras_cita)
    return f"{motivo}: «{cita}»"
