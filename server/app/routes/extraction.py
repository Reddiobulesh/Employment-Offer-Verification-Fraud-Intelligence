from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.database import db_manager

router = APIRouter(prefix="/api", tags=["extraction"])


@router.get("/scan/{scan_id}/extracted")
async def get_extracted_details(scan_id: str):
    offer = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")

    extracted = db_manager.collection("extracted_details").find_one({"scan_id": scan_id})
    if not extracted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Extracted details not yet available for this scan",
        )
    extracted.pop("_id", None)
    return extracted
