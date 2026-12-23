"""Entorno de Alembic: usa la misma configuración y las mismas tablas que la aplicación."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from triaje.adaptadores.persistencia.tablas import Base
from triaje.configuracion import Configuracion

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)

url_base_datos = Configuracion().url_base_datos


def migrar_sin_conexion() -> None:
    """Genera el SQL sin conectarse (alembic upgrade head --sql)."""
    context.configure(url=url_base_datos, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def migrar_con_conexion() -> None:
    with create_engine(url_base_datos).connect() as conexion:
        context.configure(connection=conexion, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    migrar_sin_conexion()
else:
    migrar_con_conexion()
