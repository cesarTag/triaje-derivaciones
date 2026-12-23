"""Total de derivaciones por ejecución (para mostrar el avance) y revisiones humanas.

Revisión: 0003
Anterior: 0002
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ejecuciones", sa.Column("total_derivaciones", sa.Integer, nullable=True))
    op.create_table(
        "revisiones_humanas",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("ejecucion_id", sa.String(36), sa.ForeignKey("ejecuciones.id"), nullable=False),
        sa.Column("derivacion_id", sa.String(50), nullable=False),
        sa.Column("urgencia", sa.String(20), nullable=False),
        sa.Column("especialidad", sa.String(30), nullable=False),
        sa.Column("comentario", sa.Text, nullable=False),
        sa.Column("revisada_en", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_revisiones_humanas_ejecucion_id", "revisiones_humanas", ["ejecucion_id"])


def downgrade() -> None:
    op.drop_index("ix_revisiones_humanas_ejecucion_id", table_name="revisiones_humanas")
    op.drop_table("revisiones_humanas")
    op.drop_column("ejecuciones", "total_derivaciones")
