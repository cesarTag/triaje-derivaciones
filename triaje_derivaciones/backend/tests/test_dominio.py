"""Reglas de la guía, decisión y explicación, probadas sin ningún adaptador."""
from triaje.dominio.decision import decidir
from triaje.dominio.explicacion import redactar_explicacion
from triaje.dominio.modelos import (
    MAXIMO_PALABRAS_EXPLICACION,
    Especialidad,
    EstadoHallazgo,
    Evolucion,
    ExtraccionClinica,
    Hallazgo,
    HallazgoFueraDeCatalogo,
    Inferencia,
    SistemaCorporal,
    TipoConsulta,
    Urgencia,
)


def extraccion_con(*hallazgos: tuple[str, EstadoHallazgo], **dimensiones) -> ExtraccionClinica:
    return ExtraccionClinica(
        hallazgos=tuple(Hallazgo(nombre=nombre, estado=estado, cita=f"cita de {nombre}")
                        for nombre, estado in hallazgos),
        **dimensiones,
    )


AFIRMADO, NEGADO, ANTECEDENTE = EstadoHallazgo.AFIRMADO, EstadoHallazgo.NEGADO, EstadoHallazgo.ANTECEDENTE


def inferencia(urgencia: Urgencia, fuente: str = "extractor", cita: str = "con pensamientos suicidas") -> Inferencia:
    return Inferencia(fuente=fuente, urgencia=urgencia, razon="ideación suicida activa", cita=cita)


def test_una_alarma_completa_es_urgente():
    decision = decidir(extraccion_con(("desmayo", AFIRMADO), ("palpitaciones", AFIRMADO)))
    assert decision.urgencia == Urgencia.URGENTE
    assert "desmayo con palpitaciones" in decision.motivo
    assert decision.especialidad == Especialidad.CARDIOLOGIA


def test_un_hallazgo_de_alarma_negado_no_cuenta():
    decision = decidir(extraccion_con(("vómitos con sangre", NEGADO), ("reflujo", AFIRMADO)))
    assert decision.urgencia == Urgencia.REGULAR


def test_un_antecedente_no_activa_la_alarma():
    decision = decidir(extraccion_con(("fractura expuesta", ANTECEDENTE)))
    assert decision.urgencia != Urgencia.URGENTE


def test_una_alarma_incompleta_va_a_revision_humana():
    decision = decidir(extraccion_con(("desmayo", AFIRMADO)))
    assert decision.urgencia == Urgencia.REVISION_HUMANA
    assert "alarma incompleta" in decision.motivo


def test_una_urgencia_inferida_con_cita_es_urgente_aunque_la_alarma_de_la_guia_este_incompleta():
    """El caso "sudor excesivo, temblores, insomnio, con pensamientos suicidas": la alarma de la
    guía pide un plan, pero la definición de Urgente (daño grave en días) se cumple."""
    extraccion = extraccion_con(("ideación suicida", AFIRMADO), ("insomnio", AFIRMADO),
                                inferencias=(inferencia(Urgencia.URGENTE),),
                                dudas=("el verificador mantuvo objeciones: signo grave omitido: temblores",))
    decision = decidir(extraccion)

    assert decision.urgencia == Urgencia.URGENTE   # ni la alarma incompleta ni la duda la bajan
    assert decision.evidencia == "con pensamientos suicidas"
    assert decision.motivo == "Urgente por inferencia (extractor) — ideación suicida activa"
    assert decision.confianza == 0.90               # respaldada por la alarma a medio cumplir
    assert decision.especialidad == Especialidad.SALUD_MENTAL


def test_una_urgencia_que_solo_infiere_un_agente_tiene_menos_confianza():
    decision = decidir(extraccion_con(("dolor torácico", AFIRMADO), inferencias=(inferencia(Urgencia.URGENTE),)))
    assert decision.urgencia == Urgencia.URGENTE and decision.confianza == 0.80

    ambas = (inferencia(Urgencia.URGENTE), inferencia(Urgencia.URGENTE, "lector independiente"))
    decision = decidir(extraccion_con(("dolor torácico", AFIRMADO), inferencias=ambas))
    assert decision.confianza == 0.90 and "extractor y lector independiente" in decision.motivo


def test_en_revision_se_ve_primero_la_alarma_incompleta_y_no_la_duda():
    extraccion = extraccion_con(("desmayo", AFIRMADO), dudas=("el verificador mantuvo objeciones: algo menor",))
    decision = decidir(extraccion)
    assert decision.urgencia == Urgencia.REVISION_HUMANA
    assert "alarma incompleta" in decision.motivo


def test_preferente_tambien_se_puede_inferir():
    decision = decidir(extraccion_con(("dolor de rodilla", AFIRMADO),
                                      inferencias=(inferencia(Urgencia.PREFERENTE, cita="no puede trabajar"),)))
    assert decision.urgencia == Urgencia.PREFERENTE and decision.evidencia == "no puede trabajar"


def test_una_inferencia_regular_no_baja_una_alarma_de_la_guia():
    decision = decidir(extraccion_con(("desmayo", AFIRMADO), ("palpitaciones", AFIRMADO),
                                      inferencias=(inferencia(Urgencia.REGULAR),)))
    assert decision.urgencia == Urgencia.URGENTE


def test_los_hallazgos_fuera_del_catalogo_orientan_la_especialidad():
    temblores = HallazgoFueraDeCatalogo(descripcion="temblores", estado=AFIRMADO, cita="temblores",
                                        sistema=SistemaCorporal.SALUD_MENTAL)
    otro = HallazgoFueraDeCatalogo(descripcion="cansancio", estado=AFIRMADO, cita="cansancio",
                                   sistema=SistemaCorporal.OTRO)
    extraccion = ExtraccionClinica(otros_hallazgos=(temblores, otro), tipo_consulta=TipoConsulta.SINTOMAS)

    decision = decidir(extraccion)
    assert decision.especialidad == Especialidad.SALUD_MENTAL   # "otro" no orienta
    assert decision.urgencia == Urgencia.REGULAR   # hay información clínica: no es falta de datos


def test_sin_informacion_clinica_va_a_revision_humana():
    assert decidir(ExtraccionClinica()).urgencia == Urgencia.REVISION_HUMANA


def test_un_control_sin_hallazgos_es_regular():
    assert decidir(ExtraccionClinica(tipo_consulta=TipoConsulta.CONTROL)).urgencia == Urgencia.REGULAR


def test_lo_que_no_mejora_con_tratamiento_es_preferente():
    decision = decidir(extraccion_con(("psoriasis", AFIRMADO), evolucion=Evolucion.PERSISTE_SIN_MEJORIA))
    assert decision.urgencia == Urgencia.PREFERENTE


def test_la_especialidad_mencionada_tiene_prioridad():
    decision = decidir(extraccion_con(("rinitis", AFIRMADO), especialidad_mencionada="inmunología"))
    assert decision.especialidad == Especialidad.OTRA
    decision = decidir(extraccion_con(("estrés", AFIRMADO), especialidad_mencionada="Cardiología"))
    assert decision.especialidad == Especialidad.CARDIOLOGIA


def test_los_hallazgos_negados_orientan_la_especialidad_si_no_hay_afirmados():
    decision = decidir(extraccion_con(("dolor torácico", NEGADO), tipo_consulta=TipoConsulta.CONTROL))
    assert decision.especialidad == Especialidad.CARDIOLOGIA


def test_la_explicacion_respeta_el_largo_y_cita_el_texto():
    texto = "Paciente con dolor torácico opresivo en reposo desde hace 2 horas, con sudoración y náuseas. " * 3
    decision = decidir(extraccion_con(("dolor torácico opresivo", AFIRMADO), ("sudoración", AFIRMADO)))
    explicacion = redactar_explicacion(decision, texto)
    assert len(explicacion.split()) <= MAXIMO_PALABRAS_EXPLICACION
    assert "«cita de dolor torácico opresivo»" in explicacion


def test_las_dudas_de_la_extraccion_envian_a_revision_humana():
    decision = decidir(extraccion_con(("reflujo", AFIRMADO), dudas=("los agentes no coinciden",)))
    assert decision.urgencia == Urgencia.REVISION_HUMANA
    assert "los agentes no coinciden" in decision.motivo


def test_una_alarma_completa_gana_aunque_haya_dudas():
    decision = decidir(extraccion_con(("fractura expuesta", AFIRMADO), dudas=("objeción del verificador",)))
    assert decision.urgencia == Urgencia.URGENTE


def test_una_alarma_cuyo_complemento_esta_negado_no_queda_a_medio_cumplir():
    """ROB-N10, "Aftas en la boca recurrentes, sin fiebre": sin fiebre no puede ser la alarma de
    erupción con fiebre. Lo que falta sin mencionarse sí deja la duda."""
    sin_fiebre = extraccion_con(("lesiones en mucosas", AFIRMADO), ("fiebre", NEGADO))
    assert decidir(sin_fiebre).urgencia != Urgencia.REVISION_HUMANA

    sin_mencionar_la_fiebre = extraccion_con(("lesiones en mucosas", AFIRMADO))
    assert decidir(sin_mencionar_la_fiebre).urgencia == Urgencia.REVISION_HUMANA
