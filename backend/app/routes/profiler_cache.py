# routers/_profiler_cache.py
#
# Shared in-memory profiler cache.
# All routers import get_profiler / set_profiler / remove_profiler from here
# so there is one single Dict, not one per file.

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text as sql_text
from typing import Dict

from app.services.file_parser import read_csv, read_excel
from app.services.ETL.data_profiler import DataProfiler
from app.db import crud

# ── In-memory cache: session_id → DataProfiler ───────────────────────────────
_profilers: Dict[str, DataProfiler] = {}


def set_profiler(session_id: str, profiler: DataProfiler) -> None:
    _profilers[session_id] = profiler


def remove_profiler(session_id: str) -> None:
    _profilers.pop(session_id, None)


def bytes_to_df(file_binary: bytes, filename: str):
    """Parse raw bytes into a DataFrame. Tries both CSV and Excel regardless of extension."""
    if not file_binary:
        raise ValueError("file_binary is empty or None")

    errors = []
    if filename.lower().endswith(".csv"):
        order = [read_csv, read_excel]
    else:
        order = [read_excel, read_csv]

    for parser in order:
        try:
            return parser(file_binary)
        except Exception as exc:
            errors.append(f"{parser.__name__}: {exc}")

    raise ValueError(
        f"Could not parse '{filename}' as CSV or Excel. "
        f"Errors: {'; '.join(errors)}"
    )


def get_profiler(session_id: str, db: Session) -> DataProfiler:
    """
    Return the cached profiler for this session.
    If it has been evicted (e.g. after a server restart), rebuild it
    from the file binary stored in the database.
    Falls back to original_file_binary when file_binary fails.

    Uses raw SQL to avoid DetachedInstanceError — the ORM-level file cache
    returns objects bound to a previous request's Session, and accessing
    lazy-loaded BLOB columns on a detached object raises DetachedInstanceError.
    """
    if session_id in _profilers:
        return _profilers[session_id]

    row = db.execute(
        sql_text(
            "SELECT file_name, file_binary, original_file_binary "
            "FROM files WHERE session_id = :sid LIMIT 1"
        ),
        {"sid": session_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=404, detail="Session not found")

    file_name = row["file_name"] or ""
    df = None
    last_error = None
    for binary in [row["file_binary"], row["original_file_binary"]]:
        if not binary:
            continue
        try:
            df = bytes_to_df(bytes(binary), file_name)
            break
        except Exception as exc:
            last_error = exc

    if df is None:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Could not parse stored file for session {session_id}. "
                f"Please re-upload your file. ({last_error})"
            ),
        )

    try:
        profiler = DataProfiler(df)
        _profilers[session_id] = profiler
        return profiler
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to rebuild profiler for session {session_id}: {exc}",
        )
