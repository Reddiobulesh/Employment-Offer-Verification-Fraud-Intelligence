from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import urlparse

import cv2
import fitz
import httpx
import numpy as np
from pypdf import PdfReader

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import URL_SHORTENERS, is_safe_public_url

logger = logging.getLogger(__name__)

CONSUMER_DESIGN_TOOLS = (
    "canva", "adobe express", "picsart",
    "camscanner", "photoshop", "gimp",
)


def _decode_qr_codes_from_image_bytes(img_bytes: bytes) -> List[str]:
    try:
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return []
        detector = cv2.QRCodeDetector()
        val, _, _ = detector.detectAndDecode(img)
        if val:
            return [val.strip()]
    except Exception:
        pass
    return []


async def inspect_pdf_metadata(
    file_path: str, file_ext: str, extracted_meta: Dict[str, Any]
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    if file_ext != "pdf":
        is_image_file = file_ext in {"jpg", "jpeg", "png"}
        verified_summary = (
            f"Format: {extracted_meta.get('format') or file_ext.upper()} ({extracted_meta.get('width', '?')}x{extracted_meta.get('height', '?')})"
            if is_image_file and extracted_meta.get("width")
            else f"Author: {extracted_meta.get('author') or 'N/A'}"
        )
        return VerificationCheckResult(
            check_id="pdf_metadata",
            step_number=14,
            check_name="Inspecting document properties" if is_image_file else "Inspecting PDF metadata",
            category="document_forensics",
            status=CheckStatus.COMPLETED if extracted_meta else CheckStatus.UNAVAILABLE,
            extracted_value=f"File type: .{file_ext} (non-PDF properties inspected)",
            verified_value=verified_summary,
            source="Document Properties Analyzer",
            timestamp=now,
            explanation=f"Uploaded file is .{file_ext}; image/document properties inspected cleanly.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="Medium" if extracted_meta else "N/A",
            details={"metadata": extracted_meta},
        )

    creator = (extracted_meta.get("creator") or "").strip()
    producer = (extracted_meta.get("producer") or "").strip()
    c_date = (extracted_meta.get("creation_date") or "").strip()
    m_date = (extracted_meta.get("mod_date") or "").strip()
    combined_tool = f"{creator} {producer}".lower()

    warnings: List[str] = []
    notes: List[str] = []
    matched_tools = [t for t in CONSUMER_DESIGN_TOOLS if t in combined_tool]
    if matched_tools:
        warnings.append(
            f"Document was generated/edited using consumer tool(s): {', '.join(matched_tools)} ({creator or producer})."
        )
    if c_date and m_date and c_date != m_date:
        notes.append(f"Creation date ({c_date}) differs from modification date ({m_date}) (common when saved or signed).")
    if extracted_meta.get("encryption"):
        warnings.append("PDF has encryption/permission flags set.")

    status = CheckStatus.SUSPICIOUS if warnings else CheckStatus.COMPLETED
    risk = RiskSeverity.MEDIUM if matched_tools else (RiskSeverity.LOW if warnings else RiskSeverity.NONE)

    return VerificationCheckResult(
        check_id="pdf_metadata",
        step_number=14,
        check_name="Inspecting PDF metadata",
        category="document_forensics",
        status=status,
        extracted_value=f"Creator: {creator or 'Unknown'} | Producer: {producer or 'Unknown'}",
        verified_value=f"Created: {c_date or 'N/A'} | Modified: {m_date or 'N/A'}",
        source="PyMuPDF Metadata Inspector",
        timestamp=now,
        explanation=(" ".join(warnings + notes) if (warnings or notes) else "PDF metadata contains no obvious consumer-editor tampering indicators."),
        risk_level=risk,
        evidence_reliability="High",
        details={"metadata": extracted_meta, "matched_consumer_tools": matched_tools, "warnings": warnings, "notes": notes},
    )


async def check_document_integrity(
    file_path: str,
    file_ext: str,
    extraction_info: Dict[str, Any],
    details: ExtractedOfferDetails | None = None,
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    fonts: List[str] = extraction_info.get("fonts") or []
    image_count: int = extraction_info.get("image_count") or 0
    raw_text: str = extraction_info.get("text") or (details.raw_text_excerpt if details else "") or ""
    qr_payloads: List[str] = []
    has_crypto_signature = False
    sig_details: List[str] = []

    if file_ext == "pdf":
        try:
            reader = PdfReader(file_path)
            fields = reader.get_fields() or {}
            for fname, fobj in fields.items():
                if fobj.get("/FT") == "/Sig" or "sig" in str(fname).lower():
                    has_crypto_signature = True
                    sig_details.append(str(fname))
        except Exception as exc:
            logger.debug("pypdf signature check error: %s", exc)

        try:
            doc = fitz.open(file_path)
            for idx in range(min(len(doc), 3)):
                pix = doc[idx].get_pixmap(dpi=150)
                qr_payloads.extend(_decode_qr_codes_from_image_bytes(pix.tobytes("png")))
            doc.close()
        except Exception as exc:
            logger.debug("PDF QR scan error: %s", exc)
    elif file_ext in {"jpg", "jpeg", "png"}:
        try:
            with open(file_path, "rb") as f:
                qr_payloads.extend(_decode_qr_codes_from_image_bytes(f.read()))
        except Exception:
            pass

    qr_payloads = sorted(set(qr_payloads))
    observations: List[str] = []
    suspicious_flags: List[str] = []

    unique_font_families = sorted({re.sub(r"^[A-Z]{6}\+", "", f).split("-")[0].split(",")[0].strip() for f in fonts if f})

    if len(unique_font_families) > 14:
        suspicious_flags.append(f"High number of distinct font families ({len(unique_font_families)}) which can indicate pasted/altered text overlays.")
    elif fonts:
        observations.append(f"Consistent typography ({len(unique_font_families)} font family/style(s)).")

    if image_count > 6 and len(raw_text) < 400:
        suspicious_flags.append("Document is predominantly image overlays with sparse selectable text.")

    # Check Terms & Conditions, Format Structure, Placeholders & Wording quality
    terms_clauses = (details.terms_clauses if details else []) or []
    placeholders = (details.template_placeholders if details else []) or []
    if placeholders:
        suspicious_flags.append(
            f"Unreplaced template placeholder(s) found ({', '.join(placeholders[:3])}), common in hastily forged templates."
        )

    # Wording & grammar scam red-flag scan (punctuation shouting, broken scam phrasing)
    wording_flags: List[str] = []
    if len(re.findall(r"!{2,}", raw_text)) >= 2:
        wording_flags.append("excessive exclamation marks")
    if re.search(r"(?i)\b(?:congratulation\s+you|kindly\s+do\s+the\s+needful\s+for\s+payment|pay\s+to\s+confirm\s+your\s+seat|selected\s+without\s+interview)\b", raw_text):
        wording_flags.append("spam/bait offer wording")
    if wording_flags:
        suspicious_flags.append(f"Unusual offer wording/punctuation detected: {', '.join(wording_flags)}.")

    # Evaluate standard offer-letter format & Terms & Conditions coverage
    format_elements = 0
    if details:
        if details.company_legal_name or details.company_trade_name:
            format_elements += 1
        if details.candidate_name:
            format_elements += 1
        if details.job_designation:
            format_elements += 1
        if details.annual_package or details.monthly_salary or details.stipend:
            format_elements += 1
        if details.joining_date or details.offer_date:
            format_elements += 1
        if details.signatory_name or details.recruiter_name or details.hr_email:
            format_elements += 1

    if terms_clauses:
        observations.append(
            f"Standard employment T&C clauses detected ({len(terms_clauses)}: {', '.join(c.replace('_', ' ') for c in terms_clauses[:4])})."
        )
    elif details and len(raw_text) > 120:
        suspicious_flags.append("Offer letter lacks standard employment Terms & Conditions clauses (probation, notice, confidentiality, or sign-off).")

    if details and format_elements < 4 and len(raw_text) > 120:
        suspicious_flags.append(
            f"Incomplete formal offer-letter format ({format_elements}/6 core fields present: company, candidate, role, compensation, dates, signatory/contact)."
        )

    if details and not details.offer_date and not details.joining_date:
        suspicious_flags.append("Both offer issue date and joining date are missing from the document.")

    is_image_file = file_ext in {"jpg", "jpeg", "png"}
    if is_image_file:
        observations.append("Image offer letter inspected for OCR text structure, formatting, and QR codes.")
    elif has_crypto_signature:
        observations.append(f"Cryptographic signature field(s) present ({', '.join(sig_details)}).")
    else:
        observations.append("Standard PDF offer format checked.")

    if qr_payloads:
        observations.append(f"Decoded {len(qr_payloads)} QR code payload(s): {', '.join(qr_payloads[:3])}.")

    status = CheckStatus.SUSPICIOUS if suspicious_flags else CheckStatus.COMPLETED
    risk = RiskSeverity.HIGH if placeholders else (RiskSeverity.MEDIUM if suspicious_flags else RiskSeverity.NONE)

    return VerificationCheckResult(
        check_id="document_integrity",
        step_number=15,
        check_name="Checking document integrity",
        category="document_forensics",
        status=status,
        extracted_value=(
            f"Image OCR & Terms/Format ({len(terms_clauses)} T&C clauses, {len(qr_payloads)} QR)"
            if is_image_file
            else f"Fonts: {len(fonts)} | T&C clauses: {len(terms_clauses)} | QR: {len(qr_payloads)}"
        ),
        verified_value=(
            f"Terms & Format Verified ({len(terms_clauses)} T&C clauses, {format_elements}/6 structure)"
            if not suspicious_flags
            else f"Format/Wording anomaly detected ({len(suspicious_flags)} issue(s))"
        ),
        source="Document Format, Terms & Conditions & OpenCV QR Forensics",
        timestamp=now,
        explanation=" ".join(suspicious_flags + observations),
        risk_level=risk,
        evidence_reliability="High" if (suspicious_flags or terms_clauses) else "Medium",
        details={
            "fonts": fonts[:15],
            "image_count": image_count,
            "has_crypto_signature": has_crypto_signature,
            "qr_payloads": qr_payloads,
            "terms_clauses": terms_clauses,
            "template_placeholders": placeholders,
            "format_score": format_elements,
            "suspicious_flags": suspicious_flags,
        },
    )


async def scan_suspicious_urls(
    details: ExtractedOfferDetails, qr_payloads: List[str] | None = None
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    raw_urls = sorted(set((details.urls_found or []) + [u for u in (qr_payloads or []) if u.startswith(("http://", "https://"))]))
    all_urls: List[str] = []
    for u in raw_urls:
        u_clean = u.strip()
        if u_clean.lower().startswith(("mailto:", "tel:")):
            continue
        if u_clean.lower().startswith("www."):
            u_clean = f"https://{u_clean}"
        all_urls.append(u_clean)
    all_urls = sorted(set(all_urls))

    if not all_urls:
        return VerificationCheckResult(
            check_id="suspicious_urls",
            step_number=16,
            check_name="Scanning suspicious URLs",
            category="fraud_indicators",
            status=CheckStatus.COMPLETED,
            extracted_value="0 embedded URLs found",
            verified_value="No suspicious links detected",
            source="URL Pattern & Threat Intel Scanner",
            timestamp=now,
            explanation="No external URLs were embedded in the document text or links.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="Medium",
        )

    flagged: List[str] = []
    vt_checked = 0
    for url in all_urls[:8]:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host in URL_SHORTENERS:
            flagged.append(f"URL shortener detected: {url} (hides final destination)")
        if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", host):
            flagged.append(f"Raw IP address URL detected: {url}")
        if any(host.endswith(tld) for tld in (".tk", ".ml", ".ga", ".cf", ".gq", ".xyz", ".top", ".buzz")):
            flagged.append(f"High-abuse TLD in URL: {url}")
        safe, msg = is_safe_public_url(url)
        if not safe:
            flagged.append(f"Unsafe/local URL target: {url} ({msg})")

    # Optional Google Safe Browsing API check
    if settings.GOOGLE_SAFE_BROWSING_API_KEY and all_urls:
        try:
            async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                gsb_resp = await client.post(
                    f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={settings.GOOGLE_SAFE_BROWSING_API_KEY}",
                    json={
                        "client": {"clientId": "veritas-offer", "clientVersion": "1.0"},
                        "threatInfo": {
                            "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE"],
                            "platformTypes": ["ANY_PLATFORM"],
                            "threatEntryTypes": ["URL"],
                            "threatEntries": [{"url": u} for u in all_urls[:10]],
                        },
                    },
                )
                if gsb_resp.status_code == 200:
                    matches = gsb_resp.json().get("matches") or []
                    for m in matches:
                        flagged.append(f"Google Safe Browsing flagged {m.get('threat', {}).get('url')} as {m.get('threatType')}")
        except Exception as exc:
            logger.debug("Google Safe Browsing error: %s", exc)

    # Optional VirusTotal API check
    if settings.VIRUSTOTAL_API_KEY and all_urls:
        import base64
        try:
            async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                for u in all_urls[:3]:
                    url_id = base64.urlsafe_b64encode(u.encode()).decode().strip("=")
                    vt_resp = await client.get(
                        f"https://www.virustotal.com/api/v3/urls/{url_id}",
                        headers={"x-apikey": settings.VIRUSTOTAL_API_KEY},
                    )
                    if vt_resp.status_code == 200:
                        vt_checked += 1
                        stats = ((vt_resp.json().get("data") or {}).get("attributes") or {}).get("last_analysis_stats") or {}
                        malicious = int(stats.get("malicious", 0))
                        suspicious = int(stats.get("suspicious", 0))
                        if malicious > 0 or suspicious > 1:
                            flagged.append(f"VirusTotal flagged {u} ({malicious} malicious, {suspicious} suspicious engines)")
        except Exception as exc:
            logger.debug("VirusTotal URL check error: %s", exc)

    status = CheckStatus.SUSPICIOUS if flagged else CheckStatus.COMPLETED
    risk = RiskSeverity.HIGH if flagged else RiskSeverity.NONE

    return VerificationCheckResult(
        check_id="suspicious_urls",
        step_number=16,
        check_name="Scanning suspicious URLs",
        category="fraud_indicators",
        status=status,
        extracted_value=f"{len(all_urls)} URL(s): {', '.join(all_urls[:3])}",
        verified_value=f"{len(flagged)} flagged" if flagged else f"Clean across {len(all_urls)} URL(s)",
        source="URL Pattern Inspector" + (" & VirusTotal" if vt_checked else ""),
        timestamp=now,
        explanation=("; ".join(flagged) if flagged else f"Inspected {len(all_urls)} URL(s); no shorteners, IP links, or high-risk URL patterns found."),
        risk_level=risk,
        evidence_reliability="High" if flagged else "Medium",
        details={"urls": all_urls, "flagged": flagged, "vt_checked": vt_checked},
    )
