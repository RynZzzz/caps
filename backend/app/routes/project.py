# routes/project.py
#
# Delta-based dictionary approach for Applied Steps.
# Each cleaning action is stored as a step dict in sessions.applied_steps.
# On every mutation the backend replays the full chain from original_file_binary
# so the working file_binary always reflects the current step list.

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text as sql_text
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
import pandas as pd
import numpy as np
from io import BytesIO
import hashlib, json, logging
from collections import OrderedDict
from threading import Lock


# ──────────────────────────── IN-MEMORY DF CACHE ─────────────────────────────
# Avoids re-deserializing file_binary from the DB on every get_project call.
# Keyed by session_id; validated by a fingerprint of the current step list.
# LRU eviction keeps at most _DF_CACHE_MAX sessions in memory at once.

_DF_CACHE_MAX = 15

class _DFCache:
    def __init__(self, maxsize: int = _DF_CACHE_MAX):
        self._store: OrderedDict = OrderedDict()        # session_id → {df, fp}
        self._step_store: OrderedDict = OrderedDict()   # (session_id, step_index) → {df, prefix_fp}
        self._maxsize = maxsize
        self._step_maxsize = maxsize * 8
        self._lock = Lock()

    def _fp(self, steps: List[Dict]) -> str:
        return hashlib.md5(
            json.dumps(steps, sort_keys=True, default=str).encode()
        ).hexdigest()

    # ── current state (used by get_project) ───────────────────────────────────

    def put(self, session_id: str, df: pd.DataFrame, steps: List[Dict]) -> None:
        fp = self._fp(steps)
        with self._lock:
            self._store.pop(session_id, None)
            if len(self._store) >= self._maxsize:
                self._store.popitem(last=False)
            self._store[session_id] = {"df": df.copy(), "fp": fp}

    def get(self, session_id: str, steps: List[Dict]) -> Optional[pd.DataFrame]:
        fp = self._fp(steps)
        with self._lock:
            entry = self._store.get(session_id)
            if entry and entry["fp"] == fp:
                self._store.move_to_end(session_id)
                return entry["df"]
        return None

    # ── step previews (used by preview_at_step) ───────────────────────────────
    # Keyed by prefix of steps up to step_index so adding steps at the end
    # does NOT invalidate earlier previews.

    def put_step(self, session_id: str, step_index: int, df: pd.DataFrame, steps_prefix: List[Dict]) -> None:
        key = (session_id, step_index)
        fp = self._fp(steps_prefix)
        with self._lock:
            self._step_store.pop(key, None)
            if len(self._step_store) >= self._step_maxsize:
                self._step_store.popitem(last=False)
            self._step_store[key] = {"df": df.copy(), "fp": fp}

    def get_step(self, session_id: str, step_index: int, steps_prefix: List[Dict]) -> Optional[pd.DataFrame]:
        key = (session_id, step_index)
        fp = self._fp(steps_prefix)
        with self._lock:
            entry = self._step_store.get(key)
            if entry and entry["fp"] == fp:
                self._step_store.move_to_end(key)
                return entry["df"]
        return None

    def invalidate(self, session_id: str) -> None:
        with self._lock:
            self._store.pop(session_id, None)
            to_del = [k for k in self._step_store if k[0] == session_id]
            for k in to_del:
                del self._step_store[k]


_df_cache = _DFCache()

from app.db.connection import get_db
from app.db import crud
from app.db.crud import invalidate_session_caches
from app.routes.profiler_cache import bytes_to_df, set_profiler, remove_profiler
from app.routes.logs import invalidate_logs_cache
from app.services.ETL.data_profiler import DataProfiler
from app.services.ETL.Cleaning import (
    handle_missing_values,
    handle_outliers,
    handle_duplicates,
    handle_type_inconsistencies,
    MissingValueConfig,
    OutlierConfig,
    DuplicateConfig,
    TypeInconsistencyConfig,
)
from app.utils.helpers import sanitize_data

router = APIRouter(prefix="/api/project", tags=["Project"])


# ──────────────────────────── MODELS ─────────────────────────────────────────

class StepRequest(BaseModel):
    step: Dict[str, Any]
    user_id: Optional[str] = None
    file_id: Optional[int] = None


class StepUpdateRequest(BaseModel):
    step: Dict[str, Any]


# ──────────────────────────── REPLAY ENGINE ──────────────────────────────────

def _df_to_bytes(df: pd.DataFrame, filename: str) -> bytes:
    buf = BytesIO()
    if filename.lower().endswith(".csv"):
        df.to_csv(buf, index=False)
    else:
        df.to_excel(buf, index=False, engine="openpyxl")
    return buf.getvalue()


def _restore_dtypes(df: pd.DataFrame, original_dtypes: Dict[str, Any]) -> pd.DataFrame:
    """
    After a cleaning step, coerce columns that degraded back to their original
    numeric dtype.  Text columns are intentionally left alone.
    Handles two cases:
      1. numeric → object  (e.g. fillna with mixed types)
      2. integer → float   (e.g. .loc assignment with float bound)
    """
    for col, orig_dtype in original_dtypes.items():
        if col not in df.columns:
            continue
        current_dtype = df[col].dtype
        if current_dtype == orig_dtype:
            continue

        # Case 1: was numeric, now object — try to coerce back to numeric
        if pd.api.types.is_object_dtype(current_dtype) and pd.api.types.is_numeric_dtype(orig_dtype):
            try:
                coerced = pd.to_numeric(df[col], errors="coerce")
                if coerced.isna().all():
                    continue
                if pd.api.types.is_integer_dtype(orig_dtype):
                    df[col] = coerced.round().astype("Int64")
                else:
                    df[col] = coerced
            except Exception:
                pass

        # Case 2: was integer, now float — restore to nullable integer when safe
        elif pd.api.types.is_integer_dtype(orig_dtype) and pd.api.types.is_float_dtype(current_dtype):
            try:
                coerced = pd.to_numeric(df[col], errors="coerce")
                if not coerced.isna().all():
                    df[col] = coerced.round().astype("Int64")
            except Exception:
                pass
    return df


def _apply_step(df: pd.DataFrame, step: Dict[str, Any]) -> pd.DataFrame:
    """Apply a single step dict to a DataFrame. Returns the transformed DataFrame."""
    step_type = step.get("type")
    payload = step.get("payload") or {}
    # Snapshot dtypes so we can restore numeric columns that cleaning upcasts to object
    original_dtypes = {col: df[col].dtype for col in df.columns}

    if step_type == "impute":
        strategy = payload.get("strategy", "mode")
        # Normalise frontend strategy names → MissingValueConfig.method literals
        _impute_map = {
            "remove_rows": "remove",
            "omit": "remove",
            "knn_impute": "knn",
        }
        strategy = _impute_map.get(strategy, strategy)
        columns = payload.get("columns") or ([step["column"]] if step.get("column") else [])
        options = payload.get("options") or {}
        if not columns:
            return df
        config = MissingValueConfig(method=strategy, columns=columns, **{
            k: v for k, v in options.items()
            if k in MissingValueConfig.model_fields
        })
        df, _ = handle_missing_values(df, config)

    elif step_type == "outlier":
        strategy = payload.get("strategy", "iqr_cap")
        columns = payload.get("columns") or ([step["column"]] if step.get("column") else [])
        if not columns:
            return df
        # strategy format: "{method}_{action}" e.g. "iqr_cap", "zscore_remove"
        # Special case: "isolation_forest" has no action suffix
        if strategy == "isolation_forest":
            method, action = "isolation_forest", "cap"
        else:
            parts = strategy.split("_", 1)
            method = parts[0] if len(parts) > 0 else "iqr"
            action = parts[1] if len(parts) > 1 else "cap"
        config = OutlierConfig(method=method, action=action, columns=columns)
        df, _ = handle_outliers(df, config)

    elif step_type == "duplicates":
        strategy = payload.get("strategy", "mark")
        columns = payload.get("columns")
        # map frontend strategy names to DuplicateConfig action
        action_map = {
            "mark": "mark_only",
            "remove": "remove_all",
            "keep_first": "keep_first",
            "keep_last": "keep_last",
            "mark_only": "mark_only",
            "remove_all": "remove_all",
        }
        action = action_map.get(strategy, "mark_only")
        config = DuplicateConfig(action=action, subset_columns=columns or None)
        df, _ = handle_duplicates(df, config)

    elif step_type == "type_inconsistency":
        columns = payload.get("columns") or ([step["column"]] if step.get("column") else [])
        if not columns:
            return df
        method = payload.get("method", "mode")
        if method in ("uppercase", "lowercase", "trim_whitespace", "normalize_case"):
            for col in columns:
                if col not in df.columns:
                    continue
                s = df[col].astype(str)
                if method == "uppercase":
                    df[col] = s.str.upper()
                else:
                    df[col] = s.str.lower()
        else:
            config_kwargs = {k: v for k, v in payload.items()
                            if k in TypeInconsistencyConfig.model_fields and k != "columns"}
            config = TypeInconsistencyConfig(columns=columns, **config_kwargs)
            df, _ = handle_type_inconsistencies(df, config)

    elif step_type == "type_conversion":
        column = payload.get("column") or step.get("column")
        target_type = payload.get("targetType") or step.get("edited_value")
        if column and target_type and column in df.columns:
            t = str(target_type).lower()
            try:
                if t in ("integer", "int"):
                    df[column] = pd.to_numeric(df[column], errors="coerce").round().astype("Int64")
                elif t in ("decimal", "float"):
                    df[column] = pd.to_numeric(df[column], errors="coerce")
                elif t in ("datetime", "date"):
                    df[column] = pd.to_datetime(df[column], errors="coerce")
                else:
                    df[column] = df[column].astype(str)
            except Exception:
                pass

    elif step_type == "text_transform":
        operation = payload.get("operation") or step.get("edited_value", "")
        columns = payload.get("columns") or ([step["column"]] if step.get("column") else [])
        for col in columns:
            if col not in df.columns:
                continue
            try:
                if operation == "uppercase":
                    df[col] = df[col].astype(str).str.upper()
                elif operation == "lowercase":
                    df[col] = df[col].astype(str).str.lower()
                elif operation == "trim":
                    df[col] = df[col].astype(str).str.strip()
                elif operation == "capitalize":
                    df[col] = df[col].astype(str).str.title()
            except Exception:
                pass

    elif step_type == "rename_column":
        old_name = payload.get("oldName") or step.get("column")
        new_name = payload.get("newName") or step.get("edited_value")
        if old_name and new_name and old_name in df.columns and new_name not in df.columns:
            df = df.rename(columns={old_name: new_name})

    elif step_type == "duplicate_column":
        column = payload.get("column") or step.get("column")
        new_name = payload.get("newName") or step.get("edited_value")
        if column and new_name and column in df.columns and new_name not in df.columns:
            df[new_name] = df[column].copy()

    elif step_type == "merge_columns":
        columns = payload.get("columns", [])
        new_name = payload.get("newName") or step.get("edited_value")
        separator = payload.get("separator", " ")
        if len(columns) >= 2 and new_name:
            valid = [c for c in columns if c in df.columns]
            if len(valid) >= 2:
                df[new_name] = df[valid].apply(
                    lambda row: separator.join(str(v) for v in row if pd.notna(v) and str(v) != "nan"),
                    axis=1
                )

    elif step_type == "drop_column":
        col = payload.get("colName") or step.get("column")
        if col and col in df.columns:
            df = df.drop(columns=[col])

    elif step_type == "delete_rows":
        indices = []
        if step.get("row_index") is not None:
            indices = [step["row_index"]]
        elif payload.get("rowIndices"):
            indices = payload["rowIndices"]
        valid = [i for i in indices if i in df.index]
        if valid:
            df = df.drop(index=valid).reset_index(drop=True)

    elif step_type == "cell_edit":
        col = payload.get("column") or step.get("column")
        row_index = payload.get("row_index") if payload.get("row_index") is not None else step.get("row_index")
        new_value = payload.get("edited_value") if payload.get("edited_value") is not None else step.get("edited_value")
        if col and row_index is not None and col in df.columns and row_index in df.index:
            try:
                orig_dtype = df[col].dtype
                df.at[row_index, col] = new_value
                df[col] = df[col].astype(orig_dtype)
            except Exception:
                df.at[row_index, col] = new_value

    # Restore any numeric columns that cleaning ops silently upcasted to object
    df = _restore_dtypes(df, original_dtypes)
    return df


def replay_steps(original_bytes: bytes, filename: str, steps: List[Dict]) -> pd.DataFrame:
    """Load original file and replay all steps in order."""
    import logging
    _log = logging.getLogger(__name__)
    df = bytes_to_df(original_bytes, filename)
    for i, step in enumerate(steps):
        try:
            df = _apply_step(df, step)
        except Exception as exc:
            _log.warning("replay_steps: step %d (%s) failed: %s", i, step.get("type"), exc)
    return df


def _commit_replay(
    db: Session,
    session_id: str,
    steps: List[Dict],
    file_record,
    user_id: Optional[str] = None,
):
    """Replay steps, persist file_binary + session, rebuild profiler cache.
    Also materialises a snapshot for every step index so preview-step
    and page reloads can serve cached binaries without replaying.
    """
    original_bytes = file_record.original_file_binary or file_record.file_binary
    filename = file_record.file_name

    # Replay incrementally, saving a snapshot after each step.
    # This is the same work replay_steps() does, just captured per-step.
    import logging
    _log = logging.getLogger(__name__)

    df = bytes_to_df(original_bytes, filename)

    # Snapshot for "source" state (step_index = -1)
    try:
        crud.save_step_snapshot(db, session_id, -1, original_bytes)
    except Exception as exc:
        _log.warning("snapshot -1 failed: %s", exc)

    for i, step in enumerate(steps):
        try:
            df = _apply_step(df, step)
        except Exception as exc:
            _log.warning("_commit_replay: step %d (%s) failed: %s", i, step.get("type"), exc)
        _df_cache.put_step(session_id, i, df, steps[: i + 1])
        try:
            snap_bytes = _df_to_bytes(df, filename)
            crud.save_step_snapshot(db, session_id, i, snap_bytes)
        except Exception as exc:
            _log.warning("snapshot %d failed: %s", i, exc)

    # Purge any snapshots that are now past the end of the list
    crud.delete_step_snapshots_from(db, session_id, len(steps))

    # Persist the cleaned working copy via raw SQL so the update lands even when
    # file_record is a detached ORM object returned from the in-memory cache.
    cleaned_bytes = _df_to_bytes(df, filename)
    db.execute(
        sql_text(
            "UPDATE files SET file_binary = :binary, row_count = :rows, "
            "column_count = :cols WHERE session_id = :sid"
        ),
        {
            "binary": cleaned_bytes,
            "rows": int(len(df)),
            "cols": int(len(df.columns)),
            "sid": session_id,
        },
    )
    db.commit()
    # Keep the in-memory object consistent for same-request reads.
    file_record.file_binary = cleaned_bytes
    file_record.row_count = int(len(df))
    file_record.column_count = int(len(df.columns))
    invalidate_session_caches(session_id)

    # Rebuild profiler cache from the fresh DataFrame
    remove_profiler(session_id)
    profiler = DataProfiler(df)
    set_profiler(session_id, profiler)

    # Persist the step list in sessions table
    crud.upsert_session_steps(
        db,
        session_id=session_id,
        user_id=user_id,
        file_id=file_record.id,
        steps=steps,
    )

    _df_cache.put(session_id, df, steps)
    return df, profiler


def _commit_add_step(
    db: Session,
    session_id: str,
    new_step: Dict,
    steps: List[Dict],
    file_record,
    user_id: Optional[str] = None,
):
    """Fast incremental path for appending a single step.

    Instead of replaying all N steps from original_file_binary, we apply
    only the new step to file_binary (which already reflects all prior steps).
    This reduces the work from O(N) to O(1) per append.

    Only the new snapshot is written to DB — existing snapshots are still valid.
    """
    import logging
    _log = logging.getLogger(__name__)

    filename = file_record.file_name

    # file_binary is always the current cleaned state after all prior steps
    df = bytes_to_df(file_record.file_binary, filename)

    try:
        df = _apply_step(df, new_step)
    except Exception as exc:
        _log.warning("_commit_add_step: step (%s) failed: %s", new_step.get("type"), exc)

    # Serialize once; reuse for snapshot + file_binary
    new_bytes = _df_to_bytes(df, filename)
    new_index = len(steps) - 1  # steps already includes the new step

    try:
        crud.save_step_snapshot(db, session_id, new_index, new_bytes)
    except Exception as exc:
        _log.warning("snapshot %d failed: %s", new_index, exc)

    db.execute(
        sql_text(
            "UPDATE files SET file_binary = :binary, row_count = :rows, "
            "column_count = :cols WHERE session_id = :sid"
        ),
        {
            "binary": new_bytes,
            "rows": int(len(df)),
            "cols": int(len(df.columns)),
            "sid": session_id,
        },
    )
    db.commit()
    file_record.file_binary = new_bytes
    file_record.row_count = int(len(df))
    file_record.column_count = int(len(df.columns))
    invalidate_session_caches(session_id)

    remove_profiler(session_id)
    profiler = DataProfiler(df)
    set_profiler(session_id, profiler)

    crud.upsert_session_steps(
        db,
        session_id=session_id,
        user_id=user_id,
        file_id=file_record.id,
        steps=steps,
    )

    _df_cache.put(session_id, df, steps)
    _df_cache.put_step(session_id, new_index, df, steps)
    return df, profiler


def _preview_rows(df: pd.DataFrame, limit: int = 100) -> List[Dict]:
    preview = df.head(limit).copy()
    preview.insert(0, "_index", range(len(preview)))
    return sanitize_data(preview.to_dict(orient="records"))


# ──────────────────────────── ENDPOINTS ──────────────────────────────────────

@router.get("/{session_id}")
async def get_project(session_id: str, db: Session = Depends(get_db)):
    """
    Return the current step list and a data preview.
    No replay needed — file_binary is always up-to-date after mutations.
    """
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    session = crud.get_session_record(db, session_id)
    steps = session.applied_steps if session else []

    df = _df_cache.get(session_id, steps)
    if df is None:
        try:
            df = bytes_to_df(file_record.file_binary, file_record.file_name)
        except Exception:
            # file_binary may be corrupt; fall back to original
            orig = file_record.original_file_binary
            if orig:
                df = bytes_to_df(orig, file_record.file_name)
            else:
                raise HTTPException(422, "Could not parse stored file — please re-upload.")
    columns = list(df.columns)

    return JSONResponse(sanitize_data({
        "success": True,
        "session_id": session_id,
        "file_id": file_record.id,
        "steps": steps,
        "columns": columns,
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
        "total_columns": int(len(columns)),
    }))


@router.post("/{session_id}/step")
async def add_step(
    session_id: str,
    body: StepRequest,
    db: Session = Depends(get_db),
):
    """
    Append a step using the fast incremental path (O(1) instead of O(N)).
    Only the new step is applied to file_binary; existing snapshots are untouched.
    """
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    session = crud.get_session_record(db, session_id)
    steps = list(session.applied_steps) if session and session.applied_steps else []
    steps.append(body.step)

    df, _ = _commit_add_step(db, session_id, body.step, steps, file_record, body.user_id)

    return JSONResponse(sanitize_data({
        "success": True,
        "steps": steps,
        "columns": list(df.columns),
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
    }))


@router.delete("/{session_id}/steps")
async def clear_all_steps(
    session_id: str,
    db: Session = Depends(get_db),
):
    """Remove all steps, clear preprocessing logs, and restore the original file state."""
    _log = logging.getLogger(__name__)

    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    # ── Phase 1: Clear step list and logs unconditionally (raw SQL) ───────────
    # This runs before replay so steps are wiped even if file restoration fails.
    session_record = crud.get_session_record(db, session_id)
    crud.upsert_session_steps(
        db,
        session_id=session_id,
        user_id=session_record.user_id if session_record else None,
        file_id=file_record.id,
        steps=[],
    )
    crud.delete_preprocessing_logs(db, session_id)
    invalidate_logs_cache(session_id)

    # ── Phase 2: Restore original file state (best-effort) ───────────────────
    try:
        df, _ = _commit_replay(db, session_id, [], file_record)
    except Exception as exc:
        _log.error("clear_all_steps: replay failed (steps already cleared in DB): %s", exc)
        # Fall back to reading whatever binary is stored — data may look
        # processed but step list is already empty in the DB.
        try:
            raw = file_record.original_file_binary or file_record.file_binary
            df = bytes_to_df(raw, file_record.file_name)
        except Exception:
            raise HTTPException(
                500,
                "Applied steps were cleared but the original file could not be parsed. "
                "Please re-upload your file.",
            )

    return JSONResponse(sanitize_data({
        "success": True,
        "steps": [],
        "columns": list(df.columns),
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
    }))


@router.delete("/{session_id}/step/{step_index}")
async def delete_step(
    session_id: str,
    step_index: int,
    db: Session = Depends(get_db),
):
    """
    Remove step at step_index, replay remaining chain from original, persist.
    This is the Power BI model: deleting from the middle re-runs the whole chain.
    """
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    session = crud.get_session_record(db, session_id)
    steps = list(session.applied_steps) if session and session.applied_steps else []

    if step_index < 0 or step_index >= len(steps):
        raise HTTPException(400, f"Step index {step_index} out of range")

    steps.pop(step_index)
    df, _ = _commit_replay(db, session_id, steps, file_record)
    # Clear logs so the log page stays in sync with the updated step list.
    # The frontend regenerates logs for all remaining steps after this call.
    crud.delete_preprocessing_logs(db, session_id)
    invalidate_logs_cache(session_id)

    return JSONResponse(sanitize_data({
        "success": True,
        "steps": steps,
        "columns": list(df.columns),
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
    }))


@router.patch("/{session_id}/step/{step_index}")
async def update_step(
    session_id: str,
    step_index: int,
    body: StepUpdateRequest,
    db: Session = Depends(get_db),
):
    """
    Replace step at step_index with new step dict, replay chain, persist.
    """
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    session = crud.get_session_record(db, session_id)
    steps = list(session.applied_steps) if session and session.applied_steps else []

    if step_index < 0 or step_index >= len(steps):
        raise HTTPException(400, f"Step index {step_index} out of range")

    steps[step_index] = body.step
    df, _ = _commit_replay(db, session_id, steps, file_record)

    return JSONResponse(sanitize_data({
        "success": True,
        "steps": steps,
        "columns": list(df.columns),
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
    }))


@router.post("/{session_id}/preview-step/{step_index}")
async def preview_at_step(
    session_id: str,
    step_index: int,
    db: Session = Depends(get_db),
):
    """
    Preview-only: replay steps 0..step_index without persisting.
    Used when clicking a step in the Applied Steps panel.
    step_index = -1 returns the original file state.
    """
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    session = crud.get_session_record(db, session_id)
    all_steps = list(session.applied_steps) if session and session.applied_steps else []

    steps_prefix = [] if step_index < 0 else all_steps[: step_index + 1]

    # 1. Memory cache — fastest path, no DB or deserialization
    df = _df_cache.get_step(session_id, step_index, steps_prefix)

    if df is None:
        # 2. DB snapshot cache — avoids replay but still deserializes binary
        cached = crud.get_step_snapshot(db, session_id, step_index)
        if cached:
            df = bytes_to_df(cached, file_record.file_name)
        else:
            # 3. Full replay — slowest, only on cold start
            original_bytes = file_record.original_file_binary or file_record.file_binary
            if step_index < 0:
                df = bytes_to_df(original_bytes, file_record.file_name)
            else:
                df = replay_steps(original_bytes, file_record.file_name, steps_prefix)

        # Warm the memory cache for next click
        _df_cache.put_step(session_id, step_index, df, steps_prefix)

    return JSONResponse(sanitize_data({
        "success": True,
        "columns": list(df.columns),
        "data": _preview_rows(df),
        "total_rows": int(len(df)),
    }))
