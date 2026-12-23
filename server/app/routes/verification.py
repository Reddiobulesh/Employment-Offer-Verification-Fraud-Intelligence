from __future__ import annotations

import asyncio
import os
from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel

from app.rate_limit import limiter

from app.database import db_manager
from app.extraction.docx_extractor import extract_docx_content
from app.extraction.image_ocr import extract_text_from_image_file
from app.extraction.pdf_extractor import extract_pdf_content
from app.services.celery_worker import is_redis_available, run_verification_celery_task
from app.services.verification_engine import execute_verification_pipeline
from app.services.websocket_manager import ws_manager
from app.utils.security import safe_resolve_upload_path

router = APIRouter(tags=["verification"])

_running_tasks: dict[str, asyncio.Task] = {}


class AnalyzeScanRequest(BaseModel):
    extracted_text: Optional[str] = None


@router.post("/api/scan/{scan_id}/ocr")
async def extract_scan_ocr(scan_id: str):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan ID not found")

    file_ext = (offer.get("file_extension") or "").lower()
    if file_ext not in {"jpg", "jpeg", "png", "pdf", "docx"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Text extraction is only supported for PDF, DOCX, JPG, JPEG, and PNG files.",
        )

    file_path = str(safe_resolve_upload_path(offer["stored_filename"]))
    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded file is no longer available on the server.",
        )

    if file_ext == "pdf":
        ocr_res = await asyncio.to_thread(extract_pdf_content, file_path)
        method_name = ocr_res.get("extraction_method") or "pymupdf"
    elif file_ext == "docx":
        ocr_res = await asyncio.to_thread(extract_docx_content, file_path)
        method_name = ocr_res.get("extraction_method") or "python-docx"
    else:
        ocr_res = await asyncio.to_thread(extract_text_from_image_file, file_path)
        method_name = ocr_res.get("method", "ocr")
        if not ocr_res.get("ocr_available", True):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ocr_res.get("error") or "OCR engine is currently unavailable.",
            )

    text = (ocr_res.get("text") or "").strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                ocr_res.get("error")
                or "No readable text was detected in the document. Please upload a clearer file."
            ),
        )

    meta_info = ocr_res.get("image_info") or ocr_res.get("metadata") or {}
    db_manager.collection("offer_letters").update_one(
        {"scan_id": scan_id},
        {
            "$set": {
                "ocr_text": text,
                "ocr_metadata": meta_info,
            }
        },
    )

    return {
        "scan_id": scan_id,
        "filename": offer.get("original_filename"),
        "text": text,
        "method": method_name,
        "rotation_corrected_deg": ocr_res.get("rotation_corrected_deg", 0.0),
        "image_info": meta_info,
    }


@router.post("/api/analyze/{scan_id}", status_code=status.HTTP_202_ACCEPTED)
async def start_analysis(scan_id: str, payload: Optional[AnalyzeScanRequest] = Body(default=None)):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan ID not found")

    if offer.get("status") == "running":
        return {"scan_id": scan_id, "status": "running", "execution_mode": "active"}

    if offer.get("status") == "completed":
        return {"scan_id": scan_id, "status": "completed", "execution_mode": "cached"}

    update_fields: dict = {"status": "queued"}
    if payload is not None and payload.extracted_text is not None:
        reviewed = payload.extracted_text.strip()
        if not reviewed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Extracted text cannot be empty before running offer letter verification.",
            )
        update_fields["reviewed_text"] = reviewed

    db_manager.collection("offer_letters").update_one(
        {"scan_id": scan_id}, {"$set": update_fields}
    )

    if is_redis_available():
        run_verification_celery_task.delay(scan_id)
        mode = "celery_redis"
    else:
        task = asyncio.create_task(execute_verification_pipeline(scan_id))
        _running_tasks[scan_id] = task
        task.add_done_callback(lambda _: _running_tasks.pop(scan_id, None))
        mode = "asyncio"

    return {
        "scan_id": scan_id,
        "status": "queued",
        "execution_mode": mode,
    }


@router.get("/api/scan/{scan_id}")
@limiter.exempt
async def get_scan_status(request: Request, scan_id: str):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    offer.pop("_id", None)

    progress = db_manager.collection("verification_results").find_one({"scan_id": scan_id})
    if progress:
        progress.pop("_id", None)

    return {
        "scan": offer,
        "progress": progress,
    }


@router.get("/api/scan/{scan_id}/results")
@limiter.exempt
async def get_scan_results(request: Request, scan_id: str):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    offer.pop("_id", None)

    report = db_manager.collection("scan_reports").find_one({"scan_id": scan_id})
    if not report:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Analysis is currently '{offer.get('status')}'. Results are not ready yet.",
        )
    report.pop("_id", None)

    extracted = db_manager.collection("extracted_details").find_one({"scan_id": scan_id}) or {}
    extracted.pop("_id", None)

    verification = db_manager.collection("verification_results").find_one({"scan_id": scan_id}) or {}
    verification.pop("_id", None)

    company_intel = db_manager.collection("company_intelligence").find_one({"scan_id": scan_id}) or {}
    company_intel.pop("_id", None)

    fraud_intel = db_manager.collection("fraud_indicators").find_one({"scan_id": scan_id}) or {}
    fraud_intel.pop("_id", None)

    return {
        "scan": offer,
        "summary": report.get("summary"),
        "findings": report.get("findings"),
        "contradictions": report.get("contradictions", []),
        "extracted_details": extracted,
        "verification_steps": verification.get("steps", []),
        "company_intelligence": company_intel,
        "fraud_intelligence": fraud_intel,
    }


@router.get("/api/scan/{scan_id}/findings")
@limiter.exempt
async def get_scan_findings(request: Request, scan_id: str):
    report = db_manager.collection("scan_reports").find_one({"scan_id": scan_id})
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Findings not found")
    return {
        "scan_id": scan_id,
        "findings": report.get("findings"),
        "contradictions": report.get("contradictions", []),
    }


@router.delete("/api/scan/{scan_id}")
async def delete_scan(scan_id: str):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")

    stored = offer.get("stored_filename")
    if stored:
        try:
            path = safe_resolve_upload_path(stored)
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

    for col in db_manager.COLLECTIONS:
        db_manager.collection(col).delete_many({"scan_id": scan_id})
    ws_manager.clear_state(scan_id)

    return {"deleted": True, "scan_id": scan_id}


@router.websocket("/ws/scan/{scan_id}")
async def scan_websocket(websocket: WebSocket, scan_id: str):
    await ws_manager.connect(scan_id, websocket)
    try:
        while True:
            # Keep connection alive; ignore client pings or echo heartbeat
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_json({"type": "pong", "scan_id": scan_id})
    except WebSocketDisconnect:
        ws_manager.disconnect(scan_id, websocket)
    except Exception:
        ws_manager.disconnect(scan_id, websocket)
