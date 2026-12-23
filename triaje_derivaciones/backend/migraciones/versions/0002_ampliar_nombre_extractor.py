"""Amplía la columna del extractor: con agentes incluye las versiones de los skills y el modelo.

Revisión: 0002
Anterior: 0001
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLAS_CON_EXTRACTOR = ("ejecuciones", "resultados")


def upgrade() -> None:
    for tabla in TABLAS_CON_EXTRACTOR:
        op.alter_column(tabla, "extractor", type_=sa.String(255), existing_type=sa.String(100), existing_nullable=False)


def downgrade() -> None:
    for tabla in TABLAS_CON_EXTRACTOR:
        op.alter_column(tabla, "extractor", type_=sa.String(100), existing_type=sa.String(255), existing_nullable=False)
