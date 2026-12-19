from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings, throwaway_database


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    source_type: Mapped[str] = mapped_column(String(16))
    raw_uri: Mapped[str] = mapped_column(Text)
    row_count: Mapped[int | None] = mapped_column(BigInteger)
    profile_json: Mapped[dict | None] = mapped_column(JSON)  # card of the current snapshot
    raw_profile_json: Mapped[dict | None] = mapped_column(JSON)  # card of the untouched upload
    sensitivity: Mapped[str] = mapped_column(String(24), default="unknown")
    created_at: Mapped[datetime] = mapped_column(default=now)


class Table(Base):
    __tablename__ = "tables"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"))
    name: Mapped[str] = mapped_column(String(255))
    grain: Mapped[str | None] = mapped_column(Text)
    row_count: Mapped[int | None] = mapped_column(BigInteger)
    schema_json: Mapped[dict | None] = mapped_column(JSON)


class Column(Base):
    __tablename__ = "columns"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("tables.id"))
    name: Mapped[str] = mapped_column(String(255))
    physical_type: Mapped[str] = mapped_column(String(64))
    semantic_type: Mapped[str] = mapped_column(String(24), default="unknown")
    role: Mapped[str] = mapped_column(String(24), default="unknown")
    nullable: Mapped[bool] = mapped_column(Boolean, default=True)
    profile_json: Mapped[dict | None] = mapped_column(JSON)
    pii_tags: Mapped[list | None] = mapped_column(JSON)


class Transform(Base):
    """One user-approved cleaning step. Immutable; undo marks it 'undone', replay re-runs the applied chain from raw."""

    __tablename__ = "transforms"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(48))
    args_json: Mapped[dict] = mapped_column(JSON)
    sql: Mapped[str | None] = mapped_column(Text)
    input_uri: Mapped[str] = mapped_column(Text)
    output_uri: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    preview_json: Mapped[dict] = mapped_column(JSON)
    card_json: Mapped[dict] = mapped_column(JSON)
    overrides: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default="applied")  # applied | undone
    approved_by: Mapped[str] = mapped_column(String(64), default="local_user")
    created_at: Mapped[datetime] = mapped_column(default=now)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    plan_json: Mapped[dict | None] = mapped_column(JSON)
    model_id: Mapped[str | None] = mapped_column(String(128))
    seed: Mapped[int | None] = mapped_column(Integer)
    temperature: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    started_at: Mapped[datetime] = mapped_column(default=now)


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(32))
    uri: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    metadata_json: Mapped[dict | None] = mapped_column(JSON)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36))
    text_template: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSON)
    validation_status: Mapped[str] = mapped_column(String(24), default="pending")


class MetricContract(Base):
    __tablename__ = "metric_contracts"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="working")
    formula_ast: Mapped[dict] = mapped_column(JSON)
    source_columns: Mapped[list] = mapped_column(JSON)
    filters: Mapped[list | None] = mapped_column(JSON)
    grain: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(32))
    currency: Mapped[str | None] = mapped_column(String(3))
    time_column: Mapped[str | None] = mapped_column(String(255))
    additivity: Mapped[str | None] = mapped_column(String(16))
    owner: Mapped[str] = mapped_column(String(64), default="local_user")
    change_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Relationship(Base):
    __tablename__ = "relationships"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    left_table_id: Mapped[str] = mapped_column(String(36))
    right_table_id: Mapped[str] = mapped_column(String(36))
    keys: Mapped[list] = mapped_column(JSON)
    cardinality: Mapped[str] = mapped_column(String(16))
    join_type: Mapped[str] = mapped_column(String(8), default="left")
    confidence: Mapped[float] = mapped_column(Float)
    stats_json: Mapped[dict | None] = mapped_column(JSON)  # pre/post rows, unmatched counts
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class ConversationState(Base):
    __tablename__ = "conversation_state"
    analysis_id: Mapped[str] = mapped_column(String(36), primary_key=True)  # the file's id: one saved chat per file
    state: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class ConsentLog(Base):
    __tablename__ = "consent_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(36))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    data_class: Mapped[str] = mapped_column(String(24))
    fields_sent: Mapped[list] = mapped_column(JSON)
    purpose: Mapped[str] = mapped_column(Text)
    user_decision: Mapped[str] = mapped_column(String(128))  # holds the policy text, e.g. "policy: names + stats only (user, 2026-12-10)"
    at: Mapped[datetime] = mapped_column(default=now)


class LineageEvent(Base):
    """Append-only. shortcut: enforced in app code only; REVOKE UPDATE/DELETE on Postgres when migrations land."""

    __tablename__ = "lineage_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(32))
    tool: Mapped[str | None] = mapped_column(String(48))
    args_hash: Mapped[str | None] = mapped_column(String(64))
    input_hashes: Mapped[list | None] = mapped_column(JSON)
    output_hash: Mapped[str | None] = mapped_column(String(64))
    policy_outcome: Mapped[str | None] = mapped_column(String(32))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(default=now)


class RunEvent(Base):
    """State log of one run (an upload's profiling or a plan's life), streamed by GET /api/runs/{id}/events."""

    __tablename__ = "run_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    state: Mapped[str] = mapped_column(String(24))  # queued | profiling | waiting_for_user | running | validating | complete | failed | cancelled
    message: Mapped[str | None] = mapped_column(Text)
    pct: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(default=now)


class Dashboard(Base):
    __tablename__ = "dashboards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    last_refresh_run_id: Mapped[str | None] = mapped_column(String(36))  # an open page follows its events
    created_at: Mapped[datetime] = mapped_column(default=now)


class DashboardTile(Base):
    """A pinned analysis: the approved replay spec, never cached numbers as truth. history holds one entry per run."""

    __tablename__ = "dashboard_tiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dashboard_id: Mapped[str] = mapped_column(ForeignKey("dashboards.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(24))
    spec_json: Mapped[dict] = mapped_column(JSON)
    history: Mapped[list] = mapped_column(JSON, default=list)  # [{run_id, at, status, values, changes, error}]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Connection(Base):
    """A database the user connected in the app. Never the password: that is in Windows Credential Manager, see connections.py."""

    __tablename__ = "connections"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer)
    database: Mapped[str] = mapped_column(String(128))
    user: Mapped[str] = mapped_column(String(128))
    encrypted: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Watch(Base):
    """A dataset follows a local file or folder (plan D3). The mode is the user's one-time answer to replace or append."""

    __tablename__ = "watches"
    dataset_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    path: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))  # file | folder | postgres (D4: path is "source:schema.table")
    mode: Mapped[str] = mapped_column(String(8))  # replace | append
    state_json: Mapped[dict] = mapped_column(JSON, default=dict)  # {"seen": {name: [size, mtime_ns]}, "pending": {...}}
    status: Mapped[str] = mapped_column(String(16), default="watching")  # watching | updated | paused | unchanged | error
    message: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime | None] = mapped_column()
    changed_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=now)


settings.storage_dir.mkdir(parents=True, exist_ok=True)
if settings.throwaway_db:
    throwaway_database(settings.throwaway_db)
engine = create_engine(settings.metadata_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db() -> None:
    """Bring the metadata DB to the latest Alembic revision. New schema changes: `uv run alembic revision --autogenerate -m ...`."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings.metadata_url)
    names = set(inspect(engine).get_table_names())
    if "datasets" in names and "alembic_version" not in names:
        command.stamp(cfg, "796caf836b62")  # a DB made by the old create_all already has the initial schema
    command.upgrade(cfg, "head")
    upgrade_cards()


def upgrade_cards() -> None:
    """Data cards saved before the column rules changed are read again once. The file and its figures stay as they are."""
    from .engine.semantics import upgrade_card

    with SessionLocal() as db:
        for row, fields in [*((d, ("profile_json", "raw_profile_json")) for d in db.query(Dataset)), *((t, ("card_json",)) for t in db.query(Transform))]:
            for f in fields:
                if new := upgrade_card(getattr(row, f) or {"stage": "none"}):
                    setattr(row, f, new)
        db.commit()


def get_session():
    with SessionLocal() as s:
        yield s
