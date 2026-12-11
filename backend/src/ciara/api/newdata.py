"""New data for an existing dataset: replace it, or append with a duplicate-row check; the user picks each time.

The result is a new immutable raw version (SHA-256, under storage/raw). The approved cleaning steps replay on it; the
old chain stays as 'superseded' for the audit trail. Dashboard tiles on the dataset then refresh by themselves, unless
something needs a person first (a pause): then they wait for an explicit Refresh."""

import hashlib
import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path

import duckdb
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Dashboard, DashboardTile, Dataset, LineageEvent, SessionLocal, Transform, get_session, now
from ..engine.ingest import store_upload
from ..engine.pii import is_personal
from ..engine.profile import open_table, profile_file, qi, sql_str
from ..engine.transforms import TransformError, apply
from .dashboards import default_dashboard, refresh_tiles
from .runs import emit
from .transforms import applied, dataset_or_404, summary

router = APIRouter(prefix="/api/datasets/{dataset_id}/new-data", tags=["new data"])

ROW_JUMP = 0.5  # row count moving more than ±50% pauses the refresh (user default, 2026-12-11)
MODES = ("replace", "append")


class NewDataRequest(BaseModel):
    upload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # from the preview; also blocks path tricks
    mode: str = Field(pattern=r"^(replace|append)$")


def err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def types(card: dict) -> dict[str, str]:
    return {c["name"]: c["physical_type"] for c in card["columns"]}


def tile_columns(spec: dict, card: dict) -> set[str]:
    """Columns a tile depends on. shortcut: word match over its spec plus metric columns and date columns; it can
    over-match (a safe extra pause), and misses only a column the spec never names. Store the engine's column list per run if this proves noisy."""
    text = json.dumps({k: spec.get(k) for k in ("action", "args")}).lower()
    word = lambda w: re.search(rf"(?<![a-z0-9_]){re.escape(w.lower())}(?![a-z0-9_])", text)
    cols = {c["name"] for c in card["columns"] if word(c["name"])}
    for m in card.get("candidate_metrics", []):
        if word(m["id"]) or any(word(s) for s in m.get("say", [])):
            cols |= set(m.get("columns", []))
    cols |= {c["name"] for c in card["columns"] if c["role"] == "timestamp"}
    return cols


def build_version(ds: Dataset, upload: Path, kind: str, up_card: dict, mode: str, work: Path, keep: bool) -> tuple[Path, str, dict, dict]:
    """(path, sha256, raw card, row counts) of the new raw version. Append = current raw + upload rows not already in it."""
    if mode == "replace":
        return upload, upload.stem, up_card, {"duplicates": 0, "added": up_card["row_count"]}
    old = ds.raw_profile_json
    r = old["reader"]
    # Two CSVs stay a CSV of the text as written: cleaning steps re-read that raw text (t_raw), so they replay the same way.
    out_kind = "csv" if r["kind"] == "csv" and kind == "csv" else "parquet"
    o, n = ("o_raw", "n_raw") if out_kind == "csv" else ("o", "n")
    cols = ", ".join(qi(c["name"]) for c in old["columns"])
    out = work / f"combined.{out_kind}"
    derived = settings.storage_dir / "derived"
    with duckdb.connect() as con:
        open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, name="o")
        open_table(con, upload, kind, derived, check_rows=False, name="n")
        # EXCEPT ALL: rows already in the current data are dropped once each; identical rows that are new both stay
        con.execute(f"CREATE TEMP TABLE fresh AS SELECT {cols} FROM {n} EXCEPT ALL SELECT {cols} FROM {o}")
        added = con.execute("SELECT count(*) FROM fresh").fetchone()[0]
        fmt = "FORMAT csv, HEADER" if out_kind == "csv" else "FORMAT parquet"
        con.execute(f"COPY (SELECT {cols} FROM {o} UNION ALL SELECT * FROM fresh) TO {sql_str(out)} ({fmt})")
    with out.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    if keep:  # raw/, not derived/: retention never removes a version
        final = settings.storage_dir / "raw" / f"{sha}.{out_kind}"
        if final.exists():
            out.unlink()
        else:
            shutil.move(out, final)
            final.chmod(0o444)
        out = final
    return out, sha, profile_file(out, out_kind, derived), {"duplicates": up_card["row_count"] - added, "added": added}


def prepare(db: Session, ds: Dataset, upload: Path, kind: str, mode: str, work: Path, snapshot, keep: bool) -> dict:
    """Everything the user sees before deciding, and what apply commits. `snapshot(i)` is where replayed step i is written;
    keep=False (preview) leaves every output in `work`."""
    if mode not in MODES:
        raise err(422, "INVALID_ARGUMENTS", "mode is replace or append")
    if "workbook" in ds.raw_profile_json or kind == "xlsx":
        raise err(422, "NEW_DATA_UNSUPPORTED", "New data for Excel workbooks is not supported yet; upload a CSV export.")  # shortcut: CSV/Parquet/JSON only
    up_sha = upload.stem  # store_upload names a raw file by its SHA-256
    if up_sha == ds.sha256:
        raise err(409, "NO_NEW_DATA", "This file is the same as the current data.")
    derived = settings.storage_dir / "derived"
    up_card = profile_file(upload, kind, derived)
    old_t, new_t = types(ds.raw_profile_json), types(up_card)
    columns = {"missing": [c for c in old_t if c not in new_t], "added": [c for c in new_t if c not in old_t],
               "retyped": [{"column": c, "was": old_t[c], "now": new_t[c]} for c in old_t if c in new_t and old_t[c] != new_t[c]]}
    if mode == "append" and (columns["missing"] or columns["added"]):
        raise err(422, "SIGNATURE_MISMATCH", "To append, the new file needs the same columns. Missing: " + (", ".join(columns["missing"]) or "none")
                  + "; extra: " + (", ".join(columns["added"]) or "none") + ". Use replace instead, or fix the file.")
    path, sha, raw_card, counts = build_version(ds, upload, kind, up_card, mode, work, keep)

    pauses, card, steps, replay_error = [], raw_card, [], None
    for i, t in enumerate(applied(db, ds.id)):
        try:
            res = apply(t.operation, t.args_json, card, derived, snapshot(i), t.overrides, has_applied=i > 0)
        except (TransformError, ValueError, duckdb.Error) as e:
            msg = e.message if isinstance(e, TransformError) else str(e)[:300]
            replay_error = {"seq": t.seq, "operation": t.operation, "message": msg}
            pauses.append({"code": "REPLAY_FAILED", "message": f"Cleaning step {t.seq} ({t.operation.replace('_', ' ')}) fails on the new data: {msg}"})
            break
        steps.append((t, res, card["reader"]["read_path"]))
        card = res["card"]

    old_rows, new_rows = ds.row_count or 0, card["row_count"]
    if old_rows and abs(new_rows - old_rows) / old_rows > ROW_JUMP:
        pauses.append({"code": "ROW_COUNT_JUMP", "message": f"Rows go from {old_rows:,} to {new_rows:,} (more than ±{ROW_JUMP:.0%})."})
    was_personal = {c["name"] for c in ds.raw_profile_json["columns"] if is_personal(c)}
    for c in raw_card["columns"]:
        if is_personal(c) and c["name"] not in was_personal:
            pauses.append({"code": "NEW_PERSONAL_COLUMN", "message": f"'{c['name']}' looks personal in the new data."})
    cur_t, fin_t = types(ds.profile_json), types(card)
    for tile in db.scalars(select(DashboardTile).where(DashboardTile.dataset_id == ds.id)):
        for c in sorted(tile_columns(tile.spec_json, ds.profile_json)):
            if c in cur_t and c not in fin_t:
                pauses.append({"code": "TILE_COLUMN_MISSING", "message": f"Tile '{tile.title}' uses '{c}', which the new data does not have."})
            elif c in cur_t and fin_t[c] != cur_t[c]:
                pauses.append({"code": "TILE_COLUMN_RETYPED", "message": f"Tile '{tile.title}' uses '{c}', now {fin_t[c]} (was {cur_t[c]})."})
    return {"mode": mode, "upload_sha256": up_sha, "version_sha256": sha, "path": path, "raw_card": raw_card, "card": card, "steps": steps,
            "rows": {"current": old_rows, "upload": up_card["row_count"], "duplicates": counts["duplicates"], "added": counts["added"], "after": new_rows},
            "columns": columns, "pauses": pauses, "blocked": replay_error is not None, "replay_error": replay_error}


def public(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in ("path", "raw_card", "card", "steps")}


def stored_upload(sha: str) -> tuple[Path, str]:
    from ..engine.ingest import ALLOWED
    hits = [p for p in (settings.storage_dir / "raw").glob(f"{sha}.*") if p.suffix.lower() in ALLOWED]
    if not hits:
        raise err(404, "NOT_FOUND", "Preview this file first.")
    return hits[0], ALLOWED[hits[0].suffix.lower()]


@router.post("/preview")
async def preview_new_data(dataset_id: str, file: UploadFile = File(...), mode: str = Form(...), db: Session = Depends(get_session)):
    """Store the upload (immutable) and show what replace or append would do. Nothing changes until apply.
    shortcut: profiling runs on the event loop and apply repeats it; move both to a worker thread if big files stall the app."""
    ds = dataset_or_404(db, dataset_id)
    stored = await store_upload(file, settings.storage_dir / "raw", settings.max_upload_mb * 2**20)
    with tempfile.TemporaryDirectory() as work:
        w = Path(work)
        return public(prepare(db, ds, stored["path"], stored["kind"], mode, w, lambda i: w / f"step_{i}.parquet", keep=False))


@router.post("")
def apply_new_data(dataset_id: str, req: NewDataRequest, background: BackgroundTasks, db: Session = Depends(get_session)):
    ds = dataset_or_404(db, dataset_id)
    upload, kind = stored_upload(req.upload_sha256)
    out = commit_new_data(db, ds, upload, kind, req.mode, "approved_by_user")
    if out["refresh_run_id"]:
        background.add_task(refresh_in_background, ds.id, out["refresh_run_id"])
    return out


def commit_new_data(db: Session, ds: Dataset, upload: Path, kind: str, mode: str, outcome: str) -> dict:
    """Make the new version live, replay the cleaning chain and mark or queue the tile refresh. The caller runs the refresh."""
    seq0 = max((t.seq for t in db.scalars(select(Transform).where(Transform.dataset_id == ds.id))), default=0) + 1
    snaps = settings.storage_dir / "snapshots" / ds.id
    with tempfile.TemporaryDirectory() as work:
        p = prepare(db, ds, upload, kind, mode, Path(work), lambda i: snaps / f"{seq0 + i:04d}.parquet", keep=True)
    if p["blocked"]:
        raise err(422, "REPLAY_FAILED", p["pauses"][0]["message"] + " Undo or change that step first; nothing was changed.")
    if mode == "append" and not p["rows"]["added"]:  # no new version, lineage event or refresh for zero new rows
        raise err(409, "NO_NEW_DATA", "Every row is already in the current data.")
    old_sha = ds.sha256
    for t in applied(db, ds.id):
        t.status = "superseded"  # kept for the audit trail; undo works on the replayed chain
    new_steps = []
    for i, (t, res, input_uri) in enumerate(p["steps"]):
        n = Transform(id=str(uuid.uuid4()), dataset_id=ds.id, seq=seq0 + i, operation=t.operation, args_json=res["preview"]["args"],
                      sql=res["preview"]["sql"], input_uri=input_uri, output_uri=res["card"]["reader"]["read_path"],
                      content_hash=res["content_hash"], preview_json=res["preview"], card_json=res["card"], overrides=t.overrides)
        db.add(n)
        new_steps.append(n)
    ds.sha256, ds.raw_uri, ds.source_type = p["version_sha256"], str(p["path"]), p["raw_card"]["reader"]["kind"]
    ds.raw_profile_json, ds.profile_json, ds.row_count = p["raw_card"], p["card"], p["card"]["row_count"]
    db.add(LineageEvent(kind="new_data", tool=mode, input_hashes=[old_sha, p["upload_sha256"]], output_hash=p["version_sha256"],
                        policy_outcome=outcome))
    tiles = list(db.scalars(select(DashboardTile).where(DashboardTile.dataset_id == ds.id).order_by(DashboardTile.created_at)))
    refresh_run = None
    if tiles and p["pauses"]:
        for t in tiles:  # the dashboard shows why it did not refresh; its Refresh button is the "go ahead"
            t.history = [*t.history, {"run_id": None, "status": "paused", "values": {}, "changes": None, "at": now().isoformat(),
                                      "error": {"code": p["pauses"][0]["code"], "message": " ".join(x["message"] for x in p["pauses"])}}]
    elif tiles:
        refresh_run = str(uuid.uuid4())
        default_dashboard(db).last_refresh_run_id = refresh_run
    db.commit()
    if refresh_run:  # after the commit: emit writes in its own session, and SQLite allows one writer
        emit(refresh_run, "queued", f"New data for {ds.filename}: refreshing {len(tiles)} tile(s)")
    return {**public(p), "profile": p["card"], "transforms": [summary(t) for t in new_steps], "refresh_run_id": refresh_run}


def refresh_in_background(dataset_id: str, run_id: str) -> None:
    with SessionLocal() as db:
        tiles = list(db.scalars(select(DashboardTile).where(DashboardTile.dataset_id == dataset_id).order_by(DashboardTile.created_at)))
        refresh_tiles(db, db.scalars(select(Dashboard).order_by(Dashboard.created_at)).first(), tiles, run_id)
