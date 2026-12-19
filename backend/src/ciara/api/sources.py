"""Database sources (plan D4, X6d): connections saved in the app and the names from DB_SOURCES. Test, save, edit and remove one, list a source's tables, and import a table as a dataset
that then follows it (a 'postgres' watch, checked by the D3 poller). Passwords and URLs never leave the backend."""

import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from .. import connections
from ..db import Connection, Dataset, Watch, get_session
from ..engine import dbsource
from ..engine.ingest import store_local
from ..engine.profile import profile_file
from .newdata import err
from .watch import view

router = APIRouter(prefix="/api/sources", tags=["sources"])


class ImportRequest(BaseModel):
    table: str = Field(min_length=1, max_length=200)
    mode: str = Field(pattern=r"^(replace|append)$")


def fail(e: dbsource.SourceError):
    return err(404 if e.code.endswith("NOT_FOUND") else 422, e.code, e.message)


@router.get("")
def list_sources(db: Session = Depends(get_session)):
    return sorted({*settings.db_sources, *db.scalars(select(Connection.name))})


class ConnectionForm(BaseModel):
    """Every field has a default, so a missing one is answered by check() and not by an error that repeats the whole form, password included."""
    name: str = ""
    host: str = ""
    port: int = 5432
    database: str = ""
    user: str = ""
    password: SecretStr = SecretStr("")
    encrypted: bool = True  # False is the user's own choice in the form


def card(c: Connection) -> dict:
    return {"name": c.name, "host": c.host, "port": c.port, "database": c.database, "user": c.user, "encrypted": c.encrypted}


def checked(form: ConnectionForm, old: Connection | None) -> dict:
    """The login to use. A saved password is used again only for the same server and user, so an edit cannot send it somewhere else."""
    f = form.model_copy(update={k: getattr(form, k).strip() for k in ("name", "host", "database", "user")})
    for k in ("name", "host", "database", "user"):
        setattr(form, k, getattr(f, k))
    try:
        connections.check(f.name, f.host, f.port, f.database, f.user)
    except connections.ConnectionProblem as e:
        raise err(422, "CONNECTION_INVALID", e.message)
    secret = f.password.get_secret_value()
    if not secret and old:
        if (old.host, old.port, old.user, old.encrypted) != (f.host, f.port, f.user, f.encrypted):
            raise err(422, "PASSWORD_NEEDED", "Type the password again: the server, the user or the encryption changed.")
        secret = connections.get_password(old.name) or ""
    return connections.login(f.host, f.port, f.database, f.user, secret, f.encrypted)


@router.get("/saved")
def saved_connections(db: Session = Depends(get_session)):
    """Never the password, and never whether there is one to read."""
    return [card(c) for c in db.scalars(select(Connection).order_by(Connection.name))]


@router.post("/test")
def test_connection(form: ConnectionForm, db: Session = Depends(get_session)):
    """Connect once, read-only, and count the tables. Nothing is saved."""
    login = checked(form, db.get(Connection, form.name.strip()))
    try:
        return {"ok": True, "tables": len(dbsource.tables(form.name, login))}
    except dbsource.SourceError as e:
        raise fail(e)


@router.put("/saved/{name}")
def save_connection(name: str, form: ConnectionForm, db: Session = Depends(get_session)):
    """Add a connection or change one. Its name stays: imported files follow it by name."""
    old = db.get(Connection, name)
    if name != form.name.strip():
        raise err(422, "CONNECTION_INVALID", "The name cannot change after saving. Add a new connection instead.")
    login = checked(form, old)
    try:
        if form.password.get_secret_value() or not old:
            connections.set_password(form.name, login["password"])
    except connections.ConnectionProblem as e:
        raise err(500, "PASSWORD_NOT_SAVED", e.message)
    c = old or Connection(name=form.name)
    c.host, c.port, c.database, c.user, c.encrypted = form.host, form.port, form.database, form.user, form.encrypted
    db.add(c)
    db.commit()
    return card(c)


@router.delete("/saved/{name}")
def remove_connection(name: str, db: Session = Depends(get_session)):
    """Forget the connection and its password. Files imported from it stay as they are and stop following their table."""
    c = db.get(Connection, name)
    if not c:
        raise err(404, "NOT_FOUND", "No saved connection with that name.")
    followed = [w for w in db.scalars(select(Watch).where(Watch.kind == "postgres")) if w.path.split(":", 1)[0] == name]
    for w in [*followed, c]:
        db.delete(w)
    db.commit()
    connections.drop_password(name)
    return {"removed": name, "stopped": len(followed)}


@router.get("/{source}/tables")
def list_tables(source: str):
    try:
        return dbsource.tables(source)
    except dbsource.SourceError as e:
        raise fail(e)


@router.post("/{source}/import")
def import_table(source: str, req: ImportRequest, db: Session = Depends(get_session)):
    """First snapshot becomes the dataset's raw version; later changes come through the watch in the chosen mode."""
    with tempfile.TemporaryDirectory() as work:
        try:
            snap = dbsource.snapshot(source, req.table, Path(work))
        except dbsource.SourceError as e:
            raise fail(e)
        stored = store_local(snap["path"], settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
    card = profile_file(stored["path"], "parquet")
    ds = Dataset(id=str(uuid.uuid4()), sha256=stored["sha256"], filename=stored["filename"], source_type="parquet", raw_uri=str(stored["path"]),
                 row_count=card["row_count"], profile_json=card, raw_profile_json=card)
    w = Watch(dataset_id=ds.id, path=f"{source}:{snap['table']}", kind="postgres", mode=req.mode, state_json={"sha256": snap["sha256"]})
    db.add_all([ds, w])
    db.commit()
    return {"id": ds.id, "filename": ds.filename, "row_count": ds.row_count, "profile": card, "watch": view(w)}
