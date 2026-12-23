from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import dns.resolver
import httpx
import whois

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import FREE_EMAIL_PROVIDERS, normalize_domain

logger = logging.getLogger(__name__)


def _parse_dt(val: Any) -> Optional[datetime]:
    if isinstance(val, list) and val:
        val = val[0]
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str):
        for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(val[:25], fmt)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


async def _query_rdap(domain: str, timeout: int) -> Optional[Dict[str, Any]]:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(f"https://rdap.org/domain/{domain}")
            if resp.status_code != 200:
                return None
            data = resp.json()
            created = None
            expires = None
            for ev in data.get("events", []):
                action = ev.get("eventAction")
                if action == "registration":
                    created = _parse_dt(ev.get("eventDate"))
                elif action == "expiration":
                    expires = _parse_dt(ev.get("eventDate"))
            registrar = None
            for ent in data.get("entities", []):
                if "registrar" in (ent.get("roles") or []):
                    vcard = ent.get("vcardArray") or []
                    if len(vcard) > 1:
                        for prop in vcard[1]:
                            if prop[0] == "fn":
                                registrar = prop[3]
            return {
                "creation_date": created,
                "expiration_date": expires,
                "registrar": registrar,
                "source": "RDAP (rdap.org)",
                "source_url": f"https://rdap.org/domain/{domain}",
            }
    except Exception as exc:
        logger.debug("RDAP lookup error for %s: %s", domain, exc)
        return None


def _detect_lookalike_patterns(domain: str) -> List[str]:
    flags: List[str] = []
    if domain.startswith("xn--") or ".xn--" in domain:
        flags.append("Internationalized punycode domain (potential homograph spoofing)")
    if any(suffix in domain for suffix in ("-careers.", "-jobs.", "-hr.", "-onboarding.", "recruitment-")):
        flags.append("Domain contains job/HR-themed hyphenation often seen in impersonation domains")
    if domain.count("-") >= 2:
        flags.append("Multiple hyphens in domain name")
    return flags


def _target_domain(details: ExtractedOfferDetails, discovered_website: Optional[str] = None) -> Optional[str]:
    if details.official_website:
        d = normalize_domain(details.official_website)
        if d:
            return d
    if discovered_website:
        d = normalize_domain(discovered_website)
        if d:
            return d
    if details.hr_email and "@" in details.hr_email:
        d = normalize_domain(details.hr_email)
        if d and d not in FREE_EMAIL_PROVIDERS:
            return d
    return None


async def verify_domain_age(
    details: ExtractedOfferDetails, discovered_website: Optional[str] = None
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    domain = _target_domain(details, discovered_website=discovered_website)

    if not domain:
        return VerificationCheckResult(
            check_id="domain_age",
            step_number=6,
            check_name="Checking domain age",
            category="website_domain",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="WHOIS / RDAP Registry",
            timestamp=now,
            explanation="No corporate domain available to evaluate domain registration age.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    creation_dt: Optional[datetime] = None
    expiration_dt: Optional[datetime] = None
    registrar: Optional[str] = None
    source_name = "RDAP"
    source_url = f"https://rdap.org/domain/{domain}"

    rdap_data = await _query_rdap(domain, settings.WHOIS_TIMEOUT_SECONDS)
    if rdap_data:
        creation_dt = rdap_data.get("creation_date")
        expiration_dt = rdap_data.get("expiration_date")
        registrar = rdap_data.get("registrar")

    if creation_dt is None:
        try:
            w = whois.whois(domain)
            creation_dt = _parse_dt(w.creation_date)
            expiration_dt = expiration_dt or _parse_dt(w.expiration_date)
            registrar = registrar or (w.registrar if isinstance(w.registrar, str) else None)
            source_name = "WHOIS"
        except Exception as exc:
            logger.debug("WHOIS lookup error for %s: %s", domain, exc)

    lookalike_flags = _detect_lookalike_patterns(domain)

    if creation_dt is None:
        return VerificationCheckResult(
            check_id="domain_age",
            step_number=6,
            check_name="Checking domain age",
            category="website_domain",
            status=CheckStatus.UNAVAILABLE,
            extracted_value=domain,
            verified_value="Registration date unavailable",
            source="RDAP / WHOIS",
            source_url=source_url,
            timestamp=now,
            explanation="Could not determine domain creation date from RDAP or WHOIS.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
            error_message="Domain creation date unavailable via RDAP/WHOIS",
            details={"domain": domain, "lookalike_flags": lookalike_flags},
        )

    age_days = max((now - creation_dt).days, 0)
    age_years = round(age_days / 365.25, 2)

    if lookalike_flags:
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH
        msg = (
            f"Domain '{domain}' triggered lookalike/impersonation patterns: "
            + "; ".join(lookalike_flags)
            + f" (Registered {creation_dt.date().isoformat()}, ~{age_years} yrs)."
        )
    else:
        status = CheckStatus.COMPLETED
        risk = RiskSeverity.NONE
        msg = f"Domain '{domain}' was registered on {creation_dt.date().isoformat()} (~{age_years} years)."

    return VerificationCheckResult(
        check_id="domain_age",
        step_number=6,
        check_name="Checking domain age",
        category="website_domain",
        status=status,
        extracted_value=domain,
        verified_value=f"Created {creation_dt.date().isoformat()} (~{age_years} yrs) | Registrar: {registrar or 'N/A'}",
        source=f"{source_name} Domain Registry",
        source_url=source_url,
        timestamp=now,
        explanation=msg,
        risk_level=risk,
        evidence_reliability="High",
        details={
            "domain": domain,
            "creation_date": creation_dt.isoformat(),
            "expiration_date": expiration_dt.isoformat() if expiration_dt else None,
            "domain_age_days": age_days,
            "domain_age_years": age_years,
            "registrar": registrar,
            "lookalike_flags": lookalike_flags,
        },
    )


async def verify_dns_records(
    details: ExtractedOfferDetails, discovered_website: Optional[str] = None
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    domain = _target_domain(details, discovered_website=discovered_website)

    if not domain:
        return VerificationCheckResult(
            check_id="dns_records",
            step_number=7,
            check_name="Checking DNS records",
            category="website_domain",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="DNS Resolver",
            timestamp=now,
            explanation="No corporate domain available for DNS resolution.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    resolver = dns.resolver.Resolver()
    resolver.lifetime = settings.DNS_TIMEOUT_SECONDS
    records: Dict[str, List[str]] = {"A": [], "AAAA": [], "MX": [], "NS": [], "TXT": [], "CNAME": []}
    network_errors = 0

    for rtype in records:
        try:
            ans = resolver.resolve(domain, rtype)
            if rtype == "TXT":
                records[rtype] = [
                    "".join(
                        s.decode("utf-8", errors="ignore") if isinstance(s, bytes) else str(s)
                        for s in r.strings
                    )
                    if hasattr(r, "strings")
                    else str(r).strip('"')
                    for r in ans
                ][:10]
            else:
                records[rtype] = [str(r).strip().rstrip(".") for r in ans][:10]
        except (dns.resolver.Timeout, dns.resolver.NoNameservers):
            network_errors += 1
            records[rtype] = []
        except Exception:
            records[rtype] = []

    spf_records = [r for r in records["TXT"] if "v=spf1" in r.lower()]
    dmarc_records: List[str] = []
    try:
        dmarc_ans = resolver.resolve(f"_dmarc.{domain}", "TXT")
        dmarc_records = [str(r).strip('"') for r in dmarc_ans if "v=dmarc1" in str(r).lower()][:3]
    except Exception:
        dmarc_records = []

    dkim_selectors: List[str] = []
    for sel in ("default", "google", "selector1", "selector2", "k1"):
        try:
            dkim_ans = resolver.resolve(f"{sel}._domainkey.{domain}", "TXT")
            if any("dkim" in str(r).lower() or "p=" in str(r).lower() for r in dkim_ans):
                dkim_selectors.append(sel)
        except Exception:
            continue

    mail_domain_mx: List[str] = list(records["MX"])
    mail_domain = (
        normalize_domain(details.hr_email)
        if details.hr_email and "@" in details.hr_email
        else None
    )
    if mail_domain and mail_domain != domain and mail_domain not in FREE_EMAIL_PROVIDERS:
        try:
            m_ans = resolver.resolve(mail_domain, "MX")
            mail_domain_mx = [str(r.exchange).rstrip(".") for r in m_ans][:6]
        except Exception:
            mail_domain_mx = []

    if not records["A"] and not records["AAAA"] and not records["MX"] and not records["NS"] and not records["CNAME"]:
        if network_errors >= 4:
            return VerificationCheckResult(
                check_id="dns_records",
                step_number=7,
                check_name="Checking DNS records",
                category="website_domain",
                status=CheckStatus.UNAVAILABLE,
                extracted_value=domain,
                verified_value="DNS resolver unreachable or timed out",
                source="DNS Resolver (dnspython)",
                timestamp=now,
                explanation=f"DNS resolution for '{domain}' timed out or could not reach nameservers.",
                risk_level=RiskSeverity.NONE,
                evidence_reliability="N/A",
                details={"domain": domain, "records": records},
            )
        return VerificationCheckResult(
            check_id="dns_records",
            step_number=7,
            check_name="Checking DNS records",
            category="website_domain",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=domain,
            verified_value="No active A, AAAA, MX, NS, or CNAME records found",
            source="DNS Resolver (dnspython)",
            timestamp=now,
            explanation=f"Domain '{domain}' returned no active DNS A, AAAA, MX, NS, or CNAME records.",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            details={"domain": domain, "records": records},
        )

    sec_bits = [
        f"SPF:{'Yes' if spf_records else 'No'}",
        f"DMARC:{'Yes' if dmarc_records else 'No'}",
        f"DKIM:{','.join(dkim_selectors) if dkim_selectors else 'No'}",
    ]
    high_abuse_tlds = (".tk", ".ml", ".ga", ".cf", ".gq", ".xyz", ".top", ".buzz", ".info")
    lookalike_dns = _detect_lookalike_patterns(domain)
    if any(domain.endswith(tld) for tld in high_abuse_tlds):
        lookalike_dns.append(f"Domain uses high-abuse/cheap TLD ({domain.split('.')[-1]})")

    if lookalike_dns or (mail_domain == domain and len(records["MX"]) == 0):
        dns_issues: List[str] = list(lookalike_dns)
        if mail_domain == domain and len(records["MX"]) == 0:
            dns_issues.append(f"Domain '{domain}' has no MX records to receive corporate email for '{details.hr_email}'")
        return VerificationCheckResult(
            check_id="dns_records",
            step_number=7,
            check_name="Checking DNS records",
            category="website_domain",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=domain,
            verified_value=f"A:{len(records['A'])} | MX:{len(records['MX'])} | NS:{len(records['NS'])} | {' | '.join(sec_bits)}",
            source="DNS Resolver (A/AAAA/MX/NS/TXT/SPF/DMARC/DKIM)",
            timestamp=now,
            explanation="; ".join(dns_issues) + ".",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            details={
                "domain": domain,
                "records": records,
                "spf_records": spf_records,
                "dmarc_records": dmarc_records,
                "dkim_selectors": dkim_selectors,
                "mail_domain": mail_domain,
                "mail_domain_mx": mail_domain_mx,
                "dns_issues": dns_issues,
            },
        )

    return VerificationCheckResult(
        check_id="dns_records",
        step_number=7,
        check_name="Checking DNS records",
        category="website_domain",
        status=CheckStatus.COMPLETED,
        extracted_value=domain,
        verified_value=f"A:{len(records['A'])} | MX:{len(records['MX'])} | NS:{len(records['NS'])} | {' | '.join(sec_bits)}",
        source="DNS Resolver (A/AAAA/MX/NS/TXT/SPF/DMARC/DKIM)",
        timestamp=now,
        explanation=(
            f"Active DNS infrastructure verified for '{domain}' "
            f"({len(records['A'])} A, {len(records['AAAA'])} AAAA, {len(records['MX'])} MX, {len(records['NS'])} NS, "
            f"{'SPF active' if spf_records else 'no SPF'}, {'DMARC active' if dmarc_records else 'no DMARC'})."
        ),
        risk_level=RiskSeverity.NONE,
        evidence_reliability="High",
        details={
            "domain": domain,
            "records": records,
            "spf_records": spf_records,
            "dmarc_records": dmarc_records,
            "dkim_selectors": dkim_selectors,
            "mail_domain": mail_domain,
            "mail_domain_mx": mail_domain_mx,
        },
    )
