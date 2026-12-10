from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]  # D:\Ciara (repo root holds .env)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres@localhost:5432/ciara"
    storage_dir: Path = ROOT / "backend" / "storage"
    max_upload_mb: int = 2048
    cors_origins: list[str] = ["http://localhost:5180", "http://127.0.0.1:5180"]

    llm_provider: str = "groq"  # groq | gemini | ollama
    groq_api_key: str | None = None
    google_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    # Picked by the planner benchmark in gap_research.md §6.
    model_plan: str = "openai/gpt-oss-120b"
    model_plan_fallback: str = "gemini-3.5-flash"
    model_local: str = "qwen2.5-coder:7b"
    model_narrate: str = "llama3.2"


settings = Settings()
