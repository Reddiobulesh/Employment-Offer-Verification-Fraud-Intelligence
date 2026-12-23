from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

import dns.resolver

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import FREE_EMAIL_PROVIDERS, normalize_domain, validate_email_syntax

COMMON_DKIM_SELECTORS = ("default", "google", "selector1", "selector2", "k1", "s1", "mail")


def _resolve_txt(name: str, timeout: int) -> List[str]:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    try:
        ans = resolver.resolve(name, "TXT")
        return ["".join(s.decode("utf-8", errors="ignore") if isinstance(s, bytes) else str(s) for s in r.strings) if hasattr(r, "strings") else str(r).strip('"') for r in ans]
    except Exception:
        return []


def _resolve_mx(domain: str, timeout: int) -> List[str]:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    try:
        ans = resolver.resolve(domain, "MX")
        return [str(r.exchange).rstrip(".") for r in ans]
    except Exception:
        return []


async def verify_email_authentication(details: ExtractedOfferDetails) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    email = details.hr_email or (details.emails_found[0] if details.emails_found else None)

    if not email:
        return VerificationCheckResult(
            check_id="email_authentication",
            step_number=8,
            check_name="Checking email authentication",
            category="email_authenticity",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="DNS MX / SPF / DKIM / DMARC Inspector",
            timestamp=now,
            explanation="No HR or contact email address was found in the offer letter.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    valid_syntax, syntax_msg = validate_email_syntax(email)
    if not valid_syntax:
        return VerificationCheckResult(
            check_id="email_authentication",
            step_number=8,
            check_name="Checking email authentication",
            category="email_authenticity",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=email,
            verified_value="Invalid email syntax",
            source="Email Syntax Validator",
            timestamp=now,
            explanation=syntax_msg,
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
        )

    email_domain = normalize_domain(email) or ""
    website_domain = normalize_domain(details.official_website) if details.official_website else None
    is_free_provider = email_domain in FREE_EMAIL_PROVIDERS

    mx_records = _resolve_mx(email_domain, settings.DNS_TIMEOUT_SECONDS)
    txt_records = _resolve_txt(email_domain, settings.DNS_TIMEOUT_SECONDS)
    spf_records = [r for r in txt_records if "v=spf1" in r.lower()]
    dmarc_records = _resolve_txt(f"_dmarc.{email_domain}", settings.DNS_TIMEOUT_SECONDS)
    dmarc_valid = [r for r in dmarc_records if "v=dmarc1" in r.lower()]

    dkim_found: Dict[str, str] = {}
    for sel in COMMON_DKIM_SELECTORS:
        recs = _resolve_txt(f"{sel}._domainkey.{email_domain}", settings.DNS_TIMEOUT_SECONDS)
        if any("v=dkim1" in r.lower() or "p=" in r.lower() for r in recs):
            dkim_found[sel] = recs[0][:120]

    domain_matches_website = None
    if website_domain:
        domain_matches_website = (
            email_domain == website_domain
            or email_domain.endswith(f".{website_domain}")
            or website_domain.endswith(f".{email_domain}")
        )

    warnings: List[str] = []
    if is_free_provider:
        warnings.append(f"Uses free webmail provider '{email_domain}' rather than a corporate domain (warning sign, not proof of fraud on its own)")
    if domain_matches_website is False:
        warnings.append(f"Email domain '{email_domain}' does not match official website domain '{website_domain}'")
    if not mx_records:
        warnings.append(f"No MX records found for '{email_domain}'")
    if not spf_records:
        warnings.append("SPF record missing (not proof of fraud alone)")
    if not dmarc_valid:
        warnings.append("DMARC policy missing (not proof of fraud alone)")

    if not mx_records or domain_matches_website is False or is_free_provider:
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH if (not mx_records or domain_matches_website is False) else RiskSeverity.MEDIUM
    else:
        status = CheckStatus.COMPLETED
        risk = RiskSeverity.NONE

    summary_bits = [
        f"MX:{len(mx_records)}",
        f"SPF:{'Yes' if spf_records else 'No'}",
        f"DMARC:{'Yes' if dmarc_valid else 'No'}",
        f"DKIM:{','.join(dkim_found.keys()) if dkim_found else 'None probed'}",
    ]
    explanation = (
        f"Email domain '{email_domain}' checked ({', '.join(summary_bits)}). "
        + ("; ".join(warnings) + ". " if warnings else "Corporate domain DNS authentication records are present. ")
        + "Note: DNS records verify domain configuration, not the actual sender's identity."
    )

    return VerificationCheckResult(
        check_id="email_authentication",
        step_number=8,
        check_name="Checking email authentication",
        category="email_authenticity",
        status=status,
        extracted_value=email,
        verified_value=" | ".join(summary_bits),
        source="DNS MX / SPF / DKIM / DMARC Resolver",
        timestamp=now,
        explanation=explanation,
        risk_level=risk,
        evidence_reliability="High",
        details={
            "email": email,
            "email_domain": email_domain,
            "website_domain": website_domain,
            "domain_matches_website": domain_matches_website,
            "is_free_provider": is_free_provider,
            "mx_records": mx_records,
            "spf_records": spf_records,
            "dmarc_records": dmarc_valid,
            "dkim_selectors_found": dkim_found,
        },
    )
