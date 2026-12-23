"""Tablas de la base de datos (SQLAlchemy 2.0).

La decisión se guarda en columnas (para consultar y filtrar desde la interfaz) y la extracción
como JSON (su forma la define el modelo de dominio y se valida al leerla). En Postgres el JSON
usa JSONB; en SQLite (solo tests) usa JSON de texto.

Lo que NO se guarda: el texto original de la derivación, porque puede tener datos personales.
"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TipoJson = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class TablaEjecucion(Base):
    __tablename__ = "ejecuciones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    iniciada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finalizada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    estado: Mapped[str] = mapped_column(String(20))
    version_sistema: Mapped[str] = mapped_column(String(20))
    extractor: Mapped[str] = mapped_column(String(255))
    trace_id: Mapped[str | None] = mapped_column(String(32))
    total_derivaciones: Mapped[int | None] = mapped_column(Integer)


class TablaResultado(Base):
    __tablename__ = "resultados"
    __table_args__ = (UniqueConstraint("ejecucion_id", "derivacion_id", name="un_resultado_por_derivacion"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ejecucion_id: Mapped[str] = mapped_column(ForeignKey("ejecuciones.id"), index=True)
    derivacion_id: Mapped[str] = mapped_column(String(50))
    urgencia: Mapped[str] = mapped_column(String(20))
    especialidad: Mapped[str] = mapped_column(String(30))
    confianza: Mapped[float] = mapped_column(Float)
    motivo: Mapped[str] = mapped_column(Text)
    evidencia: Mapped[str | None] = mapped_column(Text)
    explicacion: Mapped[str] = mapped_column(Text)
    texto_anonimizado: Mapped[str] = mapped_column(Text)
    entidades_ocultadas: Mapped[dict] = mapped_column(TipoJson)
    texto_clinico: Mapped[str] = mapped_column(Text)
    extraccion: Mapped[dict] = mapped_column(TipoJson)
    extractor: Mapped[str] = mapped_column(String(255))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TablaRevisionHumana(Base):
    """Cada revisión es una fila nueva: se conserva el historial y vale la más reciente."""
    __tablename__ = "revisiones_humanas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ejecucion_id: Mapped[str] = mapped_column(ForeignKey("ejecuciones.id"), index=True)
    derivacion_id: Mapped[str] = mapped_column(String(50))
    urgencia: Mapped[str] = mapped_column(String(20))
    especialidad: Mapped[str] = mapped_column(String(30))
    comentario: Mapped[str] = mapped_column(Text)
    revisada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
