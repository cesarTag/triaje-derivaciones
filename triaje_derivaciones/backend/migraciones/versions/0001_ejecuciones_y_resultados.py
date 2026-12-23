"""Tablas de ejecuciones y resultados.

Revisión: 0001
Anterior: ninguna
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TipoJson = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "ejecuciones",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("iniciada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finalizada_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("version_sistema", sa.String(20), nullable=False),
        sa.Column("extractor", sa.String(100), nullable=False),
        sa.Column("trace_id", sa.String(32), nullable=True),
    )
    op.create_table(
        "resultados",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("ejecucion_id", sa.String(36), sa.ForeignKey("ejecuciones.id"), nullable=False),
        sa.Column("derivacion_id", sa.String(50), nullable=False),
        sa.Column("urgencia", sa.String(20), nullable=False),
        sa.Column("especialidad", sa.String(30), nullable=False),
        sa.Column("confianza", sa.Float, nullable=False),
        sa.Column("motivo", sa.Text, nullable=False),
        sa.Column("evidencia", sa.Text, nullable=True),
        sa.Column("explicacion", sa.Text, nullable=False),
        sa.Column("texto_anonimizado", sa.Text, nullable=False),
        sa.Column("entidades_ocultadas", TipoJson, nullable=False),
        sa.Column("texto_clinico", sa.Text, nullable=False),
        sa.Column("extraccion", TipoJson, nullable=False),
        sa.Column("extractor", sa.String(100), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("ejecucion_id", "derivacion_id", name="un_resultado_por_derivacion"),
    )
    op.create_index("ix_resultados_ejecucion_id", "resultados", ["ejecucion_id"])


def downgrade() -> None:
    op.drop_index("ix_resultados_ejecucion_id", table_name="resultados")
    op.drop_table("resultados")
    op.drop_table("ejecuciones")
