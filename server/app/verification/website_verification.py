from __future__ import annotations

import logging
import re
import socket
import ssl
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import FREE_EMAIL_PROVIDERS, is_safe_public_url, normalize_domain

logger = logging.getLogger(__name__)


def inspect_ssl_certificate(hostname: str, timeout: int = 6) -> Dict[str, Any]:
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((hostname, 443), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get("notAfter")
                not_before = cert.get("notBefore")
                exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc) if not_after else None
                issuer_parts = dict(x[0] for x in cert.get("issuer", [])) if cert.get("issuer") else {}
                subject_parts = dict(x[0] for x in cert.get("subject", [])) if cert.get("subject") else {}
                days_remaining = (exp_dt - datetime.now(timezone.utc)).days if exp_dt else None
                return {
                    "valid": True,
                    "expired": days_remaining is not None and days_remaining < 0,
                    "days_remaining": days_remaining,
                    "not_after": exp_dt.isoformat() if exp_dt else not_after,
                    "not_before": not_before,
                    "issuer": issuer_parts.get("organizationName") or issuer_parts.get("commonName"),
                    "subject_cn": subject_parts.get("commonName"),
                }
    except Exception as exc:
        return {"valid": False, "error": str(exc)}


async def check_urlscan_public(domain: str, timeout: int = 8) -> Optional[Dict[str, Any]]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                "https://urlscan.io/api/v1/search/",
                params={"q": f"domain:{domain}", "size": 3},
            )
            if resp.status_code == 200:
                results = resp.json().get("results") or []
                return {
                    "scan_count": len(results),
                    "latest_verdict": results[0].get("verdicts", {}) if results else None,
                    "source_url": f"https://urlscan.io/search/#domain%3A{domain}",
                }
    except Exception as exc:
        logger.debug("URLScan search error: %s", exc)
    return None


def _build_candidate_urls(raw_url: str) -> List[str]:
    cleaned = raw_url.strip()
    candidates: List[str] = []
    if cleaned.lower().startswith(("http://", "https://")):
        candidates.append(cleaned)
        parsed = urlparse(cleaned)
        host = parsed.hostname or ""
        alt_scheme = "http" if parsed.scheme.lower() == "https" else "https"
        candidates.append(cleaned.replace(f"{parsed.scheme}://", f"{alt_scheme}://", 1))
        if host.lower().startswith("www."):
            bare_host = host[4:]
            candidates.append(f"https://{bare_host}{parsed.path or ''}")
            candidates.append(f"http://{bare_host}{parsed.path or ''}")
    else:
        candidates.append(f"https://{cleaned}")
        candidates.append(f"http://{cleaned}")
        if cleaned.lower().startswith("www."):
            bare = cleaned[4:]
            candidates.append(f"https://{bare}")
            candidates.append(f"http://{bare}")
    # Preserve order without duplicates
    seen = set()
    unique: List[str] = []
    for u in candidates:
        if u not in seen:
            seen.add(u)
            unique.append(u)
    return unique


async def verify_official_website(
    details: ExtractedOfferDetails, discovered_website: Optional[str] = None
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()

    candidate_url = details.official_website or discovered_website
    if not candidate_url and details.hr_email and "@" in details.hr_email:
        email_dom = normalize_domain(details.hr_email)
        if email_dom and email_dom not in FREE_EMAIL_PROVIDERS:
            candidate_url = f"https://{email_dom}"

    if not candidate_url:
        return VerificationCheckResult(
            check_id="official_website",
            step_number=5,
            check_name="Checking the official website",
            category="website_domain",
            status=CheckStatus.SUSPICIOUS,
            extracted_value="Website not found",
            verified_value="Missing official company website",
            source="HTTP / SSL / Website Content Inspector",
            timestamp=now,
            explanation="No official company website or corporate email domain was found in the offer letter.",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
        )

    candidates = _build_candidate_urls(candidate_url)
    primary_url = candidates[0]

    safe, safe_msg = is_safe_public_url(primary_url)
    if not safe:
        return VerificationCheckResult(
            check_id="official_website",
            step_number=5,
            check_name="Checking the official website",
            category="website_domain",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=candidate_url,
            verified_value="Blocked unsafe/private URL",
            source="SSRF & URL Security Guard",
            timestamp=now,
            explanation=f"Website URL failed public-network safety check: {safe_msg}.",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
        )

    resp: Optional[httpx.Response] = None
    last_error: Optional[Exception] = None
    tried_timeout = False

    async with httpx.AsyncClient(
        timeout=settings.HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; VeritasOfferVerifier/1.0)"},
    ) as client:
        for try_url in candidates:
            ok_try, _ = is_safe_public_url(try_url)
            if not ok_try:
                continue
            try:
                r = await client.get(try_url)
                resp = r
                if r.status_code < 400 or r.status_code in (401, 403, 429):
                    break
            except httpx.TimeoutException as exc:
                tried_timeout = True
                last_error = exc
            except Exception as exc:
                last_error = exc

    if resp is None:
        if tried_timeout:
            return VerificationCheckResult(
                check_id="official_website",
                step_number=5,
                check_name="Checking the official website",
                category="website_domain",
                status=CheckStatus.SUSPICIOUS,
                extracted_value=candidate_url,
                verified_value="Website timed out / unreachable",
                source="Live HTTP/TLS Inspector",
                source_url=primary_url,
                timestamp=now,
                explanation=f"Company website '{candidate_url}' could not be reached (timed out after {settings.HTTP_TIMEOUT_SECONDS}s).",
                risk_level=RiskSeverity.HIGH,
                evidence_reliability="High",
                error_message="Website request timed out",
            )
        return VerificationCheckResult(
            check_id="official_website",
            step_number=5,
            check_name="Checking the official website",
            category="website_domain",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=candidate_url,
            verified_value="Website not found / unable to open",
            source="Live HTTP/TLS Inspector",
            source_url=primary_url,
            timestamp=now,
            explanation=f"Official company website '{candidate_url}' could not be found or opened ({last_error}).",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            error_message=str(last_error),
        )

    final_url = str(resp.url)
    redirects = [str(r.url) for r in resp.history]
    parsed_final = urlparse(final_url)
    hostname = parsed_final.hostname or ""
    ssl_info = (
        inspect_ssl_certificate(hostname, timeout=min(settings.HTTP_TIMEOUT_SECONDS, 6))
        if final_url.startswith("https://")
        else {"valid": False, "scheme": "http"}
    )

    soup = BeautifulSoup(resp.text[:250_000], "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    text_sample = soup.get_text(" ", strip=True)[:8000]

    careers_links: List[str] = []
    team_mentions: List[str] = []
    contact_links: List[str] = []
    portal_links: List[str] = []
    website_emails: set[str] = set()
    website_phones: set[str] = set()

    _email_re = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
    _phone_re = re.compile(r"(?:\+?91[\s\-().]?)?[6-9][0-9]{9}\b|\+[1-9][0-9\s\-().]{8,16}[0-9]")

    def _scrape_contacts_from_soup(page_soup: BeautifulSoup, page_text: str, base: str) -> None:
        for em in _email_re.findall(page_text):
            website_emails.add(em.lower())
        for ph in _phone_re.finditer(page_text):
            digits = re.sub(r"\D", "", ph.group(0))
            if len(digits) >= 10:
                website_phones.add(digits[-10:])
        for a in page_soup.find_all("a", href=True):
            href = a["href"].strip()
            low_h = href.lower()
            label = a.get_text(" ", strip=True).lower()
            if low_h.startswith("mailto:"):
                cand = href[7:].split("?")[0].strip().lower()
                if _email_re.fullmatch(cand):
                    website_emails.add(cand)
            elif low_h.startswith("tel:"):
                digits = re.sub(r"\D", "", href[4:])
                if len(digits) >= 10:
                    website_phones.add(digits[-10:])
            if any(k in low_h or k in label for k in ("career", "jobs", "hiring", "join-us", "openings")):
                careers_links.append(urljoin(base, href))
            if any(k in low_h or k in label for k in ("leadership", "team", "about", "management")):
                team_mentions.append(urljoin(base, href))
            if any(k in low_h or k in label for k in ("contact", "reach-us", "locations", "office")):
                contact_links.append(urljoin(base, href))
            if any(pd in low_h for pd in ("linkedin.com/", "naukri.com/", "glassdoor.", "indeed.com/", "internshala.com/", "foundit.in/")):
                portal_links.append(href)

    _scrape_contacts_from_soup(soup, text_sample, final_url)

    # Probe 1 contact/about subpage on the same domain to verify live email, phone & office location
    combined_site_text = text_sample
    site_host = normalize_domain(final_url) or ""
    same_host_contacts = [
        c for c in contact_links
        if (normalize_domain(c) or "") == site_host and c != final_url
    ]
    if same_host_contacts:
        sub_url = same_host_contacts[0]
        ok_sub, _ = is_safe_public_url(sub_url)
        if ok_sub:
            try:
                async with httpx.AsyncClient(
                    timeout=min(settings.HTTP_TIMEOUT_SECONDS, 5),
                    follow_redirects=True,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; VeritasOfferVerifier/1.0)"},
                ) as sub_client:
                    sub_resp = await sub_client.get(sub_url)
                    if sub_resp.status_code < 400:
                        sub_soup = BeautifulSoup(sub_resp.text[:150_000], "html.parser")
                        sub_txt = sub_soup.get_text(" ", strip=True)[:8000]
                        _scrape_contacts_from_soup(sub_soup, sub_txt, str(sub_resp.url))
                        combined_site_text = f"{combined_site_text} {sub_txt}"
            except Exception:
                pass

    company_name = (details.company_legal_name or details.company_trade_name or "").lower()
    brand_tokens = [
        t
        for t in company_name.replace(",", " ").split()
        if len(t) > 2
        and t not in {"private", "limited", "pvt", "ltd", "inc", "llp", "solutions", "technologies"}
    ]
    brand_matched = any(tok in (title + " " + combined_site_text).lower() for tok in brand_tokens) if brand_tokens else None

    urlscan_info = await check_urlscan_public(normalize_domain(final_url) or hostname)
    urlscan_malicious = bool(((urlscan_info or {}).get("latest_verdict") or {}).get("overall", {}).get("malicious"))

    site_lower = (title + " " + combined_site_text).lower()
    is_parked_page = any(
        kw in site_lower
        for kw in ("domain is for sale", "buy this domain", "sedoparking", "hugedomains", "parkingcrew", "godaddy.com/domainsearch")
    )
    brand_mismatch = (
        resp.status_code < 400
        and len(combined_site_text) >= 120
        and brand_matched is False
    )
    site_opened = resp.status_code < 400 or resp.status_code in (401, 403, 429)

    if urlscan_malicious:
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH
        explanation = f"Website opened at {final_url}, but external URLScan threat intelligence flagged this domain as malicious."
    elif is_parked_page:
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH
        explanation = f"Website '{final_url}' appears to be a parked or for-sale domain rather than an active company site."
    elif brand_mismatch:
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH
        explanation = f"Website '{final_url}' opened cleanly, but claimed company name '{details.company_legal_name or details.company_trade_name}' did not appear on the site."
    elif resp.status_code in (404, 410):
        status = CheckStatus.SUSPICIOUS
        risk = RiskSeverity.HIGH
        explanation = f"Claimed website URL '{final_url}' returned HTTP {resp.status_code} (page not found)."
    elif site_opened:
        status = CheckStatus.COMPLETED
        risk = RiskSeverity.NONE
        protocol = "HTTPS" if final_url.startswith("https://") else "HTTP"
        urlscan_note = (
            f" URLScan records ({urlscan_info.get('scan_count', 0)} scan(s)) show no malicious verdict."
            if urlscan_info
            else ""
        )
        contact_note = ""
        if website_emails or website_phones:
            contact_note = f" Scraped {len(website_emails)} email(s) and {len(website_phones)} phone number(s) from public pages."
        explanation = (
            f"Official website opened successfully at {final_url} ({protocol}, HTTP {resp.status_code})."
            + urlscan_note
            + contact_note
        )
    else:
        status = CheckStatus.FAILED
        risk = RiskSeverity.NONE
        explanation = f"Website at {final_url} did not open cleanly (HTTP {resp.status_code})."

    return VerificationCheckResult(
        check_id="official_website",
        step_number=5,
        check_name="Checking the official website",
        category="website_domain",
        status=status,
        extracted_value=candidate_url,
        verified_value=f"Opened ({final_url}) | HTTP {resp.status_code}" + (f" | {title[:60]}" if title else ""),
        source="Live Website Inspector & URLScan",
        source_url=final_url,
        timestamp=now,
        explanation=explanation,
        risk_level=risk,
        evidence_reliability="High" if site_opened else "Medium",
        details={
            "status_code": resp.status_code,
            "final_url": final_url,
            "redirects": redirects,
            "ssl": ssl_info,
            "title": title,
            "brand_matched": brand_matched,
            "careers_links": sorted(set(careers_links))[:5],
            "team_mentions": sorted(set(team_mentions))[:5],
            "contact_links": sorted(set(contact_links))[:4],
            "portal_links": sorted(set(portal_links))[:8],
            "website_emails": sorted(website_emails)[:10],
            "website_phones": sorted(website_phones)[:10],
            "website_text_sample": combined_site_text[:4000],
            "urlscan": urlscan_info,
        },
    )
