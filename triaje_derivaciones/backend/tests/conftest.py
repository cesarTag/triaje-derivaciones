from pathlib import Path

import pytest

from triaje.adaptadores.persistencia.repositorio_sql import RepositorioResultadosSql, crear_repositorio_en_memoria

RAIZ_DEL_PROYECTO = Path(__file__).resolve().parents[2]
RUTA_DERIVACIONES = RAIZ_DEL_PROYECTO / "datos" / "derivaciones.csv"
RUTA_ETIQUETAS = RAIZ_DEL_PROYECTO / "datos" / "etiquetas.csv"
RUTA_DORADO = RAIZ_DEL_PROYECTO / "datos" / "evaluacion" / "dorado.jsonl"
RUTA_ROBUSTEZ = RAIZ_DEL_PROYECTO / "datos" / "evaluacion" / "robustez.jsonl"


@pytest.fixture
def repositorio_en_memoria() -> RepositorioResultadosSql:
    """SQLite en memoria: rápido y aislado. Las pruebas contra Postgres están aparte."""
    return crear_repositorio_en_memoria()
