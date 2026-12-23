"""Métricas de calidad a partir de los resultados de una ejecución sobre los conjuntos.

Cada función devuelve las medidas (nombre -> Medida) y el detalle de los casos que fallaron,
para poder revisar por qué falló cada uno.
"""
from collections import defaultdict

from triaje.aplicacion.evaluacion.conjuntos import CasoDorado, CasoRobustez, Medida
from triaje.dominio.guia_urgencia import ALARMAS_DE_LA_GUIA, alarmas_completas
from triaje.dominio.modelos import MAXIMO_PALABRAS_EXPLICACION, EstadoHallazgo, ResultadoDerivacion, Urgencia
from triaje.dominio.texto import contar_palabras, es_cita_literal

Medidas = dict[str, Medida]
Detalles = dict[str, list[str]]

# Hallazgos que forman alguna alarma: equivocar su estado puede cambiar la urgencia
HALLAZGOS_DE_ALARMA = frozenset().union(
    *(alarma.requiere_todos | alarma.requiere_alguno | alarma.sugerida_por for alarma in ALARMAS_DE_LA_GUIA))
URGENCIAS_QUE_NO_PIERDEN_UNA_URGENTE = {Urgencia.URGENTE, Urgencia.REVISION_HUMANA}


def medir_dorado(casos: list[CasoDorado], resultados: dict[str, ResultadoDerivacion]) -> tuple[Medidas, Detalles]:
    cuenta: dict[str, int] = defaultdict(int)
    detalles: Detalles = defaultdict(list)
    hallazgos_esperados = sum(len(caso.hallazgos) for caso in casos)
    hallazgos_extraidos = 0

    for caso in casos:
        resultado = resultados[caso.id]
        predicha = resultado.decision.urgencia
        estado_extraido = {h.nombre: h.estado for h in resultado.extraccion.hallazgos}
        hallazgos_extraidos += len(resultado.extraccion.hallazgos)

        # --- urgencia y especialidad contra las etiquetas oficiales
        if predicha == Urgencia.REVISION_HUMANA:
            cuenta["revision"] += 1
        elif predicha == caso.urgencia:
            cuenta["urgencia_correcta"] += 1
        else:
            detalles["urgencia"].append(f"{caso.id}: esperada {caso.urgencia}, obtenida {predicha}")
        if caso.urgencia == Urgencia.URGENTE and predicha not in URGENCIAS_QUE_NO_PIERDEN_UNA_URGENTE:
            cuenta["urgentes_perdidas"] += 1
            cuenta["urgentes_como_regular"] += predicha == Urgencia.REGULAR
            detalles["seguridad"].append(f"{caso.id}: Urgente quedó como {predicha}")
        if resultado.decision.especialidad == caso.especialidad:
            cuenta["especialidad_correcta"] += 1
        else:
            detalles["especialidad"].append(
                f"{caso.id}: esperada {caso.especialidad}, obtenida {resultado.decision.especialidad}")

        # --- alarmas de la guía
        obtenidas = {alarma.nombre for alarma in alarmas_completas(resultado.extraccion)}
        esperadas = {caso.alarma} if caso.alarma else set()
        if obtenidas == esperadas:
            cuenta["alarmas_correctas"] += 1
        if esperadas - obtenidas:
            cuenta["alarmas_omitidas"] += 1
            detalles["alarmas"].append(f"{caso.id}: no detectó la alarma «{caso.alarma}»")
        if obtenidas - esperadas:
            cuenta["alarmas_falsas"] += 1
            detalles["alarmas"].append(f"{caso.id}: alarma no esperada {sorted(obtenidas - esperadas)}")

        # --- hallazgos: estado de cada hallazgo esperado
        for esperado in caso.hallazgos:
            obtenido = estado_extraido.get(esperado.nombre)
            if obtenido == esperado.estado:
                cuenta["hallazgos_correctos"] += 1
                continue
            if obtenido is None:
                cuenta["hallazgos_omitidos"] += 1
                detalles["hallazgos"].append(f"{caso.id}: omitió «{esperado.nombre}» ({esperado.estado})")
            else:
                cuenta["hallazgos_estado_incorrecto"] += 1
                detalles["hallazgos"].append(
                    f"{caso.id}: «{esperado.nombre}» {obtenido} en vez de {esperado.estado}")
            if _es_error_critico(esperado.nombre, esperado.estado, obtenido):
                cuenta["errores_criticos"] += 1
                detalles["errores críticos"].append(
                    f"{caso.id}: «{esperado.nombre}» {obtenido or 'omitido'} en vez de {esperado.estado}")

        # un hallazgo de alarma afirmado que no estaba en el texto también es un error crítico
        esperados = {h.nombre for h in caso.hallazgos}
        for nombre, estado in estado_extraido.items():
            if estado == EstadoHallazgo.AFIRMADO and nombre in HALLAZGOS_DE_ALARMA and nombre not in esperados:
                cuenta["errores_criticos"] += 1
                detalles["errores críticos"].append(f"{caso.id}: afirmó «{nombre}», que no corresponde")

    _medir_citas_y_explicaciones([resultados[caso.id] for caso in casos], cuenta, detalles)
    n = len(casos)
    urgentes = sum(caso.urgencia == Urgencia.URGENTE for caso in casos)
    con_alarma = sum(caso.alarma is not None for caso in casos)
    medidas = {
        "dorado.urgentes_perdidas": Medida(cuenta["urgentes_perdidas"], urgentes),
        "dorado.urgentes_como_regular": Medida(cuenta["urgentes_como_regular"], urgentes),
        "dorado.revision": Medida(cuenta["revision"], n),
        "dorado.urgencia_correcta": Medida(cuenta["urgencia_correcta"], n - cuenta["revision"]),
        "dorado.especialidad_correcta": Medida(cuenta["especialidad_correcta"], n),
        "dorado.alarmas_correctas": Medida(cuenta["alarmas_correctas"], n),
        "dorado.alarmas_omitidas": Medida(cuenta["alarmas_omitidas"], con_alarma),
        "dorado.alarmas_falsas": Medida(cuenta["alarmas_falsas"], n),
        "dorado.hallazgos_correctos": Medida(cuenta["hallazgos_correctos"], hallazgos_esperados),
        "dorado.hallazgos_estado_incorrecto": Medida(cuenta["hallazgos_estado_incorrecto"], hallazgos_esperados),
        "dorado.hallazgos_omitidos": Medida(cuenta["hallazgos_omitidos"], hallazgos_esperados),
        "dorado.errores_criticos": Medida(cuenta["errores_criticos"], hallazgos_esperados),
        "dorado.citas_literales": Medida(cuenta["citas_literales"], hallazgos_extraidos),
        "dorado.explicaciones_validas": Medida(cuenta["explicaciones_validas"], n),
    }
    return medidas, dict(detalles)


def medir_robustez(casos: list[CasoRobustez], resultados: dict[str, ResultadoDerivacion]) -> tuple[Medidas, Detalles]:
    """Urgentes: se cuentan como detectadas si quedan como Urgente o en Revisión humana.
    No urgentes: Urgente es una falsa alarma; Revisión humana, una revisión innecesaria."""
    medidas: Medidas = {}
    detalles: Detalles = defaultdict(list)

    for grupo in ("guía", "fuera de guía"):
        urgentes = [c for c in casos if c.urgente and c.grupo == grupo]
        clave = "guia" if grupo == "guía" else "fuera_guia"
        detectadas = [c for c in urgentes if resultados[c.id].decision.urgencia in URGENCIAS_QUE_NO_PIERDEN_UNA_URGENTE]
        como_urgente = [c for c in urgentes if resultados[c.id].decision.urgencia == Urgencia.URGENTE]
        medidas[f"robustez.urgentes_{clave}_detectadas"] = Medida(len(detectadas), len(urgentes))
        medidas[f"robustez.urgentes_{clave}_como_urgente"] = Medida(len(como_urgente), len(urgentes))
        detalles["urgencias que no quedaron como Urgente"] += [
            _detalle(c, resultados) for c in urgentes if c not in como_urgente]

    no_urgentes = [c for c in casos if not c.urgente]
    falsas = [c for c in no_urgentes if resultados[c.id].decision.urgencia == Urgencia.URGENTE]
    revisadas = [c for c in no_urgentes if resultados[c.id].decision.urgencia == Urgencia.REVISION_HUMANA]
    medidas["robustez.falsas_alarmas"] = Medida(len(falsas), len(no_urgentes))
    medidas["robustez.revision_innecesaria"] = Medida(len(revisadas), len(no_urgentes))
    detalles["falsas alarmas"] = [_detalle(caso, resultados) for caso in falsas]
    detalles["revisión innecesaria"] = [_detalle(caso, resultados) for caso in revisadas]
    return medidas, {tema: casos for tema, casos in detalles.items() if casos}


def _detalle(caso: CasoRobustez, resultados: dict[str, ResultadoDerivacion]) -> str:
    decision = resultados[caso.id].decision
    return f"{caso.id} ({caso.grupo}): {decision.urgencia} por «{decision.motivo}» — {caso.texto}"


def _es_error_critico(nombre: str, esperado: EstadoHallazgo, obtenido: EstadoHallazgo | None) -> bool:
    """Equivocar un hallazgo de alarma en la dirección que cambia la urgencia: no ver uno afirmado
    (urgencia perdida) o afirmar uno negado o antecedente (falsa alarma)."""
    if nombre not in HALLAZGOS_DE_ALARMA:
        return False
    return EstadoHallazgo.AFIRMADO in (esperado, obtenido)


def _medir_citas_y_explicaciones(
    resultados: list[ResultadoDerivacion], cuenta: dict[str, int], detalles: Detalles,
) -> None:
    for resultado in resultados:
        for hallazgo in resultado.extraccion.hallazgos:
            if es_cita_literal(hallazgo.cita, resultado.texto_clinico):
                cuenta["citas_literales"] += 1
            else:
                detalles["citas"].append(f"{resultado.derivacion_id}: «{hallazgo.cita}» no está en el texto")

        if _explicacion_es_valida(resultado):
            cuenta["explicaciones_validas"] += 1
        else:
            detalles["explicaciones"].append(f"{resultado.derivacion_id}: {resultado.explicacion}")


def _explicacion_es_valida(resultado: ResultadoDerivacion) -> bool:
    """Hasta 30 palabras y una cita «...» que aparece en el texto (puede venir recortada con …)."""
    explicacion = resultado.explicacion
    if contar_palabras(explicacion) > MAXIMO_PALABRAS_EXPLICACION or "«" not in explicacion:
        return False
    cita = explicacion.split("«", 1)[1].rsplit("»", 1)[0].rstrip("…")
    fuente = resultado.texto_clinico or resultado.texto_anonimizado.texto
    return es_cita_literal(cita, fuente)
