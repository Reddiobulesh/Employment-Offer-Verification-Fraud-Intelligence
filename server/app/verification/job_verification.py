from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import is_safe_public_url

logger = logging.getLogger(__name__)

_SUSPICIOUS_ROLE_RE = re.compile(
    r"(?i)\b(copy[\s-]paste|captcha\s+typing|form\s+filling|part[\s-]time\s+typing|daily\s+payout|sms\s+sending|ad\s+clicking)\b"
)


def _slugify(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (val or "").lower()).strip("-")


async def _probe_portal_url(
    portal_name: str,
    url: str,
    match_tokens: List[str],
    timeout: int,
) -> Dict[str, Any]:
    ok_url, _ = is_safe_public_url(url)
    if not ok_url:
        return {"portal": portal_name, "url": url, "state": "blocked_unsafe", "matched": False}
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        async with httpx.AsyncClient(timeout=min(timeout, 5), follow_redirects=True, headers=headers) as client:
            resp = await client.get(url)
            if resp.status_code in (401, 403, 429, 999):
                return {
                    "portal": portal_name,
                    "url": str(resp.url),
                    "state": f"anti_bot_or_login_wall (HTTP {resp.status_code})",
                    "matched": False,
                }
            if resp.status_code >= 400:
                return {
                    "portal": portal_name,
                    "url": str(resp.url),
                    "state": f"http_{resp.status_code}",
                    "matched": False,
                }
            page_text = BeautifulSoup(resp.text[:250_000], "html.parser").get_text(" ", strip=True).lower()
            matched = bool(match_tokens) and sum(1 for tok in match_tokens if tok in page_text) >= min(2, len(match_tokens))
            return {
                "portal": portal_name,
                "url": str(resp.url),
                "state": "matched" if matched else "accessible_no_direct_match",
                "matched": matched,
            }
    except Exception as exc:
        return {"portal": portal_name, "url": url, "state": f"unreachable ({type(exc).__name__})", "matched": False}


async def verify_job_listings(
    details: ExtractedOfferDetails, website_data: Optional[Dict[str, Any]] = None
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    designation = details.job_designation
    job_id = details.job_id
    company_name = details.company_trade_name or details.company_legal_name or ""

    if not designation and not job_id:
        return VerificationCheckResult(
            check_id="job_listings",
            step_number=11,
            check_name="Checking job listings",
            category="job_verification",
            status=CheckStatus.SUSPICIOUS,
            extracted_value="Job role / designation not found",
            verified_value="Missing job role or position",
            source="Company Careers & Job Portals (LinkedIn, Naukri, Indeed)",
            timestamp=now,
            explanation="No job designation, position title, or job ID was found in the offer letter.",
            risk_level=RiskSeverity.MEDIUM,
            evidence_reliability="High",
        )

    if designation and _SUSPICIOUS_ROLE_RE.search(designation):
        return VerificationCheckResult(
            check_id="job_listings",
            step_number=11,
            check_name="Checking job listings",
            category="job_verification",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=designation,
            verified_value="High-risk bait job title pattern",
            source="Job Role & Portal Consistency Engine",
            timestamp=now,
            explanation=f"Extracted role '{designation}' matches known fraudulent part-time/data-entry bait job titles.",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            details={"designation": designation, "suspicious_role": True},
        )

    careers_links: List[str] = list((website_data or {}).get("careers_links") or [])
    final_site_url = (website_data or {}).get("final_url")
    if final_site_url and not careers_links:
        base = final_site_url.rstrip("/")
        careers_links = [f"{base}/careers", f"{base}/jobs"]

    role_tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]{2,}", designation or "")][:3]
    company_tokens = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]{2,}", company_name)
        if w.lower() not in {"pvt", "ltd", "private", "limited", "inc", "llp"}
    ][:2]
    match_tokens = list(dict.fromkeys((company_tokens + role_tokens) + ([job_id.lower()] if job_id else [])))

    probe_tasks = []
    for idx, c_url in enumerate(careers_links[:2]):
        probe_tasks.append(_probe_portal_url(f"Company Careers #{idx + 1}", c_url, role_tokens or match_tokens, settings.HTTP_TIMEOUT_SECONDS))

    site_portal_links: List[str] = list((website_data or {}).get("portal_links") or []) + list(details.portal_urls_found or [])
    linkedin_company_urls = [u for u in site_portal_links if "linkedin.com" in u.lower()]

    query_str = quote_plus(f"{company_name} {designation or ''}".strip())
    company_slug = _slugify(company_name)
    role_slug = _slugify(designation or "")

    # LinkedIn direct public job postings search + company profile link
    if linkedin_company_urls:
        probe_tasks.append(_probe_portal_url("LinkedIn Company", linkedin_company_urls[0], company_tokens or match_tokens, settings.HTTP_TIMEOUT_SECONDS))
    elif company_slug:
        probe_tasks.append(_probe_portal_url("LinkedIn Company", f"https://www.linkedin.com/company/{company_slug}/", company_tokens, settings.HTTP_TIMEOUT_SECONDS))

    if query_str:
        probe_tasks.append(
            _probe_portal_url(
                "LinkedIn Jobs",
                f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={query_str}",
                match_tokens,
                settings.HTTP_TIMEOUT_SECONDS,
            )
        )

    # Naukri, Indeed, Foundit, Internshala direct portal checks
    if company_slug:
        probe_tasks.append(_probe_portal_url("Naukri", f"https://www.naukri.com/{company_slug}-jobs", match_tokens, settings.HTTP_TIMEOUT_SECONDS))
    elif role_slug:
        probe_tasks.append(_probe_portal_url("Naukri", f"https://www.naukri.com/{role_slug}-jobs", role_tokens, settings.HTTP_TIMEOUT_SECONDS))

    if query_str:
        probe_tasks.append(_probe_portal_url("Indeed India", f"https://in.indeed.com/jobs?q={query_str}", match_tokens, settings.HTTP_TIMEOUT_SECONDS))
        probe_tasks.append(_probe_portal_url("Foundit", f"https://www.foundit.in/srp/results?query={query_str}", match_tokens, settings.HTTP_TIMEOUT_SECONDS))
        if designation and "intern" in designation.lower() and role_slug:
            probe_tasks.append(_probe_portal_url("Internshala", f"https://internshala.com/internships/{role_slug}-internship/", role_tokens, settings.HTTP_TIMEOUT_SECONDS))

    portal_results = await asyncio.gather(*probe_tasks) if probe_tasks else []
    matched_portals = [p for p in portal_results if p.get("matched")]

    if matched_portals:
        top = matched_portals[0]
        return VerificationCheckResult(
            check_id="job_listings",
            step_number=11,
            check_name="Checking job listings",
            category="job_verification",
            status=CheckStatus.COMPLETED,
            extracted_value=f"{designation or ''} {f'({job_id})' if job_id else ''}".strip(),
            verified_value=f"Matched on {', '.join(p['portal'] for p in matched_portals)}",
            source=", ".join(p["portal"] for p in matched_portals[:3]),
            source_url=top.get("url"),
            timestamp=now,
            explanation=(
                f"Role '{designation}' and/or company references matched on: "
                + ", ".join(p["portal"] for p in matched_portals)
                + "."
            ),
            risk_level=RiskSeverity.NONE,
            evidence_reliability="High",
            details={"designation": designation, "portals_checked": portal_results},
        )

    # Check configured Adzuna job search API if available
    if settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY and designation:
        try:
            async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                resp = await client.get(
                    "https://api.adzuna.com/v1/api/jobs/in/search/1",
                    params={
                        "app_id": settings.ADZUNA_APP_ID,
                        "app_key": settings.ADZUNA_APP_KEY,
                        "what": designation,
                        "company": company_name,
                        "results_per_page": 3,
                    },
                )
                if resp.status_code == 200:
                    results = resp.json().get("results") or []
                    if results:
                        top = results[0]
                        return VerificationCheckResult(
                            check_id="job_listings",
                            step_number=11,
                            check_name="Checking job listings",
                            category="job_verification",
                            status=CheckStatus.COMPLETED,
                            extracted_value=designation,
                            verified_value=f"Matched listing: {top.get('title')} at {(top.get('company') or {}).get('display_name')}",
                            source="Adzuna Public Jobs API",
                            source_url=top.get("redirect_url"),
                            timestamp=now,
                            explanation="Matching public job advertisement found via Adzuna Jobs API.",
                            risk_level=RiskSeverity.NONE,
                            evidence_reliability="Medium",
                            details={"designation": designation, "portals_checked": portal_results},
                        )
        except Exception as exc:
            logger.debug("Adzuna check error: %s", exc)

    portal_summary = ", ".join(f"{p['portal']} ({p['state']})" for p in portal_results[:5])
    return VerificationCheckResult(
        check_id="job_listings",
        step_number=11,
        check_name="Checking job listings",
        category="job_verification",
        status=CheckStatus.UNAVAILABLE,
        extracted_value=f"{designation or 'N/A'} {f'({job_id})' if job_id else ''}".strip(),
        source="Company Careers, LinkedIn, Naukri, Indeed & Foundit",
        source_url=(portal_results[0]["url"] if portal_results else None),
        timestamp=now,
        explanation=(
            f"Checked live job portals ({portal_summary or 'none configured'}). "
            "No public match was directly readable (portals may block automated bots or the closed requisition may already be archived). Treated as unverified, not fraud."
        ),
        risk_level=RiskSeverity.NONE,
        evidence_reliability="N/A",
        details={"designation": designation, "portals_checked": portal_results},
    )
