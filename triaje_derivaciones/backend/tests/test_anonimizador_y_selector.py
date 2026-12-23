"""Anonimización y selección del texto clínico sobre el conjunto de datos real."""
import re

import pytest

from tests.conftest import RUTA_DERIVACIONES
from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.archivos_csv import leer_derivaciones
from triaje.adaptadores.selector_texto_clinico import (
    SelectorPorFrasesAdministrativas,
    aprender_frases_administrativas,
    dividir_en_oraciones,
)

anonimizador = AnonimizadorRegex()


@pytest.mark.parametrize(("texto", "marcador"), [
    ("Paciente Catalina Muñoz Ortiz, teléfono +56 9 5550 1506.", "[NOMBRE], teléfono [TELEFONO]."),
    ("RUT 11.056.776-7.", "RUT [RUT]."),
    ("Escribir a isidora.93@correo-ficticio.cl.", "Escribir a [CORREO]."),
    ("Contacto del paciente: +56 9 5550 3612.", "Contacto del paciente: [TELEFONO]."),
])
def test_oculta_cada_tipo_de_dato_personal(texto, marcador):
    assert anonimizador.anonimizar(texto).texto.endswith(marcador)


def test_no_oculta_texto_clinico_ni_el_inicio_de_las_oraciones():
    texto = "Derivación desde atención primaria. Dolor de hombro persistente que limita el trabajo."
    assert anonimizador.anonimizar(texto).texto == texto


def test_en_el_conjunto_de_datos_se_ocultan_los_diez_casos_con_datos_personales():
    anonimizados = [anonimizador.anonimizar(d.texto) for d in leer_derivaciones(RUTA_DERIVACIONES)]
    assert sum(bool(a.entidades_ocultadas) for a in anonimizados) == 10
    sin_ocultar = re.compile(r"@|\+56|\d{1,2}\.\d{3}\.\d{3}-")
    assert not any(sin_ocultar.search(a.texto) for a in anonimizados)


def test_queda_exactamente_una_oracion_clinica_por_derivacion():
    textos = [anonimizador.anonimizar(d.texto).texto for d in leer_derivaciones(RUTA_DERIVACIONES)]
    selector = SelectorPorFrasesAdministrativas(aprender_frases_administrativas(textos, minimo_repeticiones=10))
    for texto in textos:
        texto_clinico = selector.seleccionar(texto)
        assert len(dividir_en_oraciones(texto_clinico)) == 1
        assert "[" not in texto_clinico


def test_conserva_una_oracion_clinica_aunque_tenga_un_dato_personal():
    selector = SelectorPorFrasesAdministrativas([])
    oracion_clinica = "Paciente [NOMBRE], refiere desmayo súbito esta mañana con palpitaciones intensas."
    assert selector.seleccionar(f"RUT [RUT]. {oracion_clinica}") == oracion_clinica
