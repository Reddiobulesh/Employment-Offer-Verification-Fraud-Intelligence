from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.database import db_manager


def _compute_offer_quality(
    extracted: Dict[str, Any],
    summary: Dict[str, Any],
    suspicious: List[Dict[str, Any]],
) -> Tuple[float, List[str]]:
    """
    Scores employment offer terms quality (0-100) separately from document authenticity.
    High salary alone never overrides missing benefits, missing terms, or salary anomalies.
    """
    if summary.get("is_offer_letter") is False:
        return 0.0, ["Not classified as an employment offer letter."]

    points = 0.0
    notes: List[str] = []

    has_salary_anomaly = any(
        s.get("category") == "salary_consistency"
        or "salary" in str(s.get("id", "")).lower()
        for s in suspicious
    )
    if extracted.get("annual_package") or extracted.get("monthly_salary") or extracted.get("stipend"):
        if has_salary_anomaly:
            points += 8.0
            notes.append("Compensation stated but flagged for inconsistency or extreme benchmark variance.")
        else:
            points += 25.0
            pkg = extracted.get("annual_package") or extracted.get("monthly_salary") or extracted.get("stipend")
            notes.append(f"Clear compensation package specified ({pkg}).")
    else:
        notes.append("No clear salary or stipend figure stated.")

    if extracted.get("job_designation"):
        points += 15.0
        notes.append(f"Role specified ({extracted['job_designation']}).")

    if extracted.get("work_location") or extracted.get("company_address"):
        points += 12.0
        notes.append(f"Work location / address specified ({extracted.get('work_location') or 'office address'}).")

    if extracted.get("joining_date") or extracted.get("offer_date"):
        points += 10.0
        notes.append("Offer / joining dates provided.")

    terms_clauses = extracted.get("terms_clauses") or []
    clause_pts = min(23.0, len(terms_clauses) * 4.5)
    if clause_pts > 0:
        points += clause_pts
        notes.append(f"{len(terms_clauses)} formal employment term/policy clause(s) included.")

    benefit_fields = sum(
        1
        for f in ("basic_salary", "hra", "variable_pay", "probation_period", "notice_period", "working_hours")
        if extracted.get(f)
    )
    benefit_pts = min(15.0, benefit_fields * 3.0)
    if benefit_pts > 0:
        points += benefit_pts
        notes.append(f"{benefit_fields} structured salary/policy detail(s) specified.")

    return round(min(100.0, points), 1), notes


def _collect_missing_fields(extracted: Dict[str, Any]) -> List[str]:
    missing: List[str] = []
    if not (extracted.get("company_legal_name") or extracted.get("company_trade_name")):
        missing.append("Company Name")
    if not extracted.get("job_designation"):
        missing.append("Job Role")
    if not (extracted.get("annual_package") or extracted.get("monthly_salary") or extracted.get("stipend")):
        missing.append("Salary / Package")
    if not extracted.get("joining_date"):
        missing.append("Joining Date")
    if not extracted.get("hr_email"):
        missing.append("Official Email")
    if not extracted.get("official_website"):
        missing.append("Company Website")
    if not (extracted.get("company_address") or extracted.get("work_location")):
        missing.append("Address / Location")
    return missing


def _build_document_item(batch_item: Dict[str, Any]) -> Dict[str, Any]:
    scan_id = batch_item.get("scan_id")
    filename = batch_item.get("filename") or "document"
    ext = batch_item.get("file_extension") or ""

    if not scan_id or batch_item.get("upload_error"):
        err = batch_item.get("upload_error") or "Upload validation failed."
        return {
            "scan_id": None,
            "filename": filename,
            "file_extension": ext,
            "status": "failed",
            "error": err,
            "authenticity_score": 0.0,
            "authenticity_classification": "Failed",
            "fraud_risk_score": 0.0,
            "fraud_risk_classification": "Failed",
            "evidence_coverage_percentage": 0.0,
            "offer_quality_score": 0.0,
            "offer_quality_notes": [],
            "is_offer_letter": False,
            "verdict": "Failed",
            "company_name": None,
            "candidate_name": None,
            "job_role": None,
            "salary_package": None,
            "annual_package_numeric": None,
            "joining_date": None,
            "offer_date": None,
            "contact_details": None,
            "official_email": None,
            "official_website": None,
            "company_address": None,
            "work_location": None,
            "positive_indicators": [],
            "suspicious_indicators": [],
            "missing_details": [],
            "unverified_count": 0,
            "score_factors": [f"Analysis failed: {err}"],
        }

    offer_doc = db_manager.collection("offer_letters").find_one({"scan_id": scan_id}) or {}
    live_status = offer_doc.get("status") or batch_item.get("status") or "queued"

    if live_status in {"uploaded", "queued", "running"}:
        progress_doc = db_manager.collection("verification_results").find_one({"scan_id": scan_id}) or {}
        return {
            "scan_id": scan_id,
            "filename": filename,
            "file_extension": ext,
            "status": live_status,
            "progress_percentage": float(progress_doc.get("overall_progress") or 0.0),
            "current_activity": progress_doc.get("current_activity") or "Queued for verification",
            "error": None,
        }

    if live_status == "failed":
        err = offer_doc.get("error_message") or "Verification pipeline failed for this document."
        return {
            "scan_id": scan_id,
            "filename": filename,
            "file_extension": ext,
            "status": "failed",
            "error": err,
            "authenticity_score": 0.0,
            "authenticity_classification": "Failed",
            "fraud_risk_score": 0.0,
            "fraud_risk_classification": "Failed",
            "evidence_coverage_percentage": 0.0,
            "offer_quality_score": 0.0,
            "offer_quality_notes": [],
            "is_offer_letter": False,
            "verdict": "Failed",
            "positive_indicators": [],
            "suspicious_indicators": [],
            "missing_details": [],
            "unverified_count": 0,
            "score_factors": [f"Processing error: {err}"],
        }

    report = db_manager.collection("scan_reports").find_one({"scan_id": scan_id}) or {}
    extracted = db_manager.collection("extracted_details").find_one({"scan_id": scan_id}) or {}
    summary = report.get("summary") or {}
    findings = report.get("findings") or {}
    trusted = findings.get("trusted") or []
    suspicious = findings.get("suspicious") or []
    unverified = findings.get("unverified") or []

    auth_score = float(summary.get("authenticity_score") or 0.0)
    fraud_score = float(summary.get("fraud_risk_score") or 0.0)
    cov_pct = float(summary.get("evidence_coverage_percentage") or 0.0)
    is_offer = summary.get("is_offer_letter", True) is not False

    if not is_offer:
        verdict = "Not an Offer Letter"
    elif auth_score > 65.0:
        verdict = "Genuine Offer Letter"
    else:
        verdict = "Fake Offer Letter"

    quality_score, quality_notes = _compute_offer_quality(extracted, summary, suspicious)
    missing_fields = _collect_missing_fields(extracted)

    score_factors: List[str] = []
    if not is_offer:
        score_factors.append(summary.get("document_type_note") or "Document was classified as a non-offer letter.")
    else:
        if trusted:
            score_factors.append(
                f"{len(trusted)} positive verification indicator(s): "
                + ", ".join(t.get("title", "").title() for t in trusted[:4])
            )
        if suspicious:
            score_factors.append(
                f"{len(suspicious)} suspicious/risk indicator(s): "
                + ", ".join(s.get("title", "").title() for s in suspicious[:4])
            )
        if cov_pct < 50.0:
            score_factors.append(
                f"Evidence coverage is limited ({cov_pct:.1f}%): {len(unverified)} external check(s) could not be confirmed."
            )

    return {
        "scan_id": scan_id,
        "filename": filename,
        "file_extension": ext,
        "status": "completed",
        "error": None,
        "authenticity_score": auth_score,
        "authenticity_classification": summary.get("authenticity_classification") or verdict,
        "fraud_risk_score": fraud_score,
        "fraud_risk_classification": summary.get("fraud_risk_classification") or "Low risk",
        "evidence_coverage_percentage": cov_pct,
        "offer_quality_score": quality_score,
        "offer_quality_notes": quality_notes,
        "is_offer_letter": is_offer,
        "verdict": verdict,
        "company_name": extracted.get("company_legal_name") or extracted.get("company_trade_name"),
        "candidate_name": extracted.get("candidate_name"),
        "job_role": extracted.get("job_designation"),
        "salary_package": extracted.get("annual_package") or extracted.get("monthly_salary") or extracted.get("stipend"),
        "annual_package_numeric": extracted.get("annual_package_numeric"),
        "joining_date": extracted.get("joining_date"),
        "offer_date": extracted.get("offer_date"),
        "contact_details": extracted.get("contact_number"),
        "official_email": extracted.get("hr_email"),
        "official_website": extracted.get("official_website"),
        "company_address": extracted.get("company_address"),
        "work_location": extracted.get("work_location"),
        "positive_indicators": [
            {
                "title": t.get("title"),
                "detail": t.get("verified_external_information"),
                "score_percentage": t.get("score_percentage"),
            }
            for t in trusted
        ],
        "suspicious_indicators": [
            {
                "title": s.get("title"),
                "severity": s.get("severity"),
                "detail": s.get("why_suspicious"),
                "score_percentage": s.get("score_percentage"),
            }
            for s in suspicious
        ],
        "missing_details": missing_fields,
        "unverified_count": len(unverified),
        "score_factors": score_factors,
    }


def _select_best_recommendation(documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    completed_offers = [
        d for d in documents if d.get("status") == "completed" and d.get("is_offer_letter")
    ]
    if not completed_offers:
        return {
            "has_recommendation": False,
            "recommended_scan_id": None,
            "recommended_filename": None,
            "headline": "No sufficiently trustworthy offer found.",
            "reasons": [
                "No valid employment offer letters completed analysis in this batch."
            ],
            "strengths": [],
            "remaining_concerns": [],
        }

    qualified: List[Dict[str, Any]] = []
    disqualified_notes: List[str] = []
    for doc in completed_offers:
        has_critical = any(
            str(s.get("severity", "")).lower() == "critical"
            for s in (doc.get("suspicious_indicators") or [])
        )
        auth = float(doc.get("authenticity_score") or 0.0)
        fraud = float(doc.get("fraud_risk_score") or 0.0)
        cov = float(doc.get("evidence_coverage_percentage") or 0.0)
        if auth > 65.0 and fraud < 40.0 and cov >= 25.0 and not has_critical:
            qualified.append(doc)
        else:
            reasons_fail = []
            if auth <= 65.0:
                reasons_fail.append(f"authenticity {auth:.1f}% (<= 65%)")
            if has_critical or fraud >= 40.0:
                reasons_fail.append(f"high fraud risk ({fraud:.1f}%)")
            if cov < 25.0:
                reasons_fail.append(f"insufficient evidence ({cov:.1f}%)")
            disqualified_notes.append(f"{doc['filename']}: {', '.join(reasons_fail)}")

    if not qualified:
        return {
            "has_recommendation": False,
            "recommended_scan_id": None,
            "recommended_filename": None,
            "headline": "No sufficiently trustworthy offer found.",
            "reasons": [
                "None of the uploaded offer letters met the minimum authenticity (>65%), safety, and evidence requirements."
            ] + disqualified_notes[:4],
            "strengths": [],
            "remaining_concerns": [
                "Independently verify employer registration, official domain, and HR contact before taking action on any document."
            ],
        }

    # Rank primarily by strongest authenticity evidence; offer_quality_score breaks ties within ~3% authenticity
    qualified.sort(
        key=lambda d: (
            round(float(d.get("authenticity_score") or 0.0) / 3.0),
            float(d.get("authenticity_score") or 0.0),
            -float(d.get("fraud_risk_score") or 0.0),
            float(d.get("evidence_coverage_percentage") or 0.0),
            float(d.get("offer_quality_score") or 0.0),
        ),
        reverse=True,
    )
    best = qualified[0]

    reasons: List[str] = [
        f"Highest overall authenticity indicator score ({best['authenticity_score']:.1f}% — {best['authenticity_classification']}) with {best['fraud_risk_score']:.1f}% fraud risk.",
        f"Separate offer terms & quality evaluation scored {best['offer_quality_score']:.1f}/100 ({best.get('job_role') or 'Role specified'}, {best.get('salary_package') or 'Compensation checked'}).",
    ]
    if len(completed_offers) > 1:
        others = [d for d in completed_offers if d["scan_id"] != best["scan_id"]]
        avg_other = sum(float(o.get("authenticity_score") or 0.0) for o in others) / len(others)
        reasons.append(
            f"Outperformed {len(others)} other offer document(s) in authenticity evidence (other documents averaged {avg_other:.1f}%)."
        )

    strengths = [
        f"{p['title'].title()}: {p['detail']}"
        for p in (best.get("positive_indicators") or [])[:5]
    ]

    concerns: List[str] = []
    for s in (best.get("suspicious_indicators") or [])[:3]:
        concerns.append(f"{s['title'].title()} ({s['severity']}): {s['detail']}")
    if best.get("missing_details"):
        concerns.append(f"Fields not extracted: {', '.join(best['missing_details'])}.")
    if (best.get("unverified_count") or 0) > 0:
        concerns.append(
            f"{best['unverified_count']} external check(s) could not be automatically verified (e.g., private registries or blocked portals); verify directly via HR."
        )

    return {
        "has_recommendation": True,
        "recommended_scan_id": best["scan_id"],
        "recommended_filename": best["filename"],
        "company_name": best.get("company_name") or best["filename"],
        "authenticity_score": best["authenticity_score"],
        "offer_quality_score": best["offer_quality_score"],
        "headline": f"Recommended: {best['filename']} ({best.get('company_name') or 'Verified Employer'} — {best['authenticity_score']:.1f}% Authenticity)",
        "reasons": reasons,
        "strengths": strengths,
        "remaining_concerns": concerns,
    }


def build_batch_comparison_report(batch_doc: Dict[str, Any]) -> Dict[str, Any]:
    raw_items = batch_doc.get("items") or []
    documents = [_build_document_item(item) for item in raw_items]

    total = len(documents)
    completed = [d for d in documents if d.get("status") == "completed"]
    failed = [d for d in documents if d.get("status") == "failed"]
    in_progress = [d for d in documents if d.get("status") in {"uploaded", "queued", "running"}]

    if total == 0:
        overall_progress = 100.0
    else:
        item_progress = [
            100.0 if d.get("status") in {"completed", "failed"} else float(d.get("progress_percentage") or 0.0)
            for d in documents
        ]
        overall_progress = round(sum(item_progress) / total, 1)

    comparison_ready = len(in_progress) == 0
    batch_status = "completed" if comparison_ready else "running"

    recommendation = (
        _select_best_recommendation(documents)
        if comparison_ready
        else {
            "has_recommendation": False,
            "recommended_scan_id": None,
            "recommended_filename": None,
            "headline": "Comparison in progress...",
            "reasons": ["Waiting for all uploaded offer letters to finish verification."],
            "strengths": [],
            "remaining_concerns": [],
        }
    )

    genuine_count = sum(1 for d in completed if d.get("verdict") == "Genuine Offer Letter")

    return {
        "batch_id": batch_doc.get("batch_id"),
        "status": batch_status,
        "created_at": batch_doc.get("created_at"),
        "total_documents": total,
        "successfully_analysed": len(completed),
        "failed_documents": len(failed),
        "genuine_offers_count": genuine_count,
        "overall_progress": overall_progress,
        "comparison_ready": comparison_ready,
        "documents": documents,
        "recommendation": recommendation,
    }
