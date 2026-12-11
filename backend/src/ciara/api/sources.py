"""Database sources (plan D4): list the names from DB_SOURCES, list a source's tables, and import a table as a dataset
that then follows it (a 'postgres' watch, checked by the D3 poller). URLs never leave the engine."""

import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dataset, Watch, get_session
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
def list_sources():
    return sorted(settings.db_sources)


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
