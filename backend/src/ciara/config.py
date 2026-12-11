from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]  # D:\Ciara (repo root holds .env)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    storage_dir: Path = ROOT / "backend" / "storage"
    # SQLite metadata for now (decision P0c). DATABASE_URL (Postgres) is read only when we switch.
    metadata_url: str = f"sqlite:///{(ROOT / 'backend' / 'storage' / 'ciara.db').as_posix()}"
    database_url: str | None = None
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


settings = Settings()
