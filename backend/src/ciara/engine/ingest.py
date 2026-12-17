"""Store uploads immutably. Validation here is a trust boundary: user files are untrusted."""

import hashlib
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

ALLOWED = {".csv": "csv", ".tsv": "csv", ".txt": "csv", ".xlsx": "xlsx", ".parquet": "parquet", ".json": "json"}
MAGIC = {"xlsx": b"PK\x03\x04", "parquet": b"PAR1", "zip": b"PK\x03\x04"}
MAX_ZIP_RATIO = 100  # xlsx is a zip: reject zip bombs


def fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def safe_display_name(name: str) -> str:
    # Client filename is shown only, never used as a path.
    return re.sub(r"[^\w.\- ()]", "_", Path(name or "upload").name)[:200]


async def store_upload(file: UploadFile, raw_dir: Path, max_bytes: int) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED and ext != ".zip":
        raise fail(415, "UPLOAD_TYPE_REJECTED", f"Allowed types: {', '.join(sorted(ALLOWED))}, or a .zip of them")
    kind = ALLOWED.get(ext, "zip")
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
        if kind in ("xlsx", "zip"):
            check_zip(tmp, size)
        sha = h.hexdigest()
        final = raw_dir / f"{sha}{ext}"
        if final.exists():
            tmp.unlink()
        else:
            tmp.replace(final)
        final.chmod(0o444)  # raw input is immutable
        out = {"sha256": sha, "path": final, "kind": kind, "size": size, "filename": safe_display_name(file.filename)}
        return {**out, **unzip_data(final, max_bytes)} if kind == "zip" else out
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


def unzip_data(zpath: Path, max_bytes: int) -> dict:
    """W0 (Citi Bike): a .zip of data files. One member is read as itself; several CSV parts with the same header line
    are stacked into one CSV. Member names are never used as paths: the output is named by the zip's SHA-256, next to it.
    The zip itself stays as the immutable raw upload."""
    with zipfile.ZipFile(zpath) as z:
        members = [i for i in z.infolist() if not i.is_dir() and not Path(i.filename).name.startswith(".") and "__MACOSX" not in i.filename]
        exts = {Path(i.filename).suffix.lower() for i in members}
        if not members or not exts <= set(ALLOWED):
            raise fail(415, "UPLOAD_TYPE_REJECTED", f"A .zip may hold only {', '.join(sorted(ALLOWED))} files")
        if sum(i.file_size for i in members) > max_bytes:
            raise fail(413, "UPLOAD_TOO_LARGE", f"The zip unpacks to over {max_bytes // 2**20} MB")
        kinds = {ALLOWED[e] for e in exts}
        if len(members) > 1 and kinds != {"csv"}:
            raise fail(415, "ZIP_MEMBERS_DIFFER", "A zip with several files must hold CSV parts with the same columns; upload the files one by one and combine them in Links.")
        ext = ".csv" if len(members) > 1 else Path(members[0].filename).suffix.lower()
        out = zpath.with_name(f"{zpath.stem}.unzipped{ext}")
        if not out.exists():
            heads = []
            for i in members:
                with z.open(i) as f:
                    heads.append(f.readline().rstrip(b"\r\n"))
            if len(members) > 1 and len(set(heads)) > 1:
                raise fail(415, "ZIP_MEMBERS_DIFFER", "The CSV files in this zip have different columns; upload them one by one and combine them in Links.")
            tmp = out.with_suffix(".part")
            with tmp.open("wb") as dst:
                for n, i in enumerate(sorted(members, key=lambda m: m.filename)):
                    with z.open(i) as f:
                        if n:
                            f.readline()  # the shared header is written once
                        last = b"\n"
                        while chunk := f.read(1 << 20):
                            dst.write(chunk)
                            last = chunk[-1:]
                        if last != b"\n":
                            dst.write(b"\n")
            tmp.replace(out)
            out.chmod(0o444)
    if ALLOWED[ext] == "xlsx":
        check_zip(out, out.stat().st_size)  # a workbook inside the zip gets the same bomb check
    return {"path": out, "kind": ALLOWED[ext], "zip_members": sorted(Path(i.filename).name for i in members)}


def check_zip(path: Path, size: int) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            unpacked = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        raise fail(415, "UPLOAD_TYPE_REJECTED", "Not a valid .xlsx or .zip file")
    if unpacked > size * MAX_ZIP_RATIO:
        raise fail(413, "UPLOAD_ARCHIVE_BOMB", "Workbook expands too much to open safely")
