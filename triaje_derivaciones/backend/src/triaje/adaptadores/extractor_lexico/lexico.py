"""Patrones que reconocen cada hallazgo del catálogo en texto normalizado (minúsculas, sin tildes).

El orden importa: los patrones específicos van antes que los generales ("dolor torácico
opresivo" antes que "dolor torácico", y este antes que "dolor"). Un tramo de texto ya
reconocido no se vuelve a contar con un patrón más general.
"""
import re
from dataclasses import dataclass

PATRONES_DE_HALLAZGOS: list[tuple[str, str]] = [
    # cardiovascular
    ("dolor torácico opresivo", r"dolor (?:toracico|de pecho|precordial) opresivo|opresion (?:en el|de) pecho"),
    ("dolor torácico", r"dolor (?:toracico|de pecho|precordial|retroesternal)"),
    ("falta de aire", r"falta de aire|disnea|ahogo"),
    ("palpitaciones", r"palpitacion\w*|taquicardia"),
    ("desmayo", r"desmay\w*|sincope|perdida (?:de la |del )?(?:conciencia|conocimiento)"),
    ("soplo cardíaco", r"soplo\w*(?: cardiaco)?"),
    ("hipertensión", r"hipertension|presion (?:arterial )?alta"),
    ("infarto", r"infarto"),
    ("extrasístoles", r"extrasistole\w*"),
    # digestivo
    ("vómitos con sangre", r"vomit\w* (?:con )?sangre|hematemesis"),
    ("deposiciones negras", r"deposiciones (?:negras|color negro)|heces negras|melena"),
    ("vómitos", r"vomit\w*"),
    ("dolor abdominal", r"dolor abdominal"),
    ("dificultad para tragar", r"dificultad (?:\w+ ){0,2}para tragar|disfagia"),
    ("reflujo", r"reflujo"),
    ("colon irritable", r"colon irritable"),
    ("colonoscopía", r"colonoscop\w*"),
    # piel (las lesiones en mucosas antes que las ampollas sueltas)
    ("lesiones en mucosas", r"(?:ampolla|llaga|lesion|ulcera)\w* en (?:la |los |las )?(?:boca|mucosas?|genitales|ojos)"
                            r"|compromiso de mucosas?"),
    ("verrugas", r"verruga\w*"),
    ("acné", r"\bacne\b"),
    ("lunar", r"\blunar\w*"),
    ("psoriasis", r"psoriasis"),
    ("dermatitis", r"dermatitis"),
    ("erupción", r"erupcion\w*|exantema|rash"),
    ("ampollas", r"ampolla\w*"),
    # musculoesquelético y columna
    ("fractura expuesta", r"fractura\w* expuest\w*|hueso expuesto|fragmento oseo visible"),
    ("fractura", r"fractura\w*"),
    ("deformidad", r"deformidad"),
    ("esguince", r"esguince"),
    ("lesión de menisco", r"menisco"),
    ("bloqueo articular", r"bloqueo"),
    ("cirugía de rodilla", r"posoperatorio de rodilla"),
    ("dolor de rodilla", r"dolor de rodilla"),
    ("dolor de hombro", r"dolor de hombro"),
    ("dolor lumbar", r"dolor lumbar|lumbago"),
    ("dolor irradiado a la pierna", r"irradiacion a la pierna"),
    ("dolor de talón", r"dolor de talon"),
    ("dolor de codo", r"(?:molestia|dolor) (?:leve )?de codo"),
    ("pérdida de fuerza", r"perdida de fuerza|debilidad"),
    ("incontinencia", r"controlar la orina|incontinencia|esfinter\w*"),
    # salud mental (la ideación con plan antes que la ideación sola)
    ("ideación suicida con plan", r"(?:quitarse la vida|suicid\w*)[^.;]{0,40}\bplan\w*\b"
                                  r"|\bplan\w*\b[^.;]{0,40}(?:quitarse la vida|suicid\w*)"),
    ("ideación suicida", r"quitarse la vida|suicid\w*"),
    ("ideas de hacerse daño", r"hacerse dano"),
    ("ánimo bajo", r"animo bajo|tristeza"),
    ("insomnio", r"poco sueno|insomnio"),
    ("crisis de angustia", r"angustia|panico"),
    ("temor a salir", r"temor a salir"),
    ("estrés", r"estres"),
    ("depresión", r"depresion"),
    # otras especialidades
    ("zumbido de oído", r"zumbido|tinnitus"),
    ("pérdida de audición", r"perdida (?:\w+ )?de (?:la )?audicion|hipoacusia"),
    ("miopía", r"miopia|control de la vista"),
    ("rinitis", r"rinitis"),
    ("bocio", r"bocio|tiroid\w*"),
    ("colesterol elevado", r"colesterol"),
    # generales
    ("fiebre", r"fiebre"),
    ("sudoración", r"sudor\w*"),
    ("náuseas", r"nausea\w*"),
    ("mareos", r"mareo\w*"),
    ("hemoglobina baja", r"hemoglobina baja|anemia"),
    ("baja de peso", r"baja de peso|perdida de peso"),
    ("sangrado", r"sangr\w*|hemorragia\w*"),
    ("dolor", r"\bdolor\w*"),
    ("síntomas", r"\bsintomas\b"),
]

_PATRONES_COMPILADOS = [(nombre, re.compile(patron)) for nombre, patron in PATRONES_DE_HALLAZGOS]


@dataclass(frozen=True)
class Mencion:
    nombre: str
    inicio: int
    fin: int


def buscar_menciones(texto_normalizado: str) -> list[Mencion]:
    """Menciones de hallazgos, ordenadas por posición y sin tramos superpuestos."""
    menciones: list[Mencion] = []
    for nombre, patron in _PATRONES_COMPILADOS:
        for coincidencia in patron.finditer(texto_normalizado):
            inicio, fin = coincidencia.span()
            se_superpone = any(inicio < otra.fin and otra.inicio < fin for otra in menciones)
            if not se_superpone:
                menciones.append(Mencion(nombre, inicio, fin))
    return sorted(menciones, key=lambda mencion: mencion.inicio)
