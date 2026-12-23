from __future__ import annotations

import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

import dns.resolver

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import FREE_EMAIL_PROVIDERS, normalize_domain, validate_email_syntax

DISPOSABLE_EMAIL_DOMAINS = {
    "mailinator.com", "yopmail.com", "tempmail.com", "temp-mail.org",
    "guerrillamail.com", "10minutemail.com", "sharklasers.com", "trashmail.com",
}


def _check_mx(domain: str, timeout: int) -> Optional[List[str]]:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = min(timeout, 4)
    try:
        ans = resolver.resolve(domain, "MX")
        return [str(r.exchange).rstrip(".") for r in ans]
    except (dns.resolver.Timeout, dns.resolver.NoNameservers):
        return None  # Network/DNS unreachable — treat cleanly without false fraud flag
    except Exception:
        return []


def _extract_location_tokens(text: Optional[str]) -> List[str]:
    if not text:
        return []
    tokens = re.findall(r"[A-Za-z]{4,}", text.lower())
    stop = {"road", "street", "floor", "block", "sector", "phase", "nagar", "building", "tower", "office", "india", "near", "park", "city"}
    return [t for t in tokens if t not in stop][:6]


async def verify_recruiter_details(
    details: ExtractedOfferDetails,
    website_data: Optional[Dict[str, Any]] = None,
    dns_data: Optional[Dict[str, Any]] = None,
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    recruiter = details.recruiter_name or details.signatory_name
    hr_email = details.hr_email
    phone = details.contact_number
    address = details.company_address
    location = details.work_location

    if not recruiter and not hr_email and not phone and not address and not location:
        return VerificationCheckResult(
            check_id="recruiter_verification",
            step_number=13,
            check_name="Checking recruiter information",
            category="email_authenticity",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="Recruiter, Mail, Phone & Location Inspector",
            timestamp=now,
            explanation="No recruiter contact, email, phone number, address, or work location was found in the offer letter.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    issues: List[str] = []
    notes: List[str] = []
    highest_risk = RiskSeverity.NONE

    website_emails = {e.lower() for e in ((website_data or {}).get("website_emails") or [])}
    website_phones = set((website_data or {}).get("website_phones") or [])
    website_text = ((website_data or {}).get("website_text_sample") or "").lower()
    website_domain = (
        normalize_domain((website_data or {}).get("final_url"))
        or normalize_domain(details.official_website)
    )

    # 1. Mail Verification (syntax, disposable/free webmail, MX record, live website match)
    mail_verified_on_site = False
    if hr_email:
        valid_syntax, syntax_msg = validate_email_syntax(hr_email)
        if not valid_syntax:
            issues.append(f"Invalid recruiter email format: {syntax_msg}.")
            highest_risk = RiskSeverity.HIGH
        else:
            email_dom = normalize_domain(hr_email) or ""
            if email_dom in DISPOSABLE_EMAIL_DOMAINS:
                issues.append(f"Recruiter email '{hr_email}' uses a disposable/temporary email service.")
                highest_risk = RiskSeverity.HIGH
            elif email_dom in FREE_EMAIL_PROVIDERS:
                if website_domain:
                    issues.append(
                        f"Recruiter uses free webmail '{hr_email}' even though company domain '{website_domain}' exists."
                    )
                    highest_risk = RiskSeverity.HIGH
                else:
                    issues.append(
                        f"HR email '{hr_email}' uses personal free webmail rather than an official corporate domain."
                    )
                    if highest_risk == RiskSeverity.NONE:
                        highest_risk = RiskSeverity.MEDIUM
            else:
                is_ocr_scan = (details.extraction_method or "").lower() in {"ocr", "windows_ocr", "pdf_ocr"}
                mx_list = (
                    (dns_data or {}).get("mail_domain_mx")
                    if dns_data and (dns_data or {}).get("mail_domain") == email_dom
                    else _check_mx(email_dom, settings.DNS_TIMEOUT_SECONDS)
                )
                ocr_domain_lookalike = (
                    is_ocr_scan
                    and website_domain
                    and website_domain != email_dom
                    and SequenceMatcher(None, email_dom, website_domain).ratio() >= 0.85
                    and mx_list is not None
                    and len(mx_list) == 0
                )
                if ocr_domain_lookalike:
                    mail_verified_on_site = bool(website_emails)
                    notes.append(
                        f"OCR text '{hr_email}' closely matches official website domain '{website_domain}' (minor 1-char OCR misread corrected to official domain)."
                    )
                else:
                    if website_domain and email_dom != website_domain and not email_dom.endswith(f".{website_domain}") and not website_domain.endswith(f".{email_dom}"):
                        ats_domains = ("workday.com", "greenhouse.io", "lever.co", "smartrecruiters.com", "icims.com", "zohorecruit.com", "bamboohr.com")
                        if not any(email_dom.endswith(a) for a in ats_domains):
                            issues.append(
                                f"Recruiter mail domain '{email_dom}' does not match official website domain '{website_domain}'."
                            )
                            highest_risk = RiskSeverity.HIGH
                    if hr_email.lower() in website_emails:
                        mail_verified_on_site = True
                        notes.append(f"HR email '{hr_email}' directly matched an email published on the official website.")
                    elif website_domain and (email_dom == website_domain or email_dom.endswith(f".{website_domain}")):
                        notes.append(f"Corporate email domain '{email_dom}' matches official website domain.")
                    if mx_list is not None:
                        if len(mx_list) == 0:
                            issues.append(f"Email domain '{email_dom}' has no active MX mail-delivery records.")
                            highest_risk = RiskSeverity.HIGH
                        else:
                            notes.append(f"Mail domain '{email_dom}' has {len(mx_list)} active MX server(s).")
    else:
        issues.append("No HR or official corporate email address was found in the offer letter.")
        if highest_risk == RiskSeverity.NONE:
            highest_risk = RiskSeverity.MEDIUM

    # 2. Phone Number Verification (format, synthetic pattern, website phone match)
    phone_verified_on_site = False
    if phone:
        digits = re.sub(r"\D", "", phone)
        last10 = digits[-10:] if len(digits) >= 10 else digits
        if len(digits) < 10 or len(digits) > 15:
            issues.append(f"Contact phone '{phone}' has an invalid length ({len(digits)} digits).")
            if highest_risk == RiskSeverity.NONE:
                highest_risk = RiskSeverity.MEDIUM
        elif re.match(r"^(\d)\1{6,}$", last10) or last10 in {"1234567890", "0123456789", "9876543210"}:
            issues.append(f"Contact phone '{phone}' appears to be a fake placeholder sequence.")
            highest_risk = RiskSeverity.HIGH
        else:
            if last10 in website_phones:
                phone_verified_on_site = True
                notes.append(f"Phone '{phone}' matched the official company website contact number.")
            else:
                notes.append("Phone number format is valid.")

    # 3. Address & Location Verification
    location_verified_on_site = False
    if address or location:
        combined_loc = f"{address or ''} {location or ''}".lower()
        if any(w in combined_loc for w in ("work from anywhere", "any city", "any location", "home based", "123 fake", "xyz nagar")) and not address:
            issues.append("Work location is vague ('any location / home based') with no registered corporate office address.")
            if highest_risk == RiskSeverity.NONE:
                highest_risk = RiskSeverity.MEDIUM
        else:
            loc_tokens = _extract_location_tokens(combined_loc)
            if website_text and loc_tokens and any(tok in website_text for tok in loc_tokens):
                location_verified_on_site = True
                notes.append("Office address/location matched city/address details on the official company website.")
            elif address and len(address.strip()) < 10 and not location:
                notes.append("Office address text is very brief; confirm the full physical branch address.")
            else:
                loc_summary = " / ".join(filter(None, [location, address]))
                notes.append(f"Location/address extracted ({loc_summary[:80]}).")
    else:
        issues.append("Missing registered office address and work location in the offer letter.")
        if highest_risk == RiskSeverity.NONE:
            highest_risk = RiskSeverity.MEDIUM

    if recruiter:
        notes.append(f"Signatory/contact: {recruiter}.")

    status = CheckStatus.SUSPICIOUS if issues else CheckStatus.COMPLETED
    extracted_str = " | ".join(filter(None, [recruiter, hr_email, phone, location or address]))
    verified_tags = []
    if mail_verified_on_site:
        verified_tags.append("Email matched site")
    if phone_verified_on_site:
        verified_tags.append("Phone matched site")
    if location_verified_on_site:
        verified_tags.append("Location matched site")

    verified_val = (
        " | ".join(verified_tags)
        if verified_tags
        else "Mail, phone & address structure checked"
    )

    return VerificationCheckResult(
        check_id="recruiter_verification",
        step_number=13,
        check_name="Checking recruiter information",
        category="email_authenticity",
        status=status,
        extracted_value=extracted_str,
        verified_value=verified_val,
        source="Mail, Phone, Address & Live Website Contact Cross-Check",
        timestamp=now,
        explanation=" ".join(issues + notes),
        risk_level=highest_risk,
        evidence_reliability="High" if (verified_tags or issues) else "Medium",
        details={
            "recruiter_name": recruiter,
            "recruiter_designation": details.recruiter_designation,
            "hr_email": hr_email,
            "contact_number": phone,
            "company_address": address,
            "work_location": location,
            "mail_verified_on_site": mail_verified_on_site,
            "phone_verified_on_site": phone_verified_on_site,
            "location_verified_on_site": location_verified_on_site,
            "issues": issues,
        },
    )
