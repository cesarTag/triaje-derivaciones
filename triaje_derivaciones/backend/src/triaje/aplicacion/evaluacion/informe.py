"""Presentación del informe de calidad: Markdown para leer, JSON para guardar y comparar."""
from datetime import datetime
from typing import Any

from triaje.aplicacion.evaluacion.conjuntos import Medida
from triaje.aplicacion.evaluacion.evaluar_calidad import InformeDeCalidad

DESCRIPCION_DE_MEDIDAS = {
    "dorado.urgentes_perdidas": "Urgentes que quedan como Preferente o Regular",
    "dorado.urgentes_como_regular": "Urgentes que quedan como Regular",
    "dorado.revision": "Enviadas a Revisión humana",
    "dorado.urgencia_correcta": "Urgencia correcta (sin contar revisión)",
    "dorado.especialidad_correcta": "Especialidad correcta",
    "dorado.alarmas_correctas": "Alarmas de la guía exactas",
    "dorado.alarmas_omitidas": "Alarmas omitidas",
    "dorado.alarmas_falsas": "Alarmas que no correspondían",
    "dorado.hallazgos_correctos": "Hallazgos con el estado correcto",
    "dorado.hallazgos_estado_incorrecto": "Hallazgos con el estado equivocado",
    "dorado.hallazgos_omitidos": "Hallazgos omitidos",
    "dorado.errores_criticos": "Errores críticos en hallazgos de alarma",
    "dorado.citas_literales": "Citas literales",
    "dorado.explicaciones_validas": "Explicaciones válidas",
    "robustez.urgentes_guia_detectadas": "Urgencias de la guía no perdidas (Urgente o revisión)",
    "robustez.urgentes_guia_como_urgente": "Urgencias de la guía clasificadas Urgente",
    "robustez.urgentes_fuera_guia_detectadas": "Urgencias fuera de la guía no perdidas",
    "robustez.urgentes_fuera_guia_como_urgente": "Urgencias fuera de la guía clasificadas Urgente",
    "robustez.falsas_alarmas": "No urgentes clasificadas Urgente",
    "robustez.revision_innecesaria": "No urgentes enviadas a revisión",
    "verificador.errores_detectados": "Errores sembrados detectados por el verificador",
    "verificador.objeciones_falsas": "Extracciones correctas objetadas por el verificador",
}
# Sin cantidades fijas en los títulos: cada medida ya dice "x de N"
SECCIONES = {"dorado": "Conjunto dorado (derivaciones etiquetadas)", "robustez": "Conjunto de robustez",
             "verificador": "Verificador (errores sembrados)"}


def a_markdown(informe: InformeDeCalidad) -> str:
    estado = "✅ APROBADO" if informe.aprobado else "❌ NO APROBADO"
    lineas = [f"# Evaluación de calidad — {estado}", "",
              f"- Extractor: `{informe.extractor}`", f"- Fecha: {informe.fecha:%Y-%m-%d %H:%M} UTC", "",
              "## Criterios de aprobación", "", "| | Criterio | Umbral | Resultado |", "|---|---|---|---|"]
    for resultado in informe.criterios:
        icono = {True: "✅", False: "❌", None: "—"}[resultado.cumple]
        valor = str(resultado.medida) if resultado.medida else "no medido"
        criterio = resultado.criterio
        lineas.append(f"| {icono} | {criterio.descripcion} | {criterio.umbral_legible()} | {valor} |")

    for prefijo, titulo in SECCIONES.items():
        medidas = {nombre: medida for nombre, medida in informe.medidas.items() if nombre.startswith(prefijo + ".")}
        if not medidas:
            continue
        lineas += ["", f"## {titulo}", "", "| Medida | Resultado |", "|---|---|"]
        lineas += [f"| {DESCRIPCION_DE_MEDIDAS.get(nombre, nombre)} | {medida} |" for nombre, medida in medidas.items()]

    if informe.detalles:
        lineas += ["", "## Detalle de los casos con problemas"]
        for tema, casos in informe.detalles.items():
            lineas += ["", f"### {tema.capitalize()} ({len(casos)})", ""]
            lineas += [f"- {caso}" for caso in casos]
    return "\n".join(lineas) + "\n"


def a_diccionario(informe: InformeDeCalidad) -> dict[str, Any]:
    return {
        "extractor": informe.extractor,
        "fecha": informe.fecha.isoformat(),
        "aprobado": informe.aprobado,
        "medidas": {nombre: {"cantidad": m.cantidad, "total": m.total} for nombre, m in informe.medidas.items()},
        "detalles": informe.detalles,
    }


def desde_diccionario(datos: dict[str, Any]) -> InformeDeCalidad:
    return InformeDeCalidad(
        extractor=datos["extractor"],
        fecha=datetime.fromisoformat(datos["fecha"]),
        medidas={nombre: Medida(**valor) for nombre, valor in datos["medidas"].items()},
        detalles=datos.get("detalles", {}),
    )


def tabla_comparativa(informes: list[InformeDeCalidad]) -> str:
    """Una columna por informe, una fila por medida: para comparar modelos o versiones de prompt."""
    encabezado = "| Medida | " + " | ".join(f"`{i.extractor}` ({i.fecha:%m-%d %H:%M})" for i in informes) + " |"
    lineas = [encabezado, "|---|" + "---|" * len(informes)]
    lineas.append("| **Aprobado** | " + " | ".join("✅" if i.aprobado else "❌" for i in informes) + " |")
    nombres = [n for n in DESCRIPCION_DE_MEDIDAS if any(n in i.medidas for i in informes)]
    for nombre in nombres:
        valores = [str(i.medidas[nombre]) if nombre in i.medidas else "—" for i in informes]
        lineas.append(f"| {DESCRIPCION_DE_MEDIDAS[nombre]} | " + " | ".join(valores) + " |")
    return "\n".join(lineas) + "\n"
