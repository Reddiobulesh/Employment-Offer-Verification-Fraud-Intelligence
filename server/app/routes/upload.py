from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, File, Request, UploadFile, status

from app.config import get_settings
from app.database import db_manager
from app.models.offer_letter import OfferLetterRecord
from app.utils.security import safe_resolve_upload_path, validate_and_read_upload

router = APIRouter(prefix="/api", tags=["upload"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_offer_letter(request: Request, file: UploadFile = File(...)):
    settings = get_settings()
    content, safe_name, ext, sha256_hash = await validate_and_read_upload(file)

    scan_id = f"scan_{uuid.uuid4().hex[:16]}"
    stored_filename = f"{scan_id}.{ext}"
    target_path = safe_resolve_upload_path(stored_filename)

    with open(target_path, "wb") as out_f:
        out_f.write(content)

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.UPLOAD_RETENTION_MINUTES)
    record = OfferLetterRecord(
        scan_id=scan_id,
        original_filename=safe_name,
        stored_filename=stored_filename,
        file_extension=ext,
        mime_type=file.content_type or "application/octet-stream",
        file_size_bytes=len(content),
        sha256_hash=sha256_hash,
        uploaded_at=now,
        expires_at=expires_at,
        status="uploaded",
    )
    db_manager.collection("offer_letters").insert_one(record.model_dump(mode="json"))

    return {
        "scan_id": scan_id,
        "filename": safe_name,
        "file_extension": ext,
        "file_size_bytes": len(content),
        "sha256_hash": sha256_hash,
        "uploaded_at": now.isoformat(),
        "status": "uploaded",
    }
