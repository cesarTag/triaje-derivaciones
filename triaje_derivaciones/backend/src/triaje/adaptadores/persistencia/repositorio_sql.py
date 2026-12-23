"""Repositorio de resultados sobre SQLAlchemy: implementa el puerto RepositorioResultados.

Cada resultado se confirma (commit) apenas se calcula: si el proceso se corta a mitad de un
lote, lo ya procesado queda guardado y la ejecución queda "en curso" para diagnosticarla.
"""
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from triaje.adaptadores.persistencia.tablas import Base, TablaEjecucion, TablaResultado, TablaRevisionHumana
from triaje.aplicacion.puertos import EjecucionDuplicada
from triaje.dominio.modelos import (
    Decision,
    Ejecucion,
    EstadoEjecucion,
    ExtraccionClinica,
    ResultadoDerivacion,
    RevisionHumana,
    TextoAnonimizado,
)


def crear_motor(url_base_datos: str) -> Engine:
    argumentos_de_conexion = {}
    if url_base_datos.startswith("postgresql+psycopg"):
        # Sin sentencias preparadas: el pooler de Neon (PgBouncer) reparte las transacciones entre
        # conexiones distintas, y una sentencia preparada en una no existe en la otra.
        argumentos_de_conexion["prepare_threshold"] = None
    return create_engine(url_base_datos, pool_pre_ping=True, connect_args=argumentos_de_conexion)


def crear_repositorio_en_memoria() -> "RepositorioResultadosSql":
    """SQLite en memoria, para tests y evaluaciones que no deben quedar en la base real.

    Comparte una sola conexión: sirve cuando un único hilo usa la base a la vez (como en un lote,
    que guarda desde el hilo principal). No sirve para la API, donde se lee mientras se escribe."""
    motor = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(motor)
    return RepositorioResultadosSql(motor)


class RepositorioResultadosSql:
    def __init__(self, motor: Engine) -> None:
        self._crear_sesion = sessionmaker(motor, expire_on_commit=False)

    def iniciar_ejecucion(
        self, version_sistema: str, extractor: str, trace_id: str | None, total_derivaciones: int | None = None,
        ejecucion_id: str | None = None,
    ) -> Ejecucion:
        fila = TablaEjecucion(
            id=ejecucion_id or str(uuid4()),
            iniciada_en=datetime.now(UTC),
            estado=EstadoEjecucion.EN_CURSO.value,
            version_sistema=version_sistema,
            extractor=extractor,
            trace_id=trace_id,
            total_derivaciones=total_derivaciones,
        )
        try:
            with self._crear_sesion.begin() as sesion:
                sesion.add(fila)
        except IntegrityError as error:
            raise EjecucionDuplicada(f"Ya existe la ejecución {fila.id}") from error
        return _a_ejecucion(fila)

    def guardar_resultado(self, ejecucion_id: str, resultado: ResultadoDerivacion) -> None:
        decision = resultado.decision
        fila = TablaResultado(
            ejecucion_id=ejecucion_id,
            derivacion_id=resultado.derivacion_id,
            urgencia=decision.urgencia.value,
            especialidad=decision.especialidad.value,
            confianza=decision.confianza,
            motivo=decision.motivo,
            evidencia=decision.evidencia,
            explicacion=resultado.explicacion,
            texto_anonimizado=resultado.texto_anonimizado.texto,
            entidades_ocultadas=resultado.texto_anonimizado.entidades_ocultadas,
            texto_clinico=resultado.texto_clinico,
            extraccion=resultado.extraccion.model_dump(mode="json"),
            extractor=resultado.extractor,
        )
        with self._crear_sesion.begin() as sesion:
            sesion.add(fila)

    def finalizar_ejecucion(self, ejecucion_id: str, fallida: bool = False) -> Ejecucion:
        with self._crear_sesion.begin() as sesion:
            fila = sesion.get_one(TablaEjecucion, ejecucion_id)
            fila.finalizada_en = datetime.now(UTC)
            fila.estado = (EstadoEjecucion.FALLIDA if fallida else EstadoEjecucion.TERMINADA).value
        return _a_ejecucion(fila)

    def ultima_ejecucion_terminada(self) -> Ejecucion | None:
        consulta = (select(TablaEjecucion)
                    .where(TablaEjecucion.estado == EstadoEjecucion.TERMINADA.value)
                    .order_by(TablaEjecucion.iniciada_en.desc())
                    .limit(1))
        with self._crear_sesion() as sesion:
            fila = sesion.scalars(consulta).first()
        return _a_ejecucion(fila) if fila else None

    def resultados_de(self, ejecucion_id: str) -> list[ResultadoDerivacion]:
        consulta = (select(TablaResultado)
                    .where(TablaResultado.ejecucion_id == ejecucion_id)
                    .order_by(TablaResultado.id))
        with self._crear_sesion() as sesion:
            return [_a_resultado(fila) for fila in sesion.scalars(consulta)]

    def resultado_de(self, ejecucion_id: str, derivacion_id: str) -> ResultadoDerivacion | None:
        consulta = select(TablaResultado).where(TablaResultado.ejecucion_id == ejecucion_id,
                                                TablaResultado.derivacion_id == derivacion_id)
        with self._crear_sesion() as sesion:
            fila = sesion.scalars(consulta).first()
        return _a_resultado(fila) if fila else None

    def contar_resultados(self, ejecucion_id: str) -> int:
        consulta = select(func.count()).select_from(TablaResultado).where(TablaResultado.ejecucion_id == ejecucion_id)
        with self._crear_sesion() as sesion:
            return sesion.scalar(consulta) or 0

    def obtener_ejecucion(self, ejecucion_id: str) -> Ejecucion | None:
        with self._crear_sesion() as sesion:
            fila = sesion.get(TablaEjecucion, ejecucion_id)
        return _a_ejecucion(fila) if fila else None

    def listar_ejecuciones(self, limite: int = 20) -> list[Ejecucion]:
        consulta = select(TablaEjecucion).order_by(TablaEjecucion.iniciada_en.desc()).limit(limite)
        with self._crear_sesion() as sesion:
            return [_a_ejecucion(fila) for fila in sesion.scalars(consulta)]

    def guardar_revision(self, ejecucion_id: str, revision: RevisionHumana) -> None:
        fila = TablaRevisionHumana(
            ejecucion_id=ejecucion_id,
            derivacion_id=revision.derivacion_id,
            urgencia=revision.urgencia.value,
            especialidad=revision.especialidad.value,
            comentario=revision.comentario,
            revisada_en=revision.revisada_en,
        )
        with self._crear_sesion.begin() as sesion:
            sesion.add(fila)

    def revisiones_de(self, ejecucion_id: str) -> dict[str, RevisionHumana]:
        consulta = (select(TablaRevisionHumana)
                    .where(TablaRevisionHumana.ejecucion_id == ejecucion_id)
                    .order_by(TablaRevisionHumana.id))
        with self._crear_sesion() as sesion:
            # en orden de creación: la última revisión de cada derivación pisa a las anteriores
            return {fila.derivacion_id: _a_revision(fila) for fila in sesion.scalars(consulta)}


def _a_ejecucion(fila: TablaEjecucion) -> Ejecucion:
    return Ejecucion(
        id=fila.id,
        iniciada_en=fila.iniciada_en,
        finalizada_en=fila.finalizada_en,
        estado=EstadoEjecucion(fila.estado),
        version_sistema=fila.version_sistema,
        extractor=fila.extractor,
        trace_id=fila.trace_id,
        total_derivaciones=fila.total_derivaciones,
    )


def _a_resultado(fila: TablaResultado) -> ResultadoDerivacion:
    return ResultadoDerivacion(
        derivacion_id=fila.derivacion_id,
        texto_anonimizado=TextoAnonimizado(texto=fila.texto_anonimizado, entidades_ocultadas=fila.entidades_ocultadas),
        texto_clinico=fila.texto_clinico,
        extraccion=ExtraccionClinica.model_validate(fila.extraccion),
        decision=Decision(
            urgencia=fila.urgencia,
            especialidad=fila.especialidad,
            motivo=fila.motivo,
            evidencia=fila.evidencia,
            confianza=fila.confianza,
        ),
        explicacion=fila.explicacion,
        extractor=fila.extractor,
    )


def _a_revision(fila: TablaRevisionHumana) -> RevisionHumana:
    return RevisionHumana(
        derivacion_id=fila.derivacion_id,
        urgencia=fila.urgencia,
        especialidad=fila.especialidad,
        comentario=fila.comentario,
        revisada_en=fila.revisada_en,
    )
