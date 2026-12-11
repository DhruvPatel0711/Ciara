"""Models and migrations must agree: a model change without `alembic revision --autogenerate` fails here."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from ciara.config import settings
from ciara.db import init_db


def test_models_match_migrations():
    init_db()
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings.metadata_url)
    command.check(cfg)  # raises if autogenerate would produce changes


def test_metadata_url_needs_postgres_url():
    import pytest

    from ciara.config import Settings

    assert Settings(database_url="postgresql://u:p@h/db").metadata_url == "postgresql+psycopg://u:p@h/db"  # psycopg 3 driver
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        _ = Settings(database_url=None).metadata_url
