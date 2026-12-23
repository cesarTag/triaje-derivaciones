"""Extractor clínico léxico: implementa el puerto ExtractorClinico sin LLM.

Sirve como línea base y como verificación cruzada del extractor con LLM. Cada hallazgo se cita
con la cláusula del texto original que lo contiene.
"""
import unicodedata

from triaje.adaptadores.extractor_lexico.alcance import (
    clausula_que_contiene,
    esta_dentro,
    ocultar_tramos,
    tramos_de_antecedente,
    tramos_negados,
)
from triaje.adaptadores.extractor_lexico.dimensiones import (
    detectar_agudeza,
    detectar_especialidad_mencionada,
    detectar_evolucion,
    detectar_impacto_funcional,
    detectar_intensidad,
    detectar_tipo_consulta,
)
from triaje.adaptadores.extractor_lexico.lexico import buscar_menciones
from triaje.dominio.modelos import EstadoHallazgo, ExtraccionClinica, Hallazgo, resumir_hallazgos
from triaje.dominio.texto import normalizar


class ExtractorLexico:
    nombre = "lexico@1.0.0"

    def extraer(self, texto_clinico: str) -> ExtraccionClinica:
        texto_original = unicodedata.normalize("NFC", texto_clinico)
        texto_normalizado = normalizar(texto_original)
        # Si la normalización cambiara el largo, las posiciones no servirían para citar el original.
        texto_para_citar = texto_original if len(texto_original) == len(texto_normalizado) else texto_normalizado

        negados = tramos_negados(texto_normalizado)
        antecedentes = tramos_de_antecedente(texto_normalizado)
        texto_afirmado = ocultar_tramos(texto_normalizado, negados + antecedentes)

        hallazgos: dict[tuple[str, EstadoHallazgo], Hallazgo] = {}
        for mencion in buscar_menciones(texto_normalizado):
            if esta_dentro(mencion.inicio, negados):
                estado = EstadoHallazgo.NEGADO
            elif esta_dentro(mencion.inicio, antecedentes):
                estado = EstadoHallazgo.ANTECEDENTE
            else:
                estado = EstadoHallazgo.AFIRMADO
            cita = clausula_que_contiene(texto_para_citar, mencion.inicio)
            hallazgos.setdefault((mencion.nombre, estado), Hallazgo(nombre=mencion.nombre, estado=estado, cita=cita))

        return ExtraccionClinica(
            hallazgos=tuple(hallazgos.values()),
            pasos=(f"extractor léxico: {resumir_hallazgos(hallazgos.values())}",),
            agudeza=detectar_agudeza(texto_afirmado),
            intensidad=detectar_intensidad(texto_afirmado),
            evolucion=detectar_evolucion(texto_afirmado),
            impacto_funcional=detectar_impacto_funcional(texto_afirmado),
            tipo_consulta=detectar_tipo_consulta(texto_normalizado),
            especialidad_mencionada=detectar_especialidad_mencionada(texto_normalizado),
        )
