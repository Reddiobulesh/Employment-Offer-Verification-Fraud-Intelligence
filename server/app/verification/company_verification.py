from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

from app.config import get_settings
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import is_safe_public_url, normalize_domain, validate_cin

logger = logging.getLogger(__name__)

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|llp|inc\.?|corporation|corp\.?|llc)\b",
    re.IGNORECASE,
)


def _clean_company_query(name: str) -> str:
    cleaned = _LEGAL_SUFFIX_RE.sub("", name or "").strip(" ,.-")
    return re.sub(r"\s+", " ", cleaned) or (name or "").strip()

ROC_STATE_CODES = {
    "AN": "Andaman & Nicobar", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh",
    "AS": "Assam", "BR": "Bihar", "CH": "Chandigarh", "CT": "Chhattisgarh",
    "DD": "Daman & Diu", "DL": "Delhi", "DN": "Dadra & Nagar Haveli",
    "GA": "Goa", "GJ": "Gujarat", "HP": "Himachal Pradesh", "HR": "Haryana",
    "JH": "Jharkhand", "JK": "Jammu & Kashmir", "KA": "Karnataka", "KL": "Kerala",
    "LA": "Ladakh", "LD": "Lakshadweep", "MH": "Maharashtra", "ML": "Meghalaya",
    "MN": "Manipur", "MP": "Madhya Pradesh", "MZ": "Mizoram", "NL": "Nagaland",
    "OR": "Odisha", "PB": "Punjab", "PY": "Puducherry", "RJ": "Rajasthan",
    "SK": "Sikkim", "TG": "Telangana", "TN": "Tamil Nadu", "TR": "Tripura",
    "UP": "Uttar Pradesh", "UT": "Uttarakhand", "WB": "West Bengal",
}


def _name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def parse_cin_metadata(cin: str) -> Dict[str, Any]:
    cleaned = cin.strip().upper()
    return {
        "listing_status": "Listed" if cleaned[0] == "L" else "Unlisted",
        "nic_code": cleaned[1:6],
        "state_code": cleaned[6:8],
        "state_name": ROC_STATE_CODES.get(cleaned[6:8], "Unknown"),
        "incorporation_year": int(cleaned[8:12]),
        "company_type": cleaned[12:15],
        "roc_reg_number": cleaned[15:21],
    }


async def _query_gleif_registry(company_name: str, timeout: int) -> Optional[Dict[str, Any]]:
    """Queries the public Global Legal Entity Identifier Foundation (GLEIF) API."""
    url = "https://api.gleif.org/api/v1/lei-records"
    clean_name = _clean_company_query(company_name)
    queries = [
        {"filter[entity.legalName]": company_name, "page[size]": 3},
        {"filter[fulltext]": clean_name, "page[size]": 3},
    ]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for params in queries:
                resp = await client.get(url, params=params)
                if resp.status_code != 200:
                    continue
                payload = resp.json()
                records = payload.get("data") or []
                if not records:
                    continue
                best = records[0]
                attrs = best.get("attributes", {})
                entity = attrs.get("entity", {})
                legal_name = (entity.get("legalName") or {}).get("name") or ""
                if _name_similarity(clean_name, _clean_company_query(legal_name)) < 0.45:
                    continue
                legal_addr = entity.get("legalAddress", {})
                return {
                    "lei": best.get("id"),
                    "legal_name": legal_name,
                    "status": entity.get("status"),
                    "jurisdiction": entity.get("jurisdiction"),
                    "country": legal_addr.get("country"),
                    "city": legal_addr.get("city"),
                    "address_lines": legal_addr.get("addressLines") or [],
                    "source_url": f"https://search.gleif.org/#/record/{best.get('id')}",
                }
    except Exception as exc:
        logger.debug("GLEIF lookup error: %s", exc)
    return None


async def _query_clearbit_company(company_name: str, timeout: int) -> Optional[Dict[str, Any]]:
    """Queries public company autocomplete to discover official corporate domain in real time."""
    clean_name = _clean_company_query(company_name)
    if len(clean_name) < 2:
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                "https://autocomplete.clearbit.com/v1/companies/suggest",
                params={"query": clean_name},
            )
            if resp.status_code != 200:
                return None
            items = resp.json() or []
            for item in items[:5]:
                cand_name = item.get("name") or ""
                dom = item.get("domain") or ""
                if dom and _name_similarity(clean_name, cand_name) >= 0.45:
                    return {
                        "name": cand_name,
                        "domain": dom,
                        "website": f"https://{dom}",
                        "source_url": f"https://{dom}",
                    }
    except Exception as exc:
        logger.debug("Clearbit suggest error: %s", exc)
    return None


async def _query_wikidata_company(company_name: str, timeout: int) -> Optional[Dict[str, Any]]:
    """Queries Wikidata entities in real time to verify company record and official website (P856)."""
    clean_name = _clean_company_query(company_name)
    if len(clean_name) < 2:
        return None
    headers = {"User-Agent": "VeritasOffer/1.0 (Offer Verification Check)"}
    try:
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            s_resp = await client.get(
                "https://www.wikidata.org/w/api.php",
                params={
                    "action": "wbsearchentities",
                    "search": clean_name,
                    "language": "en",
                    "limit": 3,
                    "format": "json",
                },
            )
            if s_resp.status_code != 200:
                return None
            matches = s_resp.json().get("search") or []
            if not matches:
                return None
            top = matches[0]
            qid = top.get("id")
            label = top.get("label") or ""
            if not qid or _name_similarity(clean_name, _clean_company_query(label)) < 0.45:
                return None
            e_resp = await client.get(
                "https://www.wikidata.org/w/api.php",
                params={
                    "action": "wbgetentities",
                    "ids": qid,
                    "props": "claims|descriptions",
                    "format": "json",
                },
            )
            official_url = None
            if e_resp.status_code == 200:
                ent = ((e_resp.json().get("entities") or {}).get(qid)) or {}
                p856 = ((ent.get("claims") or {}).get("P856")) or []
                if p856:
                    official_url = (((p856[0].get("mainsnak") or {}).get("datavalue") or {}).get("value"))
            return {
                "qid": qid,
                "label": label,
                "description": top.get("description") or "",
                "official_website": official_url,
                "source_url": f"https://www.wikidata.org/wiki/{qid}",
            }
    except Exception as exc:
        logger.debug("Wikidata lookup error: %s", exc)
    return None


async def _query_wikipedia_company(company_name: str, timeout: int) -> Optional[Dict[str, Any]]:
    """Searches Wikipedia in real time and returns summary if a matching company page exists."""
    clean_name = _clean_company_query(company_name)
    if len(clean_name) < 2:
        return None
    headers = {"User-Agent": "VeritasOffer/1.0 (Offer Verification Check)"}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            # Direct summary try first, then search fallback
            candidates = [clean_name]
            s_resp = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": clean_name,
                    "srlimit": 2,
                    "format": "json",
                },
            )
            if s_resp.status_code == 200:
                for hit in (s_resp.json().get("query") or {}).get("search") or []:
                    t = hit.get("title")
                    if t and t not in candidates:
                        candidates.append(t)

            for title in candidates[:3]:
                resp = await client.get(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}"
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("type") == "standard" and data.get("extract"):
                        page_title = data.get("title") or title
                        if _name_similarity(clean_name, _clean_company_query(page_title)) >= 0.4 or clean_name.lower() in page_title.lower():
                            return {
                                "title": page_title,
                                "description": data.get("description"),
                                "extract": data.get("extract")[:450],
                                "url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page"),
                            }
    except Exception as exc:
        logger.debug("Wikipedia lookup error: %s", exc)
    return None


async def _query_opencorporates(company_name: str, timeout: int) -> Optional[Dict[str, Any]]:
    """Queries OpenCorporates public company search endpoint if accessible."""
    clean_name = _clean_company_query(company_name)
    if len(clean_name) < 2:
        return None
    try:
        async with httpx.AsyncClient(timeout=min(timeout, 5)) as client:
            resp = await client.get(
                "https://api.opencorporates.com/v0.4/companies/search",
                params={"q": clean_name, "per_page": 3},
            )
            if resp.status_code != 200:
                return None
            items = ((resp.json().get("results") or {}).get("companies")) or []
            if not items:
                return None
            comp = (items[0] or {}).get("company") or {}
            cname = comp.get("name") or ""
            if cname and _name_similarity(clean_name, _clean_company_query(cname)) >= 0.45:
                return {
                    "name": cname,
                    "company_number": comp.get("company_number"),
                    "jurisdiction_code": comp.get("jurisdiction_code"),
                    "current_status": comp.get("current_status"),
                    "inactive": bool(comp.get("inactive")),
                    "source_url": comp.get("opencorporates_url") or "https://opencorporates.com/",
                }
    except Exception as exc:
        logger.debug("OpenCorporates lookup error: %s", exc)
    return None


async def verify_company_identity(details: ExtractedOfferDetails) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    company_name = details.company_legal_name or details.company_trade_name
    if not company_name:
        return VerificationCheckResult(
            check_id="company_identity",
            step_number=2,
            check_name="Identifying the company",
            category="company_registration",
            status=CheckStatus.SUSPICIOUS,
            extracted_value="Company name not found",
            verified_value="Missing employer identity",
            source="Document Extraction",
            timestamp=now,
            explanation="No company legal or trade name could be identified in the offer letter.",
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            error_message="Missing company name in extracted text",
        )

    settings = get_settings()
    t = settings.HTTP_TIMEOUT_SECONDS
    gleif, wikidata, clearbit, opencorp = await asyncio.gather(
        _query_gleif_registry(company_name, t),
        _query_wikidata_company(company_name, t),
        _query_clearbit_company(company_name, t),
        _query_opencorporates(company_name, t),
    )

    discovered_website = (
        details.official_website
        or (wikidata or {}).get("official_website")
        or (clearbit or {}).get("website")
    )

    if gleif and gleif.get("legal_name"):
        sim = _name_similarity(company_name, gleif["legal_name"])
        entity_status = (gleif.get("status") or "").upper()
        if entity_status == "INACTIVE":
            return VerificationCheckResult(
                check_id="company_identity",
                step_number=2,
                check_name="Identifying the company",
                category="company_registration",
                status=CheckStatus.SUSPICIOUS,
                extracted_value=company_name,
                verified_value=f"{gleif['legal_name']} (Status: {entity_status}, LEI: {gleif['lei']})",
                source="GLEIF Global Legal Entity Registry",
                source_url=gleif["source_url"],
                timestamp=now,
                explanation=f"Matched legal entity '{gleif['legal_name']}', but its registry status is INACTIVE.",
                risk_level=RiskSeverity.HIGH,
                evidence_reliability="High",
                details={"gleif": gleif, "wikidata": wikidata, "clearbit": clearbit, "discovered_website": discovered_website, "similarity": round(sim, 3)},
            )
        if sim >= 0.65:
            return VerificationCheckResult(
                check_id="company_identity",
                step_number=2,
                check_name="Identifying the company",
                category="company_registration",
                status=CheckStatus.COMPLETED,
                extracted_value=company_name,
                verified_value=f"{gleif['legal_name']} ({entity_status}, {gleif.get('country') or 'Global'})",
                source="GLEIF Global Legal Entity Registry",
                source_url=gleif["source_url"],
                timestamp=now,
                explanation=(
                    f"Company identity matched GLEIF record '{gleif['legal_name']}' (Status: {entity_status})."
                ),
                risk_level=RiskSeverity.NONE,
                evidence_reliability="High",
                details={"gleif": gleif, "wikidata": wikidata, "clearbit": clearbit, "discovered_website": discovered_website, "similarity": round(sim, 3)},
            )

    if wikidata or clearbit or opencorp:
        sources = []
        verified_parts = []
        source_url = None
        if opencorp:
            sources.append("OpenCorporates")
            verified_parts.append(f"{opencorp['name']} ({opencorp.get('current_status') or 'Registered'})")
            source_url = opencorp.get("source_url")
        if wikidata:
            sources.append("Wikidata")
            verified_parts.append(f"{wikidata['label']} ({wikidata.get('description') or 'Verified entity'})")
            source_url = source_url or wikidata.get("source_url")
        if clearbit:
            sources.append("Public Company Directory")
            verified_parts.append(f"Domain: {clearbit['domain']}")
            source_url = source_url or clearbit.get("source_url")
        return VerificationCheckResult(
            check_id="company_identity",
            step_number=2,
            check_name="Identifying the company",
            category="company_registration",
            status=CheckStatus.COMPLETED,
            extracted_value=company_name,
            verified_value=" | ".join(verified_parts),
            source=" & ".join(sources),
            source_url=source_url,
            timestamp=now,
            explanation=f"Verified external company availability for '{company_name}' via {' and '.join(sources)}.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="High" if (wikidata or opencorp) else "Medium",
            details={"gleif": gleif, "wikidata": wikidata, "clearbit": clearbit, "opencorporates": opencorp, "discovered_website": discovered_website},
        )

    if not discovered_website:
        return VerificationCheckResult(
            check_id="company_identity",
            step_number=2,
            check_name="Identifying the company",
            category="company_registration",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=company_name,
            verified_value="Company & official website not found",
            source="GLEIF, Wikidata, OpenCorporates & Public Directories",
            source_url="https://search.gleif.org/",
            timestamp=now,
            explanation=(
                f"Company '{company_name}' was not found in public registries (GLEIF, Wikidata, OpenCorporates) "
                "and no official corporate website was identified."
            ),
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
            details={"gleif": gleif, "wikidata": wikidata, "clearbit": clearbit, "opencorporates": opencorp, "discovered_website": discovered_website},
        )

    return VerificationCheckResult(
        check_id="company_identity",
        step_number=2,
        check_name="Identifying the company",
        category="company_registration",
        status=CheckStatus.UNAVAILABLE,
        extracted_value=company_name,
        verified_value=None,
        source="GLEIF, Wikidata & Public Directories",
        source_url="https://search.gleif.org/",
        timestamp=now,
        explanation=(
            f"Identified '{company_name}' in document. No matching public record was returned by GLEIF or Wikidata "
            "(many domestic private firms do not hold a public LEI)."
        ),
        risk_level=RiskSeverity.NONE,
        evidence_reliability="N/A",
        details={"gleif": gleif, "wikidata": wikidata, "clearbit": clearbit, "opencorporates": opencorp, "discovered_website": discovered_website},
    )


async def verify_company_registration(details: ExtractedOfferDetails) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    cin = details.cin

    if not cin:
        return VerificationCheckResult(
            check_id="company_registration",
            step_number=3,
            check_name="Checking company registration",
            category="company_registration",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="Not found",
            source="MCA / Corporate Registry",
            source_url="https://www.mca.gov.in/mcafoportal/viewCompanyMasterData.do",
            timestamp=now,
            explanation="No Corporate Identification Number (CIN) was present in the offer letter to query MCA records.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    valid_fmt, fmt_msg = validate_cin(cin)
    if not valid_fmt:
        return VerificationCheckResult(
            check_id="company_registration",
            step_number=3,
            check_name="Checking company registration",
            category="company_registration",
            status=CheckStatus.SUSPICIOUS,
            extracted_value=cin,
            verified_value="Invalid CIN format",
            source="MCA CIN Structural Validator",
            source_url="https://www.mca.gov.in/",
            timestamp=now,
            explanation=fmt_msg,
            risk_level=RiskSeverity.HIGH,
            evidence_reliability="High",
        )

    cin_meta = parse_cin_metadata(cin)
    age_years = datetime.now(timezone.utc).year - cin_meta["incorporation_year"]

    # Authorised MCA API provider if configured
    if settings.MCA_API_URL and settings.MCA_API_KEY:
        ok_url, url_msg = is_safe_public_url(settings.MCA_API_URL)
        if ok_url:
            try:
                async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                    resp = await client.get(
                        settings.MCA_API_URL,
                        params={"cin": cin},
                        headers={"Authorization": f"Bearer {settings.MCA_API_KEY}", "x-api-key": settings.MCA_API_KEY},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        reg_name = data.get("company_name") or data.get("companyName") or ""
                        reg_status = str(data.get("company_status") or data.get("status") or "Unknown")
                        name_sim = _name_similarity(details.company_legal_name or "", reg_name) if reg_name and details.company_legal_name else 1.0
                        if "strike" in reg_status.lower() or "inactive" in reg_status.lower() or "dissolved" in reg_status.lower():
                            return VerificationCheckResult(
                                check_id="company_registration",
                                step_number=3,
                                check_name="Checking company registration",
                                category="company_registration",
                                status=CheckStatus.SUSPICIOUS,
                                extracted_value=f"{cin} ({details.company_legal_name or 'N/A'})",
                                verified_value=f"{reg_name} — Status: {reg_status}",
                                source="Authorised MCA Data API",
                                source_url="https://www.mca.gov.in/",
                                timestamp=now,
                                explanation=f"MCA records indicate this company status is '{reg_status}'.",
                                risk_level=RiskSeverity.CRITICAL,
                                evidence_reliability="High",
                                details={"cin_meta": cin_meta, "mca_record": data},
                            )
                        if name_sim < 0.6:
                            return VerificationCheckResult(
                                check_id="company_registration",
                                step_number=3,
                                check_name="Checking company registration",
                                category="company_registration",
                                status=CheckStatus.SUSPICIOUS,
                                extracted_value=f"{cin} / {details.company_legal_name}",
                                verified_value=f"{reg_name} ({reg_status})",
                                source="Authorised MCA Data API",
                                source_url="https://www.mca.gov.in/",
                                timestamp=now,
                                explanation=f"CIN '{cin}' belongs to '{reg_name}', which does not match offer company '{details.company_legal_name}'.",
                                risk_level=RiskSeverity.CRITICAL,
                                evidence_reliability="High",
                                details={"cin_meta": cin_meta, "mca_record": data},
                            )
                        return VerificationCheckResult(
                            check_id="company_registration",
                            step_number=3,
                            check_name="Checking company registration",
                            category="company_registration",
                            status=CheckStatus.COMPLETED,
                            extracted_value=cin,
                            verified_value=f"{reg_name} ({reg_status})",
                            source="Authorised MCA Data API",
                            source_url="https://www.mca.gov.in/",
                            timestamp=now,
                            explanation=f"CIN and company name match official MCA records (Status: {reg_status}).",
                            risk_level=RiskSeverity.NONE,
                            evidence_reliability="High",
                            details={"cin_meta": cin_meta, "mca_record": data},
                        )
            except Exception as exc:
                logger.warning("Configured MCA API error: %s", exc)

    # Without an authorised MCA API key, report accurate structural check + external unavailability honestly
    notes = (
        f"{fmt_msg}. Company type code: {cin_meta['company_type']}, ROC state: {cin_meta['state_name']}, "
        f"incorporation year: {cin_meta['incorporation_year']} (~{max(age_years, 0)} years ago). "
        "Live MCA Master Data API is not configured (MCA portal requires CAPTCHA/authorised API access)."
    )
    risk = RiskSeverity.NONE
    status = CheckStatus.UNAVAILABLE
    return VerificationCheckResult(
        check_id="company_registration",
        step_number=3,
        check_name="Checking company registration",
        category="company_registration",
        status=status,
        extracted_value=cin,
        verified_value=f"Valid CIN syntax ({cin_meta['state_name']}, {cin_meta['incorporation_year']}); live MCA lookup unavailable",
        source="MCA CIN Validator & Public Registry",
        source_url="https://www.mca.gov.in/mcafoportal/viewCompanyMasterData.do",
        timestamp=now,
        explanation=notes,
        risk_level=risk,
        evidence_reliability="Medium",
        error_message="MCA live API key/endpoint not configured; structural validation performed",
        details={"cin_meta": cin_meta, "structural_valid": True},
    )


async def verify_company_background(details: ExtractedOfferDetails, domain_info: Optional[Dict[str, Any]] = None) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    company_name = details.company_legal_name or details.company_trade_name
    settings = get_settings()

    if not company_name:
        return VerificationCheckResult(
            check_id="company_background",
            step_number=9,
            check_name="Checking company background",
            category="company_background",
            status=CheckStatus.UNAVAILABLE,
            source="Public Corporate Records",
            timestamp=now,
            explanation="Company name not extracted; cannot retrieve background history.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    wiki_summary = await _query_wikipedia_company(company_name, settings.HTTP_TIMEOUT_SECONDS)

    cin_year = None
    if details.cin and validate_cin(details.cin)[0]:
        cin_year = parse_cin_metadata(details.cin)["incorporation_year"]

    domain_age_years = None
    if domain_info and domain_info.get("domain_age_days") is not None:
        domain_age_years = round(domain_info["domain_age_days"] / 365.25, 1)

    if wiki_summary:
        return VerificationCheckResult(
            check_id="company_background",
            step_number=9,
            check_name="Checking company background",
            category="company_background",
            status=CheckStatus.COMPLETED,
            extracted_value=company_name,
            verified_value=f"{wiki_summary['title']} — {wiki_summary.get('description') or 'Public profile found'}",
            source="Wikipedia Public Knowledge Graph" + (" & CIN/Domain History" if cin_year or domain_age_years else ""),
            source_url=wiki_summary.get("url"),
            timestamp=now,
            explanation=(
                f"Public company profile found (third-party summary): {wiki_summary['extract']} "
                + (f"CIN incorporation year: {cin_year}. " if cin_year else "")
                + (f"Domain age: ~{domain_age_years} years." if domain_age_years is not None else "")
            ),
            risk_level=RiskSeverity.NONE,
            evidence_reliability="Medium",
            details={"wikipedia": wiki_summary, "cin_year": cin_year, "domain_age_years": domain_age_years},
        )

    if cin_year or domain_age_years is not None:
        age_parts = []
        if cin_year:
            years_op = max(datetime.now(timezone.utc).year - cin_year, 0)
            age_parts.append(f"CIN incorporation year {cin_year} (~{years_op} years in operation)")
        if domain_age_years is not None:
            age_parts.append(f"Official domain operating for ~{domain_age_years} years")
        return VerificationCheckResult(
            check_id="company_background",
            step_number=9,
            check_name="Checking company background",
            category="company_background",
            status=CheckStatus.COMPLETED,
            extracted_value=company_name,
            verified_value="; ".join(age_parts),
            source="CIN Metadata & Domain Registration History",
            timestamp=now,
            explanation="Derived operating history from registration identifiers and domain age. Third-party employee count estimates were not available.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="Medium",
            details={"cin_year": cin_year, "domain_age_years": domain_age_years},
        )

    return VerificationCheckResult(
        check_id="company_background",
        step_number=9,
        check_name="Checking company background",
        category="company_background",
        status=CheckStatus.UNAVAILABLE,
        extracted_value=company_name,
        source="Public Company Profiles",
        timestamp=now,
        explanation="No public encyclopedia/background profile or CIN incorporation year was available for this organization.",
        risk_level=RiskSeverity.NONE,
        evidence_reliability="N/A",
    )


async def check_employee_information(details: ExtractedOfferDetails, website_data: Optional[Dict[str, Any]] = None) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    company_name = details.company_legal_name or details.company_trade_name
    team_mentions = (website_data or {}).get("team_mentions") or []
    portal_links = (website_data or {}).get("portal_links") or []
    linkedin_links = [u for u in portal_links if "linkedin.com" in u.lower()]

    if team_mentions or linkedin_links:
        signals = len(team_mentions) + len(linkedin_links)
        parts = []
        if team_mentions:
            parts.append(f"{len(team_mentions)} leadership/team link(s)")
        if linkedin_links:
            parts.append("LinkedIn company link")
        return VerificationCheckResult(
            check_id="employee_information",
            step_number=10,
            check_name="Checking employee information",
            category="company_background",
            status=CheckStatus.COMPLETED,
            extracted_value=company_name or "Company team",
            verified_value=f"Public company team/LinkedIn signals found ({', '.join(parts)})",
            source="Official Company Website & LinkedIn Signal",
            source_url=linkedin_links[0] if linkedin_links else (website_data or {}).get("final_url"),
            timestamp=now,
            explanation=f"Official company website publishes {' and '.join(parts)} ({signals} signal(s)).",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="Medium",
            details={"team_mentions": team_mentions, "linkedin_links": linkedin_links},
        )

    return VerificationCheckResult(
        check_id="employee_information",
        step_number=10,
        check_name="Checking employee information",
        category="company_background",
        status=CheckStatus.UNAVAILABLE,
        extracted_value=company_name or "Not found",
        source="Public Employee Directories",
        timestamp=now,
        explanation="Public employee count and verified staff directories are unavailable without restricted third-party data providers.",
        risk_level=RiskSeverity.NONE,
        evidence_reliability="N/A",
    )
