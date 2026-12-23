"""Extractor léxico: negación, antecedentes, citas y casos difíciles encontrados en el análisis."""
import pytest

from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.dominio.decision import decidir
from triaje.dominio.modelos import Agudeza, EstadoHallazgo, Intensidad, Urgencia

extractor = ExtractorLexico()


def estados(texto: str) -> dict[str, EstadoHallazgo]:
    return {hallazgo.nombre: hallazgo.estado for hallazgo in extractor.extraer(texto).hallazgos}


def test_la_negacion_alcanza_toda_una_enumeracion():
    assert estados("Niega dolor torácico, sudoración o desmayos; consulta por cansancio.") == {
        "dolor torácico": EstadoHallazgo.NEGADO,
        "sudoración": EstadoHallazgo.NEGADO,
        "desmayo": EstadoHallazgo.NEGADO,
    }


def test_la_negacion_termina_en_la_coma_si_no_hay_enumeracion():
    resultado = estados("Sin pérdida de fuerza ni problemas para orinar, lumbago de una semana.")
    assert resultado["pérdida de fuerza"] == EstadoHallazgo.NEGADO
    assert resultado["dolor lumbar"] == EstadoHallazgo.AFIRMADO


def test_un_elemento_con_con_no_se_incluye_en_la_enumeracion_negada():
    resultado = estados("Sin dolor, con fiebre alta o ampollas en la boca.")
    assert resultado["dolor"] == EstadoHallazgo.NEGADO
    assert resultado["fiebre"] == EstadoHallazgo.AFIRMADO


def test_sin_mejoria_describe_la_evolucion_y_no_niega():
    assert estados("Dolor de hombro persistente, sin mejoría tras seis semanas.")["dolor de hombro"] == \
        EstadoHallazgo.AFIRMADO


@pytest.mark.parametrize("texto", [
    "Fractura expuesta de tibia operada hace dos años, control con buena movilidad.",
    "Antecedente de intento suicida hace quince años, hoy en control estable.",
    "Antecedente de hemorragia digestiva hace diez años, actualmente estable.",
])
def test_los_antecedentes_no_son_urgencias(texto):
    extraccion = extractor.extraer(texto)
    assert all(h.estado == EstadoHallazgo.ANTECEDENTE for h in extraccion.hallazgos)
    assert decidir(extraccion).urgencia != Urgencia.URGENTE


@pytest.mark.parametrize("texto", [
    "Vómitos con sangre y dolor abdominal intenso desde anoche.",
    "Heces negras como alquitrán desde ayer y debilidad marcada.",
    "Paciente con dolor torácico opresivo en reposo desde hace 2 horas, con sudoración y náuseas.",
    "Opresión en el pecho que se irradia al brazo izquierdo, con sudor frío.",
    "Síncope en la oficina precedido de palpitaciones.",
    "Dolor lumbar con pérdida de fuerza en ambas piernas y dificultad para controlar la orina desde ayer.",
    "Fractura expuesta de tibia tras una caída, con sangrado y deformidad visible.",
    "Refiere ideas de quitarse la vida con un plan definido para esta semana.",
    "Erupción extensa con fiebre alta y ampollas en la boca que empeora desde hace un día.",
])
def test_las_alarmas_de_la_guia_son_urgentes(texto):
    assert decidir(extractor.extraer(texto)).urgencia == Urgencia.URGENTE


def test_cada_cita_es_un_fragmento_literal_del_texto():
    texto = "Desmayo súbito esta mañana con palpitaciones intensas; antecedente de infarto hace un año."
    extraccion = extractor.extraer(texto)
    assert all(hallazgo.cita in texto for hallazgo in extraccion.hallazgos)
    assert extraccion.cita_de("infarto") == "antecedente de infarto hace un año"


def test_la_intensidad_y_la_agudeza_ignoran_lo_negado():
    extraccion = extractor.extraer("Molestia leve de codo, sin dolor intenso.")
    assert extraccion.intensidad == Intensidad.LEVE
    assert extractor.extraer("Dolor abdominal desde anoche.").agudeza == Agudeza.HORAS
