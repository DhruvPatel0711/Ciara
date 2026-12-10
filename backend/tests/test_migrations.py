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
