from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session
from app.db.connection import get_db
from app.config.config import settings, VisualizationRequest, PreprocessingConfigRequest, BatchCellUpdateRequest, CellUpdateRequest, ColumnTypeUpdateRequest
from app.services.ETL.data_profiler import DataProfiler
from app.db import crud
import os, uuid, io
import pandas as pd
from app.routes.profiler_cache import get_profiler, set_profiler, remove_profiler, bytes_to_df
from app.services.file_parser import get_merge_ranges
from fastapi.encoders import jsonable_encoder
import numpy as np

def sanitize_data(obj):
    """Recursively convert Numpy/Pandas types to standard Python types."""
    if isinstance(obj, dict):
        return {k: sanitize_data(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple, set)):
        return [sanitize_data(v) for v in obj]
    elif isinstance(obj, (np.integer, pd.Int64Dtype)):
        return int(obj)
    elif isinstance(obj, (np.floating, pd.Float64Dtype)):
        return float(obj)
    elif isinstance(obj, (np.ndarray, pd.Series)):
        return sanitize_data(obj.tolist())
    elif pd.isna(obj): # Handles NaN/Null values
        return None
    return obj


router = APIRouter()
# prefix="/api", tags=["Files"]

@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    user_id: int = 1,
    db: Session = Depends(get_db),
):
    # 1. Read and Validate Size
    content = await file.read()
    if len(content) > settings.MAX_FILE_SIZE:
        raise HTTPException(400, f"File exceeds {settings.MAX_FILE_SIZE // 1024 // 1024}MB limit")

    # 2. Parse File to DataFrame
    try:
        df = bytes_to_df(content, file.filename)
    except Exception as e:
        # If parsing fails, we catch it here to prevent a 500/CORS mask
        raise HTTPException(422, f"Could not parse file: {str(e)}")

    # 3. Profile Data
    session_id = str(uuid.uuid4())
    profiler = DataProfiler(df)
    profile_data = profiler.profile()
    set_profiler(session_id, profiler)

    # 4. Save to Database
    # Note: Ensure your DB column 'file_binary' is LONGBLOB
    try:
        file_ext = os.path.splitext(file.filename)[1].lstrip(".").upper()
        
        file_record = crud.save_file(
            db=db,
            user_id=user_id,
            file_name=file.filename,
            file_type=file_ext,
            file_binary=content,
            session_id=session_id,
            # file_size=len(content),
            # Force conversion to standard int to avoid DB driver issues
            row_count=int(profile_data["metadata"]["total_rows"]),
            column_count=int(profile_data["metadata"]["total_columns"]),
        )

        # Save nested profiles
        crud.save_column_profiles(db, file_record.id, profile_data["columns"])
        crud.create_preprocessing_job(db, file_id=file_record.id)

    except Exception as e:
        print(f"DATABASE ERROR: {e}")
        raise HTTPException(500, f"Database persistence failed: {str(e)}")

    # 5. Sanitize and Return
    # We sanitize the ENTIRE payload to be 100% safe
    merged_cells = []
    has_merges = False
    try:
        if file.filename.lower().endswith((".xlsx", ".xls")):
            merged_cells = get_merge_ranges(content)
            has_merges = len(merged_cells) > 0
    except Exception:
        merged_cells = []
        has_merges = False

    response_payload = {
        "success": True,
        "session_id": session_id,
        "file_id": file_record.id,
        "filename": file.filename,
        "profile": profile_data,
        "merged_cells": merged_cells,
        "has_merges": has_merges,
    }

    return JSONResponse(content=sanitize_data(response_payload))


@router.get("/files")
async def list_files(user_id: int = 1, db: Session = Depends(get_db)):
    files = crud.get_user_files(db, user_id)
    return JSONResponse({
        "success": True,
        "files": [
            {
                "id":           f.id,
                "file_name":    f.file_name,
                "file_type":    f.file_type.value,
                "file_size":    f.file_size,
                "row_count":    f.row_count,
                "column_count": f.column_count,
                "session_id":   f.session_id,
                "created_at":   f.created_at.isoformat(),
            }
            for f in files
        ],
    })


@router.delete("/file/{file_id}")
async def delete_file(file_id: int, db: Session = Depends(get_db)):
    fr = crud.get_file_by_id(db, file_id)
    if fr:
        remove_profiler(fr.session_id)   # evict from in-memory cache
    if not crud.delete_file(db, file_id):
        raise HTTPException(404, "File not found")
    return JSONResponse({"success": True})


@router.delete("/files")
async def delete_all_files(user_id: int = 1, db: Session = Depends(get_db)):
    files = crud.get_user_files(db, user_id)
    for f in files:
        remove_profiler(f.session_id)
    deleted = crud.delete_user_files(db, user_id)
    return JSONResponse({"success": True, "deleted": deleted})


@router.get("/export/{session_id}")
async def export_cleaned_file(
    session_id: str,
    format: str = "xlsx",
    db: Session = Depends(get_db),
):
    file_record = crud.get_file_by_session(db, session_id)
    if not file_record:
        raise HTTPException(404, "Session not found")

    job = crud.get_preprocessing_job(db, file_record.id)

    if job and job.cleaned_file_binary:
        raw = job.cleaned_file_binary
    else:
        profiler = get_profiler(session_id, db)
        buf = io.BytesIO()
        profiler.df.to_csv(buf, index=False) if format == "csv" else profiler.df.to_excel(buf, index=False)
        buf.seek(0)
        raw = buf.read()

    media_type = (
        "text/csv"
        if format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    fname = f"{os.path.splitext(file_record.file_name)[0]}_cleaned.{format}"
    return Response(
        content    = raw,
        media_type = media_type,
        headers    = {"Content-Disposition": f'attachment; filename="{fname}"'},
    )
