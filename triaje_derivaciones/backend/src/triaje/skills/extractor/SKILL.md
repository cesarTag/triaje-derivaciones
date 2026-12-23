---
nombre: extractor
version: 2.1.0
descripcion: Extrae los hallazgos clínicos de una derivación, con su estado y una cita literal.
---
# Skill: extractor

**Rol.** Leer el texto clínico (ya anonimizado) y describir qué dice: con el vocabulario del
catálogo de hallazgos y, aparte, lo que el catálogo no nombra. Además lee el texto con las
definiciones generales de la guía; el dominio combina esa lectura con sus reglas fijas.

**Entrada.** El texto clínico entre `<texto>` y `</texto>`. Si es un reintento, también las
objeciones a la extracción anterior.

**Salida.** `RespuestaExtractor` (ver `adaptadores/extractor_agentes/respuestas.py`):
hallazgos con nombre del catálogo, estado (afirmado, negado, antecedente) y cita literal;
hallazgos fuera del catálogo con su sistema corporal; agudeza, intensidad, evolución, impacto
funcional, tipo de consulta y especialidad mencionada; y la lectura de la guía (Urgente,
Preferente o Regular) con su razón y su cita.

**Qué no hace.** No diagnostica ni inventa nada que no pueda citar literalmente.

**Historial.** 2.1.0: "hace X tiempo" no vuelve antecedente a un síntoma presente; registra
también lo negado y lo que acompaña a otro hallazgo; la especialidad mencionada debe estar
literalmente en el texto. 2.0.0: registra lo que está fuera del catálogo y lee el texto con las definiciones
generales de la guía (sus ejemplos no son una lista cerrada).

**Cómo se evalúa.** Las citas deben aparecer literalmente en el texto (se valida en código) y
el estado de cada hallazgo se compara con el conjunto dorado. Todo cambio en `instrucciones.md`
debe subir la versión de este archivo.
