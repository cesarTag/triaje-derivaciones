"""Caso de uso: comparar los resultados de una ejecución con las etiquetas disponibles.

La métrica principal es de seguridad, no de exactitud: ninguna Urgente puede quedar como
Preferente o Regular. Una Urgente enviada a Revisión humana no se pierde (una persona la ve).
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from triaje.dominio.modelos import Especialidad, ResultadoDerivacion, Urgencia


@dataclass(frozen=True)
class Etiqueta:
    derivacion_id: str
    especialidad: Especialidad
    urgencia: Urgencia


@dataclass
class ReporteEvaluacion:
    etiquetadas: int = 0
    urgentes_reales: int = 0
    urgentes_detectadas: int = 0
    urgentes_en_revision: int = 0
    urgentes_perdidas: list[str] = field(default_factory=list)
    urgentes_como_regular: list[str] = field(default_factory=list)
    revision_en_etiquetadas: int = 0
    aciertos_urgencia_sin_revision: int = 0
    aciertos_especialidad: int = 0
    revision_en_lote: int = 0
    total_lote: int = 0
    grupos_mismo_texto_clinico: int = 0
    grupos_consistentes: int = 0
    matriz_urgencia: Counter = field(default_factory=Counter)
    errores: list[str] = field(default_factory=list)


def evaluar(resultados: list[ResultadoDerivacion], etiquetas: list[Etiqueta]) -> ReporteEvaluacion:
    reporte = ReporteEvaluacion(total_lote=len(resultados))
    por_id = {resultado.derivacion_id: resultado for resultado in resultados}
    reporte.revision_en_lote = sum(r.decision.urgencia == Urgencia.REVISION_HUMANA for r in resultados)

    for etiqueta in etiquetas:
        resultado = por_id.get(etiqueta.derivacion_id)
        if resultado is None:
            continue
        reporte.etiquetadas += 1
        predicha = resultado.decision.urgencia
        reporte.matriz_urgencia[(etiqueta.urgencia, predicha)] += 1

        if predicha == Urgencia.REVISION_HUMANA:
            reporte.revision_en_etiquetadas += 1
        elif predicha == etiqueta.urgencia:
            reporte.aciertos_urgencia_sin_revision += 1
        else:
            reporte.errores.append(f"{etiqueta.derivacion_id}: real {etiqueta.urgencia}, predicha {predicha} "
                                   f"({resultado.decision.motivo})")

        if resultado.decision.especialidad == etiqueta.especialidad:
            reporte.aciertos_especialidad += 1
        else:
            reporte.errores.append(f"{etiqueta.derivacion_id}: especialidad real {etiqueta.especialidad}, "
                                   f"predicha {resultado.decision.especialidad}")

        if etiqueta.urgencia == Urgencia.URGENTE:
            reporte.urgentes_reales += 1
            if predicha == Urgencia.URGENTE:
                reporte.urgentes_detectadas += 1
            elif predicha == Urgencia.REVISION_HUMANA:
                reporte.urgentes_en_revision += 1
            else:
                reporte.urgentes_perdidas.append(etiqueta.derivacion_id)
                if predicha == Urgencia.REGULAR:
                    reporte.urgentes_como_regular.append(etiqueta.derivacion_id)

    _medir_consistencia(resultados, reporte)
    return reporte


def _medir_consistencia(resultados: list[ResultadoDerivacion], reporte: ReporteEvaluacion) -> None:
    """Derivaciones con el mismo texto clínico (distinto relleno o datos personales) deben
    recibir la misma urgencia y especialidad."""
    salidas_por_texto = defaultdict(list)
    for resultado in resultados:
        salidas_por_texto[resultado.texto_clinico].append(
            (resultado.decision.urgencia, resultado.decision.especialidad))
    grupos = [salidas for salidas in salidas_por_texto.values() if len(salidas) > 1]
    reporte.grupos_mismo_texto_clinico = len(grupos)
    reporte.grupos_consistentes = sum(len(set(salidas)) == 1 for salidas in grupos)


def formatear_reporte(reporte: ReporteEvaluacion) -> str:
    n = reporte.etiquetadas
    sin_revision = n - reporte.revision_en_etiquetadas
    lineas = [
        "== Seguridad (lo más importante) ==",
        f"Urgentes detectadas como Urgente:        {reporte.urgentes_detectadas} de {reporte.urgentes_reales}",
        f"Urgentes enviadas a Revisión humana:     {reporte.urgentes_en_revision} de {reporte.urgentes_reales}",
        f"Urgentes perdidas (Preferente/Regular):  {len(reporte.urgentes_perdidas)} {reporte.urgentes_perdidas or ''}",
        f"  de ellas como Regular (error más grave): {len(reporte.urgentes_como_regular)}",
        "",
        "== Exactitud en las etiquetadas ==",
        f"Urgencia correcta (sin contar revisión): {reporte.aciertos_urgencia_sin_revision} de {sin_revision}",
        f"Enviadas a Revisión humana:              {reporte.revision_en_etiquetadas} de {n}",
        f"Especialidad correcta:                   {reporte.aciertos_especialidad} de {n}",
        "",
        "== Lote completo ==",
        f"Enviadas a Revisión humana:              {reporte.revision_en_lote} de {reporte.total_lote}",
        f"Mismo texto clínico, misma salida:       {reporte.grupos_consistentes} de "
        f"{reporte.grupos_mismo_texto_clinico} grupos",
        "",
        "== Matriz de urgencia (real -> predicha) ==",
    ]
    for (real, predicha), cantidad in sorted(reporte.matriz_urgencia.items()):
        lineas.append(f"  {real:<11} -> {predicha:<16} {cantidad}")
    if reporte.errores:
        lineas += ["", "== Diferencias con las etiquetas =="] + [f"  {error}" for error in reporte.errores]
    return "\n".join(lineas)
