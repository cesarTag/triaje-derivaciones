"""Esquemas de las respuestas de cada agente.

Su esquema JSON se envía al modelo para restringir la salida (los nombres de hallazgos quedan
limitados al catálogo) y después se usa para validar lo que el modelo devolvió.
"""
from typing import Literal

from pydantic import BaseModel, Field

from triaje.dominio.catalogo import SISTEMA_POR_HALLAZGO
from triaje.dominio.modelos import (
    Agudeza,
    EstadoHallazgo,
    Evolucion,
    ExtraccionClinica,
    Hallazgo,
    HallazgoFueraDeCatalogo,
    Inferencia,
    Intensidad,
    SistemaCorporal,
    TipoConsulta,
    Urgencia,
)

NombreDeHallazgo = Literal[tuple(SISTEMA_POR_HALLAZGO)]  # solo nombres del catálogo
# La lectura de la guía decide entre sus tres definiciones; la duda la decide el dominio
UrgenciaSegunLaGuia = Literal[Urgencia.URGENTE, Urgencia.PREFERENTE, Urgencia.REGULAR]


class HallazgoExtraido(BaseModel):
    nombre: NombreDeHallazgo
    estado: EstadoHallazgo
    cita: str = Field(description="Fragmento copiado literalmente del texto.")


class HallazgoFueraDelCatalogo(BaseModel):
    descripcion: str = Field(description="El hallazgo en pocas palabras, p. ej. 'temblores'.")
    estado: EstadoHallazgo
    cita: str = Field(description="Fragmento copiado literalmente del texto.")
    sistema: SistemaCorporal


class LecturaDeLaGuia(BaseModel):
    """Primero la razón y la cita, al final la urgencia: el modelo justifica antes de decidir."""
    razon: str = Field(description="Por qué, en 10 palabras o menos.")
    cita: str = Field(description="Fragmento copiado literalmente del texto que lo respalda.")
    urgencia: UrgenciaSegunLaGuia


class RespuestaExtractor(BaseModel):
    hallazgos: list[HallazgoExtraido]
    otros_hallazgos: list[HallazgoFueraDelCatalogo]
    agudeza: Agudeza
    intensidad: Intensidad
    evolucion: Evolucion
    impacto_funcional: bool
    tipo_consulta: TipoConsulta
    especialidad_mencionada: str | None
    lectura_de_la_guia: LecturaDeLaGuia

    def citas(self) -> list[tuple[str, str]]:
        """(qué, cita) de todo lo que debe aparecer literalmente en el texto."""
        citas = ([(h.nombre, h.cita) for h in self.hallazgos]
                 + [(h.descripcion, h.cita) for h in self.otros_hallazgos]
                 + [("lectura de la guía", self.lectura_de_la_guia.cita)])
        if self.especialidad_mencionada:   # solo vale si el texto la nombra
            citas.append(("especialidad mencionada", self.especialidad_mencionada))
        return citas

    def a_extraccion_clinica(self) -> ExtraccionClinica:
        lectura = self.lectura_de_la_guia
        return ExtraccionClinica(
            hallazgos=tuple(Hallazgo(nombre=h.nombre, estado=h.estado, cita=h.cita) for h in self.hallazgos),
            otros_hallazgos=tuple(HallazgoFueraDeCatalogo(descripcion=h.descripcion, estado=h.estado, cita=h.cita,
                                                          sistema=h.sistema) for h in self.otros_hallazgos),
            inferencias=(Inferencia(fuente="extractor", urgencia=lectura.urgencia, razon=lectura.razon,
                                    cita=lectura.cita),),
            agudeza=self.agudeza,
            intensidad=self.intensidad,
            evolucion=self.evolucion,
            impacto_funcional=self.impacto_funcional,
            tipo_consulta=self.tipo_consulta,
            especialidad_mencionada=self.especialidad_mencionada or None,
        )


# Las graves pueden cambiar la urgencia: piden un reintento y, si persisten, una duda.
# Las menores solo quedan anotadas en los pasos.
OBJECIONES_GRAVES = ("estado incorrecto", "signo grave omitido", "lectura de la guía incorrecta")
OBJECIONES_MENORES = ("hallazgo omitido", "nombre poco específico")
REGISTRARLO = "registrarlo"
ESTADOS = tuple(estado.value for estado in EstadoHallazgo)
URGENCIAS_DE_LA_GUIA = (Urgencia.URGENTE.value, Urgencia.PREFERENTE.value, Urgencia.REGULAR.value)
# Qué valores de "deberia_ser" tienen sentido para cada tipo: otro valor delata una objeción incoherente
VALORES_POR_TIPO = {
    "estado incorrecto": set(ESTADOS),
    "lectura de la guía incorrecta": set(URGENCIAS_DE_LA_GUIA),
    "signo grave omitido": {REGISTRARLO, *ESTADOS},
    "hallazgo omitido": {REGISTRARLO, *ESTADOS},
}


class Objecion(BaseModel):
    """Un error concreto y comprobable: sobre qué, la cita que lo prueba y qué debería ser.
    El código descarta las que no piden un cambio real (ver grafo.objeciones_que_piden_un_cambio)."""
    tipo: Literal[OBJECIONES_GRAVES + OBJECIONES_MENORES]
    sobre: str = Field(description="Nombre del hallazgo, o 'lectura de la guía'.")
    cita: str = Field(description="Fragmento copiado literalmente del texto que prueba el error.")
    deberia_ser: Literal[ESTADOS + URGENCIAS_DE_LA_GUIA + (REGISTRARLO,)]
    detalle: str = Field(description="El error en 15 palabras o menos.")

    def es_grave(self) -> bool:
        return self.tipo in OBJECIONES_GRAVES

    def __str__(self) -> str:
        return f"{self.tipo}: {self.detalle}"


class RespuestaVerificador(BaseModel):
    """Primero el análisis: el modelo razona ahí y deja en las objeciones solo los errores."""
    analisis: str = Field(description="Tu revisión, en 40 palabras o menos.")
    objeciones: list[Objecion]


class RespuestaLector(BaseModel):
    motivo: str
    cita: str
    urgencia: Urgencia
