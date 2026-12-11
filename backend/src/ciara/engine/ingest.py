"""Store uploads immutably. Validation here is a trust boundary: user files are untrusted."""

import hashlib
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

ALLOWED = {".csv": "csv", ".tsv": "csv", ".txt": "csv", ".xlsx": "xlsx", ".parquet": "parquet", ".json": "json"}
MAGIC = {"xlsx": b"PK\x03\x04", "parquet": b"PAR1"}
MAX_ZIP_RATIO = 100  # xlsx is a zip: reject zip bombs


def fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def safe_display_name(name: str) -> str:
    # Client filename is shown only, never used as a path.
    return re.sub(r"[^\w.\- ()]", "_", Path(name or "upload").name)[:200]


async def store_upload(file: UploadFile, raw_dir: Path, max_bytes: int) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise fail(415, "UPLOAD_TYPE_REJECTED", f"Allowed types: {', '.join(sorted(ALLOWED))}")
    kind = ALLOWED[ext]
    raw_dir.mkdir(parents=True, exist_ok=True)
    tmp = raw_dir / f"{uuid.uuid4()}.part"
    h, size, head = hashlib.sha256(), 0, b""
    try:
        with tmp.open("wb") as out:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > max_bytes:
                    raise fail(413, "UPLOAD_TOO_LARGE", f"File is over {max_bytes // 2**20} MB")
                if not head:
                    head = chunk[:8]
                h.update(chunk)
                out.write(chunk)
        if kind in MAGIC and not head.startswith(MAGIC[kind]):
            raise fail(415, "UPLOAD_TYPE_REJECTED", "File content does not match its extension")
        if kind == "xlsx":
            check_zip(tmp, size)
        sha = h.hexdigest()
        final = raw_dir / f"{sha}{ext}"
        if final.exists():
            tmp.unlink()
        else:
            tmp.replace(final)
        final.chmod(0o444)  # raw input is immutable
        return {"sha256": sha, "path": final, "kind": kind, "size": size, "filename": safe_display_name(file.filename)}
    finally:
        tmp.unlink(missing_ok=True)


class _LocalFile:
    """store_upload's file interface over a local file, so a watched file gets the same checks as an upload."""

    def __init__(self, f, name: str):
        self.f, self.filename = f, name

    async def read(self, n: int) -> bytes:
        return self.f.read(n)


def store_local(src: Path, raw_dir: Path, max_bytes: int) -> dict:
    """Copy a local file into the immutable raw store. Call it from a worker thread (it runs its own event loop)."""
    import asyncio
    with src.open("rb") as f:
        return asyncio.run(store_upload(_LocalFile(f, src.name), raw_dir, max_bytes))


def check_zip(path: Path, size: int) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            unpacked = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        raise fail(415, "UPLOAD_TYPE_REJECTED", "Not a valid .xlsx file")
    if unpacked > size * MAX_ZIP_RATIO:
        raise fail(413, "UPLOAD_ARCHIVE_BOMB", "Workbook expands too much to open safely")
