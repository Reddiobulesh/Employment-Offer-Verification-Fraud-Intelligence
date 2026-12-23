from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import is_safe_public_url, validate_gstin

logger = logging.getLogger(__name__)

GST_STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan",
    "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh",
    "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand",
    "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar Islands", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh",
}

PAN_ENTITY_TYPES = {
    "C": "Company",
    "P": "Individual / Proprietorship",
    "H": "Hindu Undivided Family (HUF)",
    "F": "Partnership Firm / LLP",
    "A": "Association of Persons (AOP)",
    "T": "Trust",
    "B": "Body of Individuals (BOI)",
    "G": "Government",
    "L": "Local Authority",
}


async def verify_gstin(details: ExtractedOfferDetails) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    gstin = details.gstin
    settings = get_settings()

    if not gstin:
        return VerificationCheckResult(
            check_id="gst_verification",
            step_number=4,
            check_name="Checking GST information",
            category="company_registration",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="GST Verification Service",
            source_url="https://services.gst.gov.in/services/searchtp",
            timestamp=now,
            explanation="No GSTIN was found in the offer letter.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    valid_gst, gst_msg = validate_gstin(gstin)
    if not valid_gst:
        return VerificationCheckResult(
            check_id="gst_verification",
            step_number=4,
            check_name="Checking GST information",
            category="company_registration",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=gstin,
            verified_value="Invalid GSTIN format or checksum",
            source="GSTIN Mod-36 Checksum Validator",
            source_url="https://services.gst.gov.in/services/searchtp",
            timestamp=now,
            explanation=gst_msg,
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
        )

    cleaned = gstin.strip().upper()
    state_code = cleaned[:2]
    state_name = GST_STATE_CODES.get(state_code, f"State {state_code}")
    pan = cleaned[2:12]
    entity_type = PAN_ENTITY_TYPES.get(pan[3], "Other Entity")

    if settings.GST_API_URL and settings.GST_API_KEY:
        ok_url, _ = is_safe_public_url(settings.GST_API_URL)
        if ok_url:
            try:
                async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                    resp = await client.get(
                        settings.GST_API_URL,
                        params={"gstin": cleaned},
                        headers={"x-api-key": settings.GST_API_KEY, "Authorization": f"Bearer {settings.GST_API_KEY}"},
                    )
                    if resp.status_code == 200:
                        payload = resp.json()
                        legal_name = payload.get("lgnm") or payload.get("legal_name") or ""
                        gst_status = payload.get("sts") or payload.get("status") or "Unknown"
                        if "cancel" in str(gst_status).lower() or "suspend" in str(gst_status).lower():
                            return VerificationCheckResult(
                                check_id="gst_verification",
                                step_number=4,
                                check_name="Checking GST information",
                                category="company_registration",
                                status=CheckStatus.SUSPICIOUS,
                                extracted_value=cleaned,
                                verified_value=f"{legal_name} (GST Status: {gst_status})",
                                source="Authorised GST Taxpayer API",
                                source_url="https://services.gst.gov.in/services/searchtp",
                                timestamp=now,
                                explanation=f"GST registration is currently '{gst_status}'.",
                                risk_level=RiskSeverity.HIGH,
                                evidence_reliability="High",
                                details={"gst_record": payload, "state": state_name, "entity_type": entity_type},
                            )
                        return VerificationCheckResult(
                            check_id="gst_verification",
                            step_number=4,
                            check_name="Checking GST information",
                            category="company_registration",
                            status=CheckStatus.COMPLETED,
                            extracted_value=cleaned,
                            verified_value=f"{legal_name} ({gst_status}, {state_name})",
                            source="Authorised GST Taxpayer API",
                            source_url="https://services.gst.gov.in/services/searchtp",
                            timestamp=now,
                            explanation=f"GSTIN verified as {gst_status} for '{legal_name}' in {state_name}.",
                            risk_level=RiskSeverity.NONE,
                            evidence_reliability="High",
                            details={"gst_record": payload, "state": state_name, "entity_type": entity_type},
                        )
            except Exception as exc:
                logger.warning("Configured GST API error: %s", exc)

    return VerificationCheckResult(
        check_id="gst_verification",
        step_number=4,
        check_name="Checking GST information",
        category="company_registration",
        status=CheckStatus.UNAVAILABLE,
        extracted_value=cleaned,
        verified_value=f"Checksum valid ({state_name}, {entity_type}); live GSTIN taxpayer API unavailable",
        source="GSTIN Checksum Validator & GST Portal",
        source_url="https://services.gst.gov.in/services/searchtp",
        timestamp=now,
        explanation=(
            f"{gst_msg}. Decoded state: {state_name}, embedded PAN entity type: {entity_type}. "
            "Live GST taxpayer registry lookup requires a configured GST API provider (GST portal requires CAPTCHA)."
        ),
        risk_level=RiskSeverity.NONE,
        evidence_reliability="Medium",
        error_message="GST live API key/endpoint not configured; checksum and state validation passed",
        details={"state_code": state_code, "state_name": state_name, "entity_type": entity_type, "checksum_valid": True},
    )
