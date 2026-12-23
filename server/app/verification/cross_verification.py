from __future__ import annotations

import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import FREE_EMAIL_PROVIDERS, normalize_domain, validate_cin, validate_gstin
from app.verification.company_verification import parse_cin_metadata
from app.verification.gst_verification import GST_STATE_CODES


def _parse_human_date(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", raw.strip(), flags=re.IGNORECASE)
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def run_cross_verification(
    details: ExtractedOfferDetails,
    checks_by_id: Dict[str, VerificationCheckResult],
) -> List[Dict[str, Any]]:
    """Compares extracted offer claims against external records and internal document fields."""
    contradictions: List[Dict[str, Any]] = []

    # 1. Company name vs GLEIF/MCA verified name
    comp_id_check = checks_by_id.get("company_identity")
    if comp_id_check and comp_id_check.details.get("gleif"):
        gleif = comp_id_check.details["gleif"]
        ext_name = gleif.get("legal_name") or ""
        if details.company_legal_name and ext_name:
            sim = SequenceMatcher(None, details.company_legal_name.lower(), ext_name.lower()).ratio()
            if sim < 0.72:
                contradictions.append({
                    "id": "cross_company_name_mismatch",
                    "title": "Company Name Mismatch Against External Registry",
                    "severity": RiskSeverity.HIGH,
                    "extracted": details.company_legal_name,
                    "external": ext_name,
                    "why": "Offer letter company name diverges significantly from the matched GLEIF legal entity record.",
                    "source": "GLEIF Legal Entity Registry",
                    "source_url": gleif.get("source_url"),
                })

    web_dom = normalize_domain(details.official_website) if details.official_website else None
    site_check = checks_by_id.get("official_website")
    if not web_dom and site_check and site_check.details.get("final_url"):
        web_dom = normalize_domain(site_check.details.get("final_url"))

    if comp_id_check and site_check and comp_id_check.status != CheckStatus.COMPLETED and site_check.status != CheckStatus.COMPLETED:
        contradictions.append({
            "id": "cross_company_and_website_unverified",
            "title": "Company Identity and Official Website Not Verified",
            "severity": RiskSeverity.CRITICAL,
            "extracted": f"{details.company_legal_name or details.company_trade_name or 'No Company'} | {details.official_website or 'No Website'}",
            "external": "Public Company Registries & Live Website",
            "why": "Neither an external company registry record nor a live official company website could be verified.",
            "source": "Company & Website Cross-Verification",
        })

    hr_email_dom = normalize_domain(details.hr_email) if details.hr_email and "@" in details.hr_email else None
    if not web_dom and (not hr_email_dom or hr_email_dom in FREE_EMAIL_PROVIDERS):
        contradictions.append({
            "id": "cross_no_corporate_domain_or_email",
            "title": "No Official Corporate Website or Company Email Domain",
            "severity": RiskSeverity.HIGH,
            "extracted": details.hr_email or "No corporate domain/website",
            "external": "Corporate Domain Identity",
            "why": "Offer letter provides neither an official corporate website nor a corporate company email domain.",
            "source": "Company & Domain Cross-Check",
        })

    # 2. Corporate Mail vs Official Website Domain check
    if details.hr_email and "@" in details.hr_email and web_dom:
        email_dom = normalize_domain(details.hr_email) or ""
        if email_dom in FREE_EMAIL_PROVIDERS:
            contradictions.append({
                "id": "cross_email_website_free_provider",
                "title": "Free Webmail Used Instead of Verified Company Domain",
                "severity": RiskSeverity.HIGH,
                "extracted": details.hr_email,
                "external": web_dom,
                "why": f"Offer letter uses personal webmail '{email_dom}' instead of the company's official domain '{web_dom}'.",
                "source": "Email & Corporate Domain Cross-Check",
            })
        elif email_dom and email_dom != web_dom and not email_dom.endswith(f".{web_dom}") and not web_dom.endswith(f".{email_dom}"):
            # Skip single-character OCR misreads when OCR scan already sits on the verified website domain
            is_ocr_scan = (details.extraction_method or "").lower() in {"ocr", "windows_ocr", "pdf_ocr"}
            ocr_lookalike = is_ocr_scan and SequenceMatcher(None, email_dom, web_dom).ratio() >= 0.85
            ats_domains = ("workday.com", "greenhouse.io", "lever.co", "smartrecruiters.com", "icims.com", "zohorecruit.com", "bamboohr.com")
            if not ocr_lookalike and not any(email_dom.endswith(a) for a in ats_domains):
                contradictions.append({
                    "id": "cross_email_website_domain_mismatch",
                    "title": "HR Email Domain Differs From Official Website Domain",
                    "severity": RiskSeverity.HIGH,
                    "extracted": email_dom,
                    "external": web_dom,
                    "why": f"Recruiter email uses '{email_dom}', which does not match official website domain '{web_dom}'.",
                    "source": "Email & Corporate Domain Cross-Check",
                })

    # 3. Offer Date vs Joining Date chronological consistency
    offer_dt = _parse_human_date(details.offer_date)
    join_dt = _parse_human_date(details.joining_date)
    now_utc = datetime.now(timezone.utc)
    if offer_dt and (offer_dt - now_utc).days > 7:
        contradictions.append({
            "id": "cross_future_offer_date",
            "title": "Offer Issue Date Is Set in the Future",
            "severity": RiskSeverity.HIGH,
            "extracted": details.offer_date,
            "external": now_utc.date().isoformat(),
            "why": f"Offer date ({details.offer_date}) is more than 7 days ahead of today's date.",
            "source": "Offer Date Integrity Check",
        })
    if offer_dt and join_dt and (offer_dt - join_dt).days > 7:
        contradictions.append({
            "id": "cross_date_timeline_mismatch",
            "title": "Joining Date Precedes Offer Issue Date",
            "severity": RiskSeverity.HIGH,
            "extracted": f"Offer: {details.offer_date} | Joining: {details.joining_date}",
            "external": "Chronological Offer Timeline",
            "why": "The stated joining date is earlier than the offer issue date, which often signals a hastily edited template.",
            "source": "Offer Timeline Consistency Check",
        })

    # 4. GSTIN state vs company address / location
    addr_combined = " ".join(filter(None, [details.company_address, details.work_location])).lower()
    if details.gstin and validate_gstin(details.gstin)[0] and addr_combined:
        state_name = GST_STATE_CODES.get(details.gstin[:2], "")
        if state_name and state_name.lower() not in addr_combined:
            # Soft warning only if another Indian state name explicitly appears
            other_states = [s for code, s in GST_STATE_CODES.items() if s.lower() != state_name.lower() and s.lower() in addr_combined]
            if other_states:
                contradictions.append({
                    "id": "cross_gst_address_state_mismatch",
                    "title": "GSTIN State Code Differs From Stated Office Address",
                    "severity": RiskSeverity.MEDIUM,
                    "extracted": f"Address/location mentions {other_states[0]}",
                    "external": f"GSTIN {details.gstin} belongs to {state_name}",
                    "why": "The state code in the GSTIN does not match the state mentioned in the company address (branch offices can explain this, so verify branch registration).",
                    "source": "GSTIN State Cross-Verification",
                })

    # 5. QR code URL domain vs official website
    doc_int = checks_by_id.get("document_integrity")
    if doc_int and web_dom:
        for qr_val in doc_int.details.get("qr_payloads") or []:
            if qr_val.startswith(("http://", "https://")):
                qr_dom = normalize_domain(qr_val)
                if qr_dom and qr_dom != web_dom and not qr_dom.endswith(f".{web_dom}"):
                    contradictions.append({
                        "id": "cross_qr_domain_mismatch",
                        "title": "QR Code Redirects to Unrelated External Domain",
                        "severity": RiskSeverity.HIGH,
                        "extracted": qr_val,
                        "external": web_dom,
                        "why": f"Embedded QR code points to '{qr_dom}' rather than the company domain '{web_dom}'.",
                        "source": "QR Code & Domain Cross-Check",
                    })

    return contradictions
