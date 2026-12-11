from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]  # D:\Ciara (repo root holds .env)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    storage_dir: Path = ROOT / "backend" / "storage"
    database_url: str | None = None  # A4: metadata lives in Postgres only (user decision 2026-12-12)
    throwaway_db: str | None = None  # tests, gold, bench, e2e: THROWAWAY_DB=<tag> makes a fresh ciara_<tag>_* database, dropped at exit
    max_upload_mb: int = 2048
    watch_interval_s: float = 30  # D3: how often watched files and folders are checked while the app runs
    db_sources: dict[str, str] = {}  # D4: DB_SOURCES={"name": "postgresql://..."} in .env; only the name is ever stored or shown
    cors_origins: list[str] = ["http://localhost:5180", "http://127.0.0.1:5180"]

    llm_provider: str = "groq"  # groq | gemini | ollama
    planner_enabled: bool = True
    cloud_with_personal: bool = False  # True lets the cloud planner see the schema of files with personal columns (names stay hidden)
    groq_api_key: str | None = None
    google_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    # Picked by the planner benchmark in gap_research.md §6.
    model_plan: str = "openai/gpt-oss-120b"
    model_plan_fallback: str = "gemini-3.5-flash"
    model_local: str = "llama3.2"  # S1 bench: rules+llama3.2 16/30 at 4 s; rules+qwen2.5-coder:7b 14/30 at 12 s
    model_narrate: str = "llama3.2"

    @property
    def metadata_url(self) -> str:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not set. Ciara keeps its metadata in Postgres: add "
                               "DATABASE_URL=postgresql://user:password@localhost:5432/ciara to .env")
        from sqlalchemy.engine import make_url

        url = make_url(self.database_url)
        if url.drivername == "postgresql":  # plain postgresql:// means psycopg2 to SQLAlchemy; psycopg 3 is installed
            url = url.set(drivername="postgresql+psycopg")
        return url.render_as_string(hide_password=False)


settings = Settings()


def throwaway_database(tag: str) -> None:
    """Point settings at a new empty database on the DATABASE_URL server, dropped at exit. Called by ciara.db when
    THROWAWAY_DB is set, before the engine opens.
    shortcut: a killed process leaves its ciara_<tag>_* database behind; drop those by hand if they pile up."""
    import atexit
    import uuid

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    base = make_url(settings.metadata_url)
    name = f"ciara_{tag}_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))

    def drop() -> None:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()

    atexit.register(drop)
    settings.database_url = base.set(database=name).render_as_string(hide_password=False)
