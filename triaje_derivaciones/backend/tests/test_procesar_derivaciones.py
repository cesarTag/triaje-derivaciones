"""Caso de uso completo con adaptadores reales y base de datos en memoria."""
import os
import signal
import threading
import time

import pytest

from tests.conftest import RUTA_DERIVACIONES, RUTA_ETIQUETAS
from triaje.adaptadores.anonimizador_regex import AnonimizadorRegex
from triaje.adaptadores.archivos_csv import leer_derivaciones, leer_etiquetas
from triaje.adaptadores.extractor_lexico.extractor import ExtractorLexico
from triaje.adaptadores.llm.errores import ErrorDelModelo
from triaje.adaptadores.selector_texto_clinico import SelectorPorFrasesAdministrativas, aprender_frases_administrativas
from triaje.aplicacion.evaluar_resultados import evaluar
from triaje.aplicacion.procesar_derivaciones import ProcesarDerivaciones
from triaje.aplicacion.puertos import ServicioNoDisponible
from triaje.dominio.modelos import MAXIMO_PALABRAS_EXPLICACION, Derivacion, EstadoEjecucion, Urgencia


def crear_procesador(repositorio, extractor=None) -> ProcesarDerivaciones:
    anonimizador = AnonimizadorRegex()
    textos = [anonimizador.anonimizar(d.texto).texto for d in leer_derivaciones(RUTA_DERIVACIONES)]
    return ProcesarDerivaciones(
        anonimizador=anonimizador,
        selector_texto_clinico=SelectorPorFrasesAdministrativas(aprender_frases_administrativas(textos, 10)),
        extractor=extractor or ExtractorLexico(),
        repositorio=repositorio,
    )


def test_procesa_el_lote_y_lo_persiste_sin_datos_personales(repositorio_en_memoria):
    derivaciones = leer_derivaciones(RUTA_DERIVACIONES)
    ejecucion = crear_procesador(repositorio_en_memoria).procesar_lote(derivaciones)
    resultados = repositorio_en_memoria.resultados_de(ejecucion.id)

    assert ejecucion.estado == EstadoEjecucion.TERMINADA
    assert len(resultados) == len(derivaciones)
    for resultado in resultados:
        assert len(resultado.explicacion.split()) <= MAXIMO_PALABRAS_EXPLICACION
        assert "«" in resultado.explicacion   # cita un dato del texto
        assert "5550" not in resultado.texto_anonimizado.texto
        assert "correo-ficticio" not in resultado.texto_anonimizado.texto


def test_ninguna_urgente_etiquetada_queda_como_preferente_o_regular(repositorio_en_memoria):
    ejecucion = crear_procesador(repositorio_en_memoria).procesar_lote(leer_derivaciones(RUTA_DERIVACIONES))
    reporte = evaluar(repositorio_en_memoria.resultados_de(ejecucion.id), leer_etiquetas(RUTA_ETIQUETAS))
    assert reporte.urgentes_reales == 8
    assert reporte.urgentes_perdidas == []
    assert reporte.grupos_consistentes == reporte.grupos_mismo_texto_clinico


class ExtractorQueFalla:
    nombre = "falla@0"

    def extraer(self, texto_clinico):
        raise RuntimeError("el modelo no respondió")


def test_si_la_extraccion_falla_la_derivacion_pasa_a_revision_humana(repositorio_en_memoria):
    procesador = crear_procesador(repositorio_en_memoria, extractor=ExtractorQueFalla())
    ejecucion = procesador.procesar_lote([Derivacion(id="DER-X", texto="Vómitos con sangre desde anoche.")])
    [resultado] = repositorio_en_memoria.resultados_de(ejecucion.id)
    assert resultado.decision.urgencia == Urgencia.REVISION_HUMANA
    assert resultado.decision.confianza == 0.0


class ExtractorSinServicio:
    nombre = "sin-servicio@0"

    def __init__(self):
        self.llamadas = 0

    def extraer(self, texto_clinico):
        self.llamadas += 1
        raise ErrorDelModelo("Ollama no tiene el modelo")


def test_si_el_modelo_no_esta_disponible_el_lote_se_detiene_al_primer_intento(repositorio_en_memoria):
    extractor = ExtractorSinServicio()
    procesador = crear_procesador(repositorio_en_memoria, extractor=extractor)
    with pytest.raises(ServicioNoDisponible):
        procesador.procesar_lote(leer_derivaciones(RUTA_DERIVACIONES))

    assert extractor.llamadas == 1
    assert repositorio_en_memoria.ultima_ejecucion_terminada() is None   # quedó como fallida


def test_en_paralelo_un_servicio_no_disponible_no_inicia_mas_derivaciones(repositorio_en_memoria):
    extractor = ExtractorSinServicio()
    procesador = crear_procesador(repositorio_en_memoria, extractor=extractor)
    procesador.derivaciones_en_paralelo = 4
    with pytest.raises(ServicioNoDisponible):
        procesador.procesar_lote(leer_derivaciones(RUTA_DERIVACIONES))
    assert extractor.llamadas <= 4   # a lo sumo las que ya estaban en curso


class ExtractorInterrumpido:
    """En la primera extracción envía un Ctrl+C real (SIGINT) al proceso, que llega al hilo principal."""
    nombre = "interrumpido@0"

    def __init__(self):
        self.extractor = ExtractorLexico()
        self.llamadas = 0
        self.candado = threading.Lock()

    def extraer(self, texto_clinico):
        with self.candado:
            self.llamadas += 1
            if self.llamadas == 1:
                os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.05)   # como una llamada al modelo en curso
        return self.extractor.extraer(texto_clinico)


def test_ctrl_c_detiene_el_lote_y_lo_marca_como_fallido(repositorio_en_memoria):
    extractor = ExtractorInterrumpido()
    procesador = crear_procesador(repositorio_en_memoria, extractor=extractor)
    procesador.derivaciones_en_paralelo = 4
    with pytest.raises(KeyboardInterrupt):
        procesador.procesar_lote(leer_derivaciones(RUTA_DERIVACIONES))

    assert extractor.llamadas <= 8   # las que estaban en curso terminan, las pendientes no empiezan
    (ejecucion,) = repositorio_en_memoria.listar_ejecuciones()
    assert ejecucion.estado == EstadoEjecucion.FALLIDA   # no queda "en curso" para siempre


class ExtractorLento:
    """Extractor léxico con una espera, para que las derivaciones se superpongan en el tiempo."""
    nombre = "lento@0"

    def __init__(self):
        self.extractor = ExtractorLexico()
        self.textos_extraidos: list[str] = []
        self.candado = threading.Lock()

    def extraer(self, texto_clinico):
        time.sleep(0.01)
        with self.candado:
            self.textos_extraidos.append(texto_clinico)
        return self.extractor.extraer(texto_clinico)


def test_en_paralelo_da_lo_mismo_que_en_serie_y_extrae_cada_texto_una_vez(repositorio_en_memoria):
    derivaciones = leer_derivaciones(RUTA_DERIVACIONES)
    en_serie = crear_procesador(repositorio_en_memoria).procesar_lote(derivaciones)
    lento = ExtractorLento()
    procesador = crear_procesador(repositorio_en_memoria, extractor=lento)
    procesador.derivaciones_en_paralelo = 8
    en_paralelo = procesador.procesar_lote(derivaciones)

    def salidas(ejecucion):
        return [(r.derivacion_id, r.decision.urgencia, r.decision.especialidad, r.explicacion)
                for r in repositorio_en_memoria.resultados_de(ejecucion.id)]

    assert salidas(en_paralelo) == salidas(en_serie)                 # mismo contenido y mismo orden
    assert len(lento.textos_extraidos) == len(set(lento.textos_extraidos))   # ningún texto se extrajo dos veces
    assert len(lento.textos_extraidos) < len(derivaciones)
