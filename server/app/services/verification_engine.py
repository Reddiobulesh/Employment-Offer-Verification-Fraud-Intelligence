from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.database import db_manager
from app.extraction.detail_extractor import classify_offer_letter_document, extract_offer_details
from app.extraction.docx_extractor import extract_docx_content
from app.extraction.image_ocr import extract_text_from_image_file
from app.extraction.pdf_extractor import extract_pdf_content
from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import (
    AuthenticityReportSummary,
    CheckStatus,
    RiskSeverity,
    SuspiciousFinding,
    TrustedFinding,
    UnverifiedFinding,
    VerificationCheckResult,
)
from app.scoring.authenticity_score import RELIABILITY_MULTIPLIER, calculate_authenticity_score
from app.scoring.evidence_coverage import CATEGORY_WEIGHTS, compute_evidence_coverage
from app.scoring.fraud_risk_score import calculate_fraud_risk_score
from app.services.websocket_manager import ws_manager
from app.utils.security import safe_resolve_upload_path
from app.verification.company_verification import (
    check_employee_information,
    verify_company_background,
    verify_company_identity,
    verify_company_registration,
)
from app.verification.cross_verification import run_cross_verification
from app.verification.document_forensics import (
    check_document_integrity,
    inspect_pdf_metadata,
    scan_suspicious_urls,
)
from app.verification.domain_verification import verify_dns_records, verify_domain_age
from app.verification.fraud_intelligence import verify_known_fraud_indicators
from app.verification.gst_verification import verify_gstin
from app.verification.job_verification import verify_job_listings
from app.verification.recruiter_verification import verify_recruiter_details
from app.verification.salary_verification import verify_salary_consistency
from app.verification.website_verification import verify_official_website

logger = logging.getLogger(__name__)

PIPELINE_STEPS = [
    (1, "doc_extraction", "Extracting document information", "document_forensics"),
    (2, "company_identity", "Identifying the company", "company_registration"),
    (3, "company_registration", "Checking company registration", "company_registration"),
    (4, "gst_verification", "Checking GST information", "company_registration"),
    (5, "official_website", "Checking the official website", "website_domain"),
    (6, "domain_age", "Checking domain age", "website_domain"),
    (7, "dns_records", "Checking DNS records", "website_domain"),
    (8, "company_background", "Checking company background", "company_background"),
    (9, "employee_information", "Checking employee information", "company_background"),
    (10, "job_listings", "Checking job listings", "job_verification"),
    (11, "salary_consistency", "Checking salary consistency", "salary_consistency"),
    (12, "recruiter_verification", "Checking recruiter information", "email_authenticity"),
    (13, "pdf_metadata", "Inspecting PDF metadata", "document_forensics"),
    (14, "document_integrity", "Checking document integrity", "document_forensics"),
    (15, "suspicious_urls", "Scanning suspicious URLs", "fraud_indicators"),
    (16, "fraud_indicators", "Checking known fraud indicators", "fraud_indicators"),
    (17, "final_scoring", "Calculating final authenticity score", "scoring"),
]


def _initial_steps() -> Dict[str, VerificationCheckResult]:
    return {
        cid: VerificationCheckResult(
            check_id=cid,
            step_number=num,
            check_name=label,
            category=cat,
            status=CheckStatus.PENDING,
        )
        for num, cid, label, cat in PIPELINE_STEPS
    }


def _build_progress_payload(
    scan_id: str,
    scan_status: str,
    steps_map: Dict[str, VerificationCheckResult],
    current_activity: str,
) -> Dict[str, Any]:
    ordered = sorted(steps_map.values(), key=lambda s: s.step_number)
    terminal = {
        CheckStatus.COMPLETED,
        CheckStatus.SUSPICIOUS,
        CheckStatus.FAILED,
        CheckStatus.UNAVAILABLE,
    }
    completed_count = sum(1 for s in ordered if s.status in terminal)
    total = len(ordered)
    progress_pct = round((completed_count / total) * 100.0, 1) if total else 0.0
    return {
        "scan_id": scan_id,
        "status": scan_status,
        "overall_progress": progress_pct,
        "completed_checks": completed_count,
        "remaining_checks": total - completed_count,
        "total_checks": total,
        "current_activity": current_activity,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "steps": [s.model_dump(mode="json") for s in ordered],
    }


async def _emit(scan_id: str, scan_status: str, steps_map: Dict[str, VerificationCheckResult], activity: str) -> None:
    payload = _build_progress_payload(scan_id, scan_status, steps_map, activity)
    db_manager.collection("verification_results").replace_one(
        {"scan_id": scan_id},
        payload,
        upsert=True,
    )
    await ws_manager.broadcast_progress(scan_id, payload)


def _distribute_percentages(weights: List[float], total_target: float) -> List[float]:
    if not weights:
        return []
    total_w = sum(weights)
    if total_w <= 0 or total_target <= 0:
        return [0.0 for _ in weights]
    rounded = [round((w / total_w) * total_target, 1) for w in weights]
    diff = round(total_target - sum(rounded), 1)
    if diff != 0:
        max_idx = max(range(len(weights)), key=lambda i: weights[i])
        rounded[max_idx] = max(0.0, round(rounded[max_idx] + diff, 1))
    return rounded


def _classify_findings(
    checks: List[VerificationCheckResult],
    contradictions: List[Dict[str, Any]],
    authenticity_score: float = 0.0,
) -> Dict[str, List[Any]]:
    trusted: List[TrustedFinding] = []
    trusted_weights: List[float] = []
    suspicious: List[SuspiciousFinding] = []
    suspicious_weights: List[float] = []
    unverified: List[UnverifiedFinding] = []

    cat_counts: Dict[str, int] = {}
    for chk in checks:
        if chk.category in CATEGORY_WEIGHTS:
            cat_counts[chk.category] = cat_counts.get(chk.category, 0) + 1

    sev_mult = {
        RiskSeverity.CRITICAL: 2.5,
        RiskSeverity.HIGH: 1.8,
        RiskSeverity.MEDIUM: 1.2,
        RiskSeverity.LOW: 0.7,
        RiskSeverity.NONE: 0.6,
    }

    def _base_weight(category: str) -> float:
        cat_w = CATEGORY_WEIGHTS.get(category, 10.0)
        cnt = max(1, cat_counts.get(category, 1))
        return cat_w / cnt

    for chk in checks:
        ts = chk.timestamp or datetime.now(timezone.utc)
        base_w = _base_weight(chk.category)
        if chk.status == CheckStatus.COMPLETED and chk.risk_level == RiskSeverity.NONE and chk.evidence_reliability in {"High", "Medium"}:
            # Only show green verified when real supporting evidence exists
            if chk.verified_value and "unavailable" not in chk.verified_value.lower():
                rel_mult = RELIABILITY_MULTIPLIER.get(chk.evidence_reliability, 0.95)
                chk_weight = base_w * rel_mult

                # Expand recruiter contact verification into focused Mail, Phone, Address/Location points
                if chk.check_id == "recruiter_verification" and chk.details:
                    d = chk.details
                    sub_items: List[Dict[str, str]] = []
                    if d.get("hr_email"):
                        sub_items.append({
                            "id": "trusted_recruiter_mail",
                            "title": "RECRUITER MAIL CHECK",
                            "extracted": str(d["hr_email"]),
                            "verified": (
                                "Matched directly on official company website"
                                if d.get("mail_verified_on_site")
                                else "Corporate email syntax & MX mail servers verified"
                            ),
                            "explanation": f"Recruiter email '{d['hr_email']}' passed domain/MX validation.",
                        })
                    if d.get("contact_number"):
                        sub_items.append({
                            "id": "trusted_phone_number",
                            "title": "PHONE NUMBER CHECK",
                            "extracted": str(d["contact_number"]),
                            "verified": (
                                "Matched official company website phone"
                                if d.get("phone_verified_on_site")
                                else "Valid phone number format"
                            ),
                            "explanation": f"Phone '{d['contact_number']}' passed format and authenticity checks.",
                        })
                    if d.get("company_address") or d.get("work_location"):
                        loc_txt = " | ".join(filter(None, [d.get("work_location"), d.get("company_address")]))
                        sub_items.append({
                            "id": "trusted_address_location",
                            "title": "ADDRESS & LOCATION CHECK",
                            "extracted": loc_txt[:100],
                            "verified": (
                                "Matched location/city on official website"
                                if d.get("location_verified_on_site")
                                else f"Location specified ({(d.get('work_location') or d.get('company_address'))[:70]})"
                            ),
                            "explanation": "Office address and work location details are structured and consistent.",
                        })
                    if sub_items:
                        sub_w = chk_weight / len(sub_items)
                        for sub in sub_items:
                            trusted.append(
                                TrustedFinding(
                                    id=sub["id"],
                                    title=sub["title"],
                                    category=chk.category,
                                    extracted_information=sub["extracted"],
                                    verified_external_information=sub["verified"],
                                    explanation=sub["explanation"],
                                    source_name=chk.source or "Verification Engine",
                                    source_link=chk.source_url,
                                    verification_time=ts,
                                    evidence_reliability=chk.evidence_reliability,
                                )
                            )
                            trusted_weights.append(sub_w)
                        continue

                # Expand document integrity into Terms & Conditions and Format/Wording when clauses detected
                if chk.check_id == "document_integrity" and chk.details and chk.details.get("terms_clauses"):
                    clauses = chk.details["terms_clauses"]
                    sub_docs = [
                        {
                            "id": "trusted_terms_conditions",
                            "title": "TERMS & CONDITIONS CHECK",
                            "extracted": ", ".join(c.replace("_", " ") for c in clauses[:5]),
                            "verified": f"{len(clauses)} standard employment T&C clauses verified",
                            "explanation": f"Detected standard employment terms: {', '.join(c.replace('_', ' ') for c in clauses[:5])}.",
                        },
                        {
                            "id": "trusted_document_format",
                            "title": "FORMAT & WORDING CHECK",
                            "extracted": chk.extracted_value or "Document structure",
                            "verified": f"Clean format & wording ({chk.details.get('format_score', 0)}/5 structure)",
                            "explanation": chk.explanation,
                        },
                    ]
                    sub_w = chk_weight / len(sub_docs)
                    for sub in sub_docs:
                        trusted.append(
                            TrustedFinding(
                                id=sub["id"],
                                title=sub["title"],
                                category=chk.category,
                                extracted_information=sub["extracted"],
                                verified_external_information=sub["verified"],
                                explanation=sub["explanation"],
                                source_name=chk.source or "Document Integrity Engine",
                                source_link=chk.source_url,
                                verification_time=ts,
                                evidence_reliability=chk.evidence_reliability,
                            )
                        )
                        trusted_weights.append(sub_w)
                    continue

                trusted.append(
                    TrustedFinding(
                        id=f"trusted_{chk.check_id}",
                        title=chk.check_name.upper(),
                        category=chk.category,
                        extracted_information=chk.extracted_value or "Extracted from document",
                        verified_external_information=chk.verified_value,
                        explanation=chk.explanation,
                        source_name=chk.source or "Verification Engine",
                        source_link=chk.source_url,
                        verification_time=ts,
                        evidence_reliability=chk.evidence_reliability,
                    )
                )
                trusted_weights.append(chk_weight)
        elif chk.status == CheckStatus.SUSPICIOUS:
            if chk.check_id == "fraud_indicators" and chk.details.get("matched_rules"):
                rules = chk.details["matched_rules"]
                per_rule_w = base_w / max(1, len(rules))
                for rule in rules:
                    r_sev = RiskSeverity(rule["severity"])
                    suspicious.append(
                        SuspiciousFinding(
                            id=f"suspicious_{rule['id']}",
                            title=rule["title"].upper(),
                            category=chk.category,
                            severity=r_sev,
                            actual_extracted_value=rule["matched_phrase"],
                            why_suspicious=rule["why"],
                            supporting_evidence=f"Context: \"{rule['context_snippet']}\"",
                            potential_danger=rule["danger"],
                            recommended_action=rule["action"],
                            source_name=chk.source,
                            source_link=chk.source_url,
                        )
                    )
                    suspicious_weights.append(per_rule_w * sev_mult.get(r_sev, 1.0) * 1.4)
            else:
                sev = chk.risk_level if chk.risk_level != RiskSeverity.NONE else RiskSeverity.MEDIUM
                suspicious.append(
                    SuspiciousFinding(
                        id=f"suspicious_{chk.check_id}",
                        title=f"{chk.check_name.upper()} — ANOMALY DETECTED",
                        category=chk.category,
                        severity=sev,
                        actual_extracted_value=chk.extracted_value or "See explanation",
                        why_suspicious=chk.explanation,
                        supporting_evidence=chk.verified_value or chk.source,
                        potential_danger="May indicate an impersonated employer, unverified domain, or altered offer document.",
                        recommended_action="Independently contact the company's verified HR department through its official domain before taking action.",
                        source_name=chk.source,
                        source_link=chk.source_url,
                    )
                )
                suspicious_weights.append(base_w * sev_mult.get(sev, 1.0))
        elif chk.status in {CheckStatus.UNAVAILABLE, CheckStatus.FAILED}:
            reason_code = "EXTERNAL_ERROR" if chk.status == CheckStatus.FAILED else "DATA_OR_API_UNAVAILABLE"
            unverified.append(
                UnverifiedFinding(
                    id=f"unverified_{chk.check_id}",
                    title=chk.check_name.upper(),
                    category=chk.category,
                    reason_code=reason_code,
                    explanation=chk.explanation + (f" ({chk.error_message})" if chk.error_message else ""),
                    source_attempted=chk.source or "External verification provider",
                    impact_on_score="Excluded from authenticity penalty and contributes 0 to fraud risk.",
                )
            )

    for c in contradictions:
        sev = c.get("severity", RiskSeverity.MEDIUM)
        if isinstance(sev, str):
            sev = RiskSeverity(sev)
        suspicious.append(
            SuspiciousFinding(
                id=f"suspicious_{c['id']}",
                title=c["title"].upper(),
                category="cross_verification",
                severity=sev,
                actual_extracted_value=str(c.get("extracted") or ""),
                why_suspicious=str(c.get("why") or ""),
                supporting_evidence=f"Compared against: {c.get('external')}",
                potential_danger="Inconsistent identifiers or timelines commonly occur in forged or templated offer letters.",
                recommended_action="Ask the issuing HR team for written clarification via their verified corporate email.",
                source_name=c.get("source"),
                source_link=c.get("source_url"),
            )
        )
        suspicious_weights.append(8.0 * sev_mult.get(sev, 1.0))

    # Assign exact point percentages summing strictly to authenticity_score and (100 - authenticity_score)
    verified_total = round(max(0.0, min(100.0, authenticity_score)), 1) if trusted else 0.0
    for idx, pct in enumerate(_distribute_percentages(trusted_weights, verified_total)):
        trusted[idx].score_percentage = pct

    if suspicious:
        suspicious_total = round(max(0.0, 100.0 - verified_total), 1)
        for idx, pct in enumerate(_distribute_percentages(suspicious_weights, suspicious_total)):
            suspicious[idx].score_percentage = pct

    return {
        "trusted": trusted,
        "suspicious": suspicious,
        "unverified": unverified,
    }


def _generate_recommendations(
    details: ExtractedOfferDetails,
    suspicious: List[SuspiciousFinding],
    unverified: List[UnverifiedFinding],
    auth_score: float,
    fraud_score: float,
) -> List[str]:
    recs: List[str] = []
    if any(s.severity == RiskSeverity.CRITICAL for s in suspicious) or fraud_score >= 60:
        recs.append(
            "DO NOT transfer any money, security deposit, training fee, or share OTP/banking credentials. Critical fraud indicators were detected."
        )
    if any("email" in s.id for s in suspicious):
        recs.append(
            "Verify the sender by contacting the company through the official contact email or phone number listed on its authentic corporate website."
        )
    if not details.cin and not details.gstin:
        recs.append(
            "Ask HR to provide the company's registered legal name, CIN, and office address so you can cross-check it on the official MCA portal."
        )
    if unverified:
        recs.append(
            f"{len(unverified)} check(s) could not be verified automatically (e.g., private registries or unconfigured paid APIs). Manually inspect those items on official portals."
        )
    if auth_score >= 65 and fraud_score <= 20:
        recs.append(
            "Available digital and corporate signals appear largely consistent, though you should still confirm your Offer Reference/Job ID directly with the hiring team."
        )
    else:
        recs.append(
            "Treat this offer with caution until all flagged contradictions and unverified company details are independently confirmed."
        )
    return recs


async def execute_verification_pipeline(scan_id: str) -> None:
    offer_doc = db_manager.collection("offer_letters").find_one({"scan_id": scan_id})
    if not offer_doc:
        logger.error("Scan %s not found in offer_letters collection", scan_id)
        return

    db_manager.collection("offer_letters").update_one(
        {"scan_id": scan_id},
        {"$set": {"status": "running"}},
    )

    steps_map = _initial_steps()
    file_path = str(safe_resolve_upload_path(offer_doc["stored_filename"]))
    file_ext = offer_doc["file_extension"]

    try:
        # Step 1: Extract document text & structured details
        steps_map["doc_extraction"].status = CheckStatus.RUNNING
        await _emit(scan_id, "running", steps_map, "Extracting document information")

        reviewed_text = (offer_doc.get("reviewed_text") or "").strip()
        if file_ext == "pdf":
            raw_extract = await asyncio.to_thread(extract_pdf_content, file_path)
            if reviewed_text:
                raw_extract["text"] = reviewed_text
                raw_extract["extraction_method"] = f"{raw_extract.get('extraction_method') or 'pdf'}_reviewed"
        elif file_ext == "docx":
            raw_extract = await asyncio.to_thread(extract_docx_content, file_path)
            if reviewed_text:
                raw_extract["text"] = reviewed_text
                raw_extract["extraction_method"] = "docx_reviewed"
        elif reviewed_text:
            img_meta = offer_doc.get("ocr_metadata") or {}
            raw_extract = {
                "text": reviewed_text,
                "links": [],
                "extraction_method": "ocr_reviewed",
                "image_info": img_meta,
                "metadata": img_meta,
            }
        else:
            raw_extract = await asyncio.to_thread(extract_text_from_image_file, file_path)

        raw_text = raw_extract.get("text") or ""
        details = extract_offer_details(
            raw_text,
            embedded_links=raw_extract.get("links") or [],
            extraction_method=raw_extract.get("extraction_method") or file_ext,
        )
        db_manager.collection("extracted_details").replace_one(
            {"scan_id": scan_id},
            {"scan_id": scan_id, **details.model_dump(mode="json")},
            upsert=True,
        )

        is_offer_doc, non_offer_reason = classify_offer_letter_document(raw_text, details)
        if not is_offer_doc:
            now_ts = datetime.now(timezone.utc)
            steps_map["doc_extraction"].status = CheckStatus.COMPLETED if raw_text.strip() else CheckStatus.FAILED
            steps_map["doc_extraction"].extracted_value = f"{len(raw_text)} chars via {details.extraction_method}"
            steps_map["doc_extraction"].verified_value = "Not an employment offer letter"
            steps_map["doc_extraction"].explanation = non_offer_reason or "Document is not an offer letter."
            steps_map["doc_extraction"].source = f"Document Classifier ({details.extraction_method})"
            steps_map["doc_extraction"].timestamp = now_ts

            for k, step in steps_map.items():
                if k not in {"doc_extraction", "final_scoring"}:
                    step.status = CheckStatus.UNAVAILABLE
                    step.explanation = "Skipped because the uploaded file is not an offer letter."
                    step.timestamp = now_ts

            steps_map["final_scoring"] = VerificationCheckResult(
                check_id="final_scoring",
                step_number=17,
                check_name="Calculating final authenticity score",
                category="scoring",
                status=CheckStatus.COMPLETED,
                extracted_value="Non-offer document",
                verified_value="0.0% (Not an Offer Letter)",
                source="Offer Letter Classifier",
                timestamp=now_ts,
                explanation=non_offer_reason or "Uploaded file is not an offer letter.",
                risk_level=RiskSeverity.NONE,
                evidence_reliability="High",
            )

            not_offer_finding = SuspiciousFinding(
                id="not_offer_letter",
                title="NOT AN OFFER LETTER",
                category="document_forensics",
                severity=RiskSeverity.CRITICAL,
                actual_extracted_value=offer_doc["original_filename"],
                why_suspicious=non_offer_reason or "This file is not an employment offer letter.",
                supporting_evidence="Document type classification",
                potential_danger="Non-offer documents (such as resumes, invoices, or certificates) cannot be verified as genuine job offers.",
                recommended_action="Please upload an actual employment or internship offer letter PDF, DOCX, or image.",
                source_name="Offer Letter Classifier",
                score_percentage=100.0,
            )
            summary = AuthenticityReportSummary(
                scan_id=scan_id,
                document_name=offer_doc["original_filename"],
                analysis_date=now_ts,
                authenticity_score=0.0,
                authenticity_classification="Not an Offer Letter",
                fraud_risk_score=0.0,
                fraud_risk_classification="Not applicable",
                evidence_coverage_percentage=0.0,
                total_checks_performed=len(steps_map) - 1,
                trusted_findings_count=0,
                suspicious_findings_count=1,
                unverified_findings_count=0,
                scoring_formula_doc="Document classified as non-offer letter; score assigned 0.0%.",
                is_offer_letter=False,
                document_type_note=non_offer_reason,
                category_breakdown=[],
                recommendations=[
                    "Upload an employment or internship offer letter document (PDF, DOCX, JPG, or PNG)."
                ],
            )
            report_payload = {
                "scan_id": scan_id,
                "summary": summary.model_dump(mode="json"),
                "findings": {
                    "trusted": [],
                    "suspicious": [not_offer_finding.model_dump(mode="json")],
                    "unverified": [],
                },
                "contradictions": [],
            }
            db_manager.collection("scan_reports").replace_one(
                {"scan_id": scan_id}, report_payload, upsert=True
            )
            db_manager.collection("offer_letters").update_one(
                {"scan_id": scan_id},
                {"$set": {"status": "completed"}},
            )
            await _emit(scan_id, "completed", steps_map, "Verification complete (Not an Offer Letter)")
            return

        if not raw_text.strip():
            steps_map["doc_extraction"].status = CheckStatus.FAILED
            steps_map["doc_extraction"].risk_level = RiskSeverity.MEDIUM
            steps_map["doc_extraction"].error_message = raw_extract.get("error") or "No readable text found"
            steps_map["doc_extraction"].explanation = (
                raw_extract.get("error") or "Document contained no extractable text (possibly blank or unreadable scan)."
            )
        else:
            comp_display = details.company_legal_name or details.company_trade_name
            pkg_display = details.annual_package or details.monthly_salary or details.stipend
            missing_core: List[str] = []
            if not comp_display:
                missing_core.append("Company Name")
            if not details.job_designation:
                missing_core.append("Job Role / Designation")
            if not pkg_display:
                missing_core.append("Salary / Package")

            steps_map["doc_extraction"].extracted_value = f"{len(raw_text)} chars via {details.extraction_method}"
            if missing_core:
                steps_map["doc_extraction"].status = CheckStatus.SUSPICIOUS
                steps_map["doc_extraction"].risk_level = (
                    RiskSeverity.HIGH if (not comp_display or len(missing_core) >= 2) else RiskSeverity.MEDIUM
                )
                steps_map["doc_extraction"].verified_value = f"Missing: {', '.join(missing_core)}"
                steps_map["doc_extraction"].explanation = (
                    f"Missing essential offer letter details: {', '.join(missing_core)}. "
                    "A legitimate offer letter clearly specifies the employer name, job role, and compensation package."
                )
                steps_map["doc_extraction"].evidence_reliability = "High"
            else:
                steps_map["doc_extraction"].status = CheckStatus.COMPLETED
                steps_map["doc_extraction"].risk_level = RiskSeverity.NONE
                steps_map["doc_extraction"].verified_value = (
                    f"Company: {comp_display} | Role: {details.job_designation} | Package: {pkg_display}"
                )
                steps_map["doc_extraction"].explanation = (
                    f"Extracted core offer details ({len(raw_text)} characters via {details.extraction_method})."
                )
                steps_map["doc_extraction"].evidence_reliability = "High"
        steps_map["doc_extraction"].source = f"Document Extractor ({details.extraction_method})"
        steps_map["doc_extraction"].timestamp = datetime.now(timezone.utc)
        await _emit(scan_id, "running", steps_map, "Running company, domain, and email checks")

        # Mark Phase A checks as Running (discover company & website first, then run domain/website/forensics in parallel)
        steps_map["company_identity"].status = CheckStatus.RUNNING
        await _emit(scan_id, "running", steps_map, "Identifying company across external registries")

        async def _run_and_emit(key: str, coro) -> VerificationCheckResult:
            try:
                res = await coro
            except Exception as exc:
                logger.exception("Check %s failed", key)
                res = VerificationCheckResult(
                    check_id=key,
                    step_number=steps_map[key].step_number,
                    check_name=steps_map[key].check_name,
                    category=steps_map[key].category,
                    status=CheckStatus.FAILED,
                    timestamp=datetime.now(timezone.utc),
                    explanation=f"Verification task encountered an unexpected error: {exc}",
                    risk_level=RiskSeverity.NONE,
                    error_message=str(exc),
                )
            res.step_number = steps_map[key].step_number
            steps_map[key] = res
            await _emit(scan_id, "running", steps_map, f"Completed: {res.check_name}")
            return res

        company_id_res = await _run_and_emit("company_identity", verify_company_identity(details))
        discovered_website = (company_id_res.details or {}).get("discovered_website")

        phase_a_keys = [
            "company_registration", "gst_verification",
            "official_website", "domain_age", "dns_records",
            "salary_consistency", "pdf_metadata", "document_integrity", "fraud_indicators",
        ]
        for k in phase_a_keys:
            steps_map[k].status = CheckStatus.RUNNING
        await _emit(scan_id, "running", steps_map, "Querying external websites, DNS, TLS, and forensics")

        await asyncio.gather(
            _run_and_emit("company_registration", verify_company_registration(details)),
            _run_and_emit("gst_verification", verify_gstin(details)),
            _run_and_emit("official_website", verify_official_website(details, discovered_website=discovered_website)),
            _run_and_emit("domain_age", verify_domain_age(details, discovered_website=discovered_website)),
            _run_and_emit("dns_records", verify_dns_records(details, discovered_website=discovered_website)),
            _run_and_emit("salary_consistency", verify_salary_consistency(details, raw_text)),
            _run_and_emit("pdf_metadata", inspect_pdf_metadata(file_path, file_ext, raw_extract.get("metadata") or {})),
            _run_and_emit("document_integrity", check_document_integrity(file_path, file_ext, raw_extract, details=details)),
            _run_and_emit("fraud_indicators", verify_known_fraud_indicators(details, raw_text)),
        )

        website_details = steps_map["official_website"].details
        domain_details = steps_map["domain_age"].details
        dns_details = steps_map["dns_records"].details
        qr_payloads = steps_map["document_integrity"].details.get("qr_payloads") or []

        # If company had no registry match AND website failed/could not open, treat company_identity strictly as suspicious
        if (
            steps_map["company_identity"].status == CheckStatus.UNAVAILABLE
            and steps_map["official_website"].status != CheckStatus.COMPLETED
        ):
            steps_map["company_identity"].status = CheckStatus.SUSPICIOUS
            steps_map["company_identity"].risk_level = RiskSeverity.HIGH
            steps_map["company_identity"].verified_value = "Company & website could not be verified"
            steps_map["company_identity"].evidence_reliability = "High"
            steps_map["company_identity"].explanation = (
                f"Company '{details.company_legal_name or details.company_trade_name}' was not found in external registries "
                "and its claimed official website could not be verified online."
            )
            await _emit(scan_id, "running", steps_map, "Flagged unverified company and website")

        # Phase B dependent checks
        phase_b_keys = [
            "company_background", "employee_information", "job_listings",
            "recruiter_verification", "suspicious_urls",
        ]
        for k in phase_b_keys:
            steps_map[k].status = CheckStatus.RUNNING
        await _emit(scan_id, "running", steps_map, "Analyzing company background, job portals, contact, and URLs")

        await asyncio.gather(
            _run_and_emit("company_background", verify_company_background(details, domain_details)),
            _run_and_emit("employee_information", check_employee_information(details, website_details)),
            _run_and_emit("job_listings", verify_job_listings(details, website_details)),
            _run_and_emit("recruiter_verification", verify_recruiter_details(details, website_details, dns_data=dns_details)),
            _run_and_emit("suspicious_urls", scan_suspicious_urls(details, qr_payloads)),
        )

        # Persist company intelligence & fraud indicators
        db_manager.collection("company_intelligence").replace_one(
            {"scan_id": scan_id},
            {
                "scan_id": scan_id,
                "company_name": details.company_legal_name or details.company_trade_name,
                "cin": details.cin,
                "gstin": details.gstin,
                "gleif": steps_map["company_identity"].details.get("gleif"),
                "website": website_details,
                "domain": domain_details,
                "background": steps_map["company_background"].details,
            },
            upsert=True,
        )

        # Step 18: Cross-verification & Scoring
        steps_map["final_scoring"].status = CheckStatus.RUNNING
        await _emit(scan_id, "running", steps_map, "Calculating final authenticity score")

        check_list_for_scoring = [
            v for k, v in steps_map.items() if k != "final_scoring"
        ]
        contradictions = run_cross_verification(details, steps_map)
        coverage_info = compute_evidence_coverage(check_list_for_scoring)
        auth_score, auth_class, cat_breakdown, formula_doc = calculate_authenticity_score(
            check_list_for_scoring, contradictions
        )
        fraud_score, fraud_class = calculate_fraud_risk_score(
            check_list_for_scoring, contradictions
        )
        classified = _classify_findings(
            check_list_for_scoring, contradictions, authenticity_score=auth_score
        )

        db_manager.collection("fraud_indicators").replace_one(
            {"scan_id": scan_id},
            {
                "scan_id": scan_id,
                "fraud_risk_score": fraud_score,
                "fraud_risk_classification": fraud_class,
                "fraud_check_details": steps_map["fraud_indicators"].details,
                "contradictions": contradictions,
            },
            upsert=True,
        )

        recommendations = _generate_recommendations(
            details,
            classified["suspicious"],
            classified["unverified"],
            auth_score,
            fraud_score,
        )

        summary = AuthenticityReportSummary(
            scan_id=scan_id,
            document_name=offer_doc["original_filename"],
            analysis_date=datetime.now(timezone.utc),
            authenticity_score=auth_score,
            authenticity_classification=auth_class,
            fraud_risk_score=fraud_score,
            fraud_risk_classification=fraud_class,
            evidence_coverage_percentage=coverage_info["evidence_coverage_percentage"],
            total_checks_performed=len(check_list_for_scoring),
            trusted_findings_count=len(classified["trusted"]),
            suspicious_findings_count=len(classified["suspicious"]),
            unverified_findings_count=len(classified["unverified"]),
            scoring_formula_doc=formula_doc,
            category_breakdown=cat_breakdown,
            recommendations=recommendations,
        )

        steps_map["final_scoring"] = VerificationCheckResult(
            check_id="final_scoring",
            step_number=17,
            check_name="Calculating final authenticity score",
            category="scoring",
            status=CheckStatus.COMPLETED,
            extracted_value=f"Evidence Coverage: {coverage_info['evidence_coverage_percentage']}%",
            verified_value=f"Authenticity: {auth_score}% ({auth_class}) | Fraud Risk: {fraud_score}% ({fraud_class})",
            source="Explainable Weighted Scoring Engine",
            timestamp=datetime.now(timezone.utc),
            explanation=formula_doc,
            risk_level=RiskSeverity.NONE,
            evidence_reliability="High",
        )

        report_payload = {
            "scan_id": scan_id,
            "summary": summary.model_dump(mode="json"),
            "findings": {
                "trusted": [t.model_dump(mode="json") for t in classified["trusted"]],
                "suspicious": [s.model_dump(mode="json") for s in classified["suspicious"]],
                "unverified": [u.model_dump(mode="json") for u in classified["unverified"]],
            },
            "contradictions": contradictions,
        }
        db_manager.collection("scan_reports").replace_one(
            {"scan_id": scan_id}, report_payload, upsert=True
        )
        db_manager.collection("offer_letters").update_one(
            {"scan_id": scan_id},
            {"$set": {"status": "completed"}},
        )
        await _emit(scan_id, "completed", steps_map, "Verification complete")

    except Exception as exc:
        logger.exception("Pipeline failed for %s", scan_id)
        db_manager.collection("offer_letters").update_one(
            {"scan_id": scan_id},
            {"$set": {"status": "failed", "error_message": str(exc)}},
        )
        await _emit(scan_id, "failed", steps_map, f"Pipeline failed: {exc}")
    finally:
        # Automatic privacy cleanup of temporary uploaded document once analysis concludes
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                db_manager.collection("offer_letters").update_one(
                    {"scan_id": scan_id},
                    {"$set": {"file_deleted": True}},
                )
        except Exception as cleanup_exc:
            logger.warning("Could not delete temporary file %s: %s", file_path, cleanup_exc)
