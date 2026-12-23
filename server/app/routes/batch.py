from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status

from app.rate_limit import limiter

from app.config import get_settings
from app.database import db_manager
from app.models.offer_letter import OfferLetterRecord
from app.services.comparison_engine import build_batch_comparison_report
from app.services.verification_engine import execute_verification_pipeline
from app.utils.security import safe_resolve_upload_path, sanitize_filename, validate_and_read_upload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/batch", tags=["batch"])

MAX_BATCH_FILES = 15
_batch_semaphore = asyncio.Semaphore(3)
_running_batch_tasks: Dict[str, asyncio.Task] = {}


async def _run_pipeline_bounded(scan_id: str) -> None:
    async with _batch_semaphore:
        await execute_verification_pipeline(scan_id)


@router.post("/upload-and-analyze", status_code=status.HTTP_202_ACCEPTED)
async def batch_upload_and_analyze(files: List[UploadFile] = File(...)):
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please upload at least one offer letter file.",
        )
    if len(files) > MAX_BATCH_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A single batch supports up to {MAX_BATCH_FILES} files at a time.",
        )

    settings = get_settings()
    batch_id = f"batch_{uuid.uuid4().hex[:14]}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.UPLOAD_RETENTION_MINUTES)

    batch_items: List[Dict[str, Any]] = []
    queued_scan_ids: List[str] = []

    for f in files:
        raw_name = sanitize_filename(f.filename or "document")
        try:
            content, safe_name, ext, sha256_hash = await validate_and_read_upload(f)
            scan_id = f"scan_{uuid.uuid4().hex[:16]}"
            stored_filename = f"{scan_id}.{ext}"
            target_path = safe_resolve_upload_path(stored_filename)

            with open(target_path, "wb") as out_f:
                out_f.write(content)

            record = OfferLetterRecord(
                scan_id=scan_id,
                original_filename=safe_name,
                stored_filename=stored_filename,
                file_extension=ext,
                mime_type=f.content_type or "application/octet-stream",
                file_size_bytes=len(content),
                sha256_hash=sha256_hash,
                uploaded_at=now,
                expires_at=expires_at,
                status="queued",
            )
            db_manager.collection("offer_letters").insert_one(record.model_dump(mode="json"))

            batch_items.append({
                "scan_id": scan_id,
                "filename": safe_name,
                "file_extension": ext,
                "file_size_bytes": len(content),
                "status": "queued",
                "upload_error": None,
            })
            queued_scan_ids.append(scan_id)
        except HTTPException as exc:
            batch_items.append({
                "scan_id": None,
                "filename": raw_name,
                "file_extension": raw_name.rsplit(".", 1)[-1].lower() if "." in raw_name else "",
                "file_size_bytes": 0,
                "status": "failed",
                "upload_error": exc.detail,
            })
        except Exception as exc:
            logger.exception("Batch file ingestion failed for %s", raw_name)
            batch_items.append({
                "scan_id": None,
                "filename": raw_name,
                "file_extension": raw_name.rsplit(".", 1)[-1].lower() if "." in raw_name else "",
                "file_size_bytes": 0,
                "status": "failed",
                "upload_error": str(exc),
            })

    batch_doc = {
        "batch_id": batch_id,
        "created_at": now.isoformat(),
        "total_documents": len(batch_items),
        "items": batch_items,
    }
    db_manager.collection("scan_batches").insert_one(batch_doc)

    # Launch each valid document pipeline independently without blocking other files
    for scan_id in queued_scan_ids:
        task = asyncio.create_task(_run_pipeline_bounded(scan_id))
        _running_batch_tasks[scan_id] = task
        task.add_done_callback(lambda _, sid=scan_id: _running_batch_tasks.pop(sid, None))

    report = build_batch_comparison_report(batch_doc)
    return report


@router.get("/{batch_id}")
@limiter.exempt
async def get_batch_comparison(request: Request, batch_id: str):
    batch_doc = db_manager.collection("scan_batches").find_one({"batch_id": batch_id})
    if not batch_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Batch ID not found",
        )
    batch_doc.pop("_id", None)
    return build_batch_comparison_report(batch_doc)
