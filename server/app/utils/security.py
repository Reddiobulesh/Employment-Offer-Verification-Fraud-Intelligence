from __future__ import annotations

import hashlib
import os
import re
import zipfile
from pathlib import Path
from typing import Tuple

from fastapi import HTTPException, UploadFile, status

from app.config import get_settings

MAGIC_SIGNATURES = {
    "pdf": [b"%PDF-"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "docx": [b"PK\x03\x04"],
}

EXPECTED_MIME_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    "jpg": {"image/jpeg", "image/pjpeg", "image/jpg", "application/octet-stream"},
    "jpeg": {"image/jpeg", "image/pjpeg", "image/jpg", "application/octet-stream"},
    "png": {"image/png", "image/x-png", "application/octet-stream"},
}


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "offer_letter")
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return cleaned[:120] or "offer_letter"


def validate_magic_bytes(content: bytes, ext: str) -> Tuple[bool, str]:
    signatures = MAGIC_SIGNATURES.get(ext, [])
    if not signatures:
        return False, f"Unsupported extension '.{ext}'"
    for sig in signatures:
        if content.startswith(sig):
            if ext == "docx":
                # Confirm it is a valid DOCX ZIP archive containing word/document.xml
                import io
                try:
                    with zipfile.ZipFile(io.BytesIO(content)) as zf:
                        names = set(zf.namelist())
                        if "word/document.xml" not in names and "[Content_Types].xml" not in names:
                            return False, "ZIP container is not a valid DOCX document"
                except zipfile.BadZipFile:
                    return False, "Corrupted DOCX archive"
            return True, f"Verified {ext.upper()} file header"
    return False, f"File header bytes do not match claimed '.{ext}' format"


async def validate_and_read_upload(file: UploadFile) -> Tuple[bytes, str, str, str]:
    settings = get_settings()
    safe_name = sanitize_filename(file.filename or "document")
    ext = Path(safe_name).suffix.lower().lstrip(".")

    if ext not in settings.allowed_extensions_set:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '.{ext}'. Allowed: PDF, DOCX, JPG, PNG.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    mime = (file.content_type or "").lower().split(";")[0].strip()
    allowed_mimes = EXPECTED_MIME_TYPES.get(ext, set())
    if mime and allowed_mimes and mime not in allowed_mimes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"MIME type '{mime}' does not match '.{ext}' document format.",
        )

    ok, msg = validate_magic_bytes(content, ext)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    sha256_hash = hashlib.sha256(content).hexdigest()
    return content, safe_name, ext, sha256_hash


def safe_resolve_upload_path(stored_filename: str) -> Path:
    """Prevents path traversal when accessing stored uploads."""
    settings = get_settings()
    base = settings.UPLOAD_DIR.resolve()
    target = (base / os.path.basename(stored_filename)).resolve()
    if target.parent != base:
        raise HTTPException(status_code=400, detail="Invalid file path")
    return target
