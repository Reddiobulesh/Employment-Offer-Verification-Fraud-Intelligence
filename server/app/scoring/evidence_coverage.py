from __future__ import annotations

from typing import Dict, List

from app.models.verification_result import CheckStatus, VerificationCheckResult

CATEGORY_WEIGHTS: Dict[str, float] = {
    "company_registration": 15.0,
    "website_domain": 20.0,
    "email_authenticity": 15.0,
    "company_background": 10.0,
    "job_verification": 10.0,
    "salary_consistency": 10.0,
    "document_forensics": 10.0,
    "fraud_indicators": 10.0,
}

CATEGORY_LABELS: Dict[str, str] = {
    "company_registration": "Company Registration & Identity",
    "website_domain": "Website & Domain Legitimacy",
    "email_authenticity": "Recruiter Contact Consistency",
    "company_background": "Company Background & History",
    "job_verification": "Job & Careers Verification",
    "salary_consistency": "Salary & Package Consistency",
    "document_forensics": "Document Forensics & Integrity",
    "fraud_indicators": "Fraud Intelligence & URL Safety",
}


def compute_evidence_coverage(checks: List[VerificationCheckResult]) -> Dict[str, float]:
    """Calculates evidence coverage percentage based on weighted checks that returned substantive evidence."""
    by_cat: Dict[str, List[VerificationCheckResult]] = {k: [] for k in CATEGORY_WEIGHTS}
    for chk in checks:
        if chk.category in by_cat:
            by_cat[chk.category].append(chk)

    covered_weight = 0.0
    total_weight = sum(CATEGORY_WEIGHTS.values())
    evaluated_checks = 0
    total_checks = 0

    for cat, weight in CATEGORY_WEIGHTS.items():
        cat_checks = by_cat[cat]
        if not cat_checks:
            continue
        total_checks += len(cat_checks)
        substantive = [
            c for c in cat_checks if c.status in {CheckStatus.COMPLETED, CheckStatus.SUSPICIOUS, CheckStatus.FAILED}
        ]
        evaluated_checks += len(substantive)
        ratio = len(substantive) / len(cat_checks)
        covered_weight += weight * ratio

    coverage_pct = round((covered_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
    return {
        "evidence_coverage_percentage": coverage_pct,
        "covered_weight": round(covered_weight, 2),
        "total_weight": total_weight,
        "evaluated_checks": evaluated_checks,
        "total_checks": total_checks,
    }
