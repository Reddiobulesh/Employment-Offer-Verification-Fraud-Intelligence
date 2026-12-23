from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.config import get_settings
from app.database import db_manager
from app.rate_limit import limiter
from app.services.report_service import generate_pdf_report_bytes

router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/scan/{scan_id}/report")
@limiter.exempt
async def download_scan_report(
    request: Request,
    scan_id: str,
    inline: bool = Query(False, description="Render report inline in browser instead of attachment download"),
):
    report = db_manager.collection("scan_reports").find_one({"scan_id": scan_id})
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verification report not found or scan not yet completed.",
        )

    extracted = db_manager.collection("extracted_details").find_one({"scan_id": scan_id}) or {}
    verification = db_manager.collection("verification_results").find_one({"scan_id": scan_id}) or {}
    checks = verification.get("steps") or []

    pdf_bytes = generate_pdf_report_bytes(
        summary=report.get("summary") or {},
        extracted=extracted,
        checks=checks,
        findings=report.get("findings") or {},
    )

    filename = f"VeritasOffer_Report_{scan_id}.pdf"
    disposition = "inline" if inline else "attachment"
    headers = {
        "Content-Disposition": f'{disposition}; filename="{filename}"',
        "Cache-Control": "no-store",
    }
    if inline:
        settings = get_settings()
        allowed_ancestors = " ".join(["'self'", *settings.cors_origins_list])
        headers["Content-Security-Policy"] = f"frame-ancestors {allowed_ancestors}"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers=headers,
    )
