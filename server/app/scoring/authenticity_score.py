from __future__ import annotations

from typing import Any, Dict, List, Tuple

from app.models.verification_result import (
    CheckStatus,
    RiskSeverity,
    ScoringCategoryBreakdown,
    VerificationCheckResult,
)
from app.scoring.evidence_coverage import CATEGORY_LABELS, CATEGORY_WEIGHTS

RELIABILITY_MULTIPLIER = {
    "High": 1.0,
    "Medium": 0.95,
    "Low": 0.80,
    "N/A": 0.0,
}

SEVERITY_PENALTY_RATIO = {
    RiskSeverity.NONE: 0.0,
    RiskSeverity.LOW: 0.30,
    RiskSeverity.MEDIUM: 0.55,
    RiskSeverity.HIGH: 0.80,
    RiskSeverity.CRITICAL: 1.0,
}


def classify_authenticity_score(score: float) -> str:
    if score <= 45.0:
        return "Low authenticity confidence"
    if score <= 65.0:
        return "Suspicious"
    if score <= 84.0:
        return "Likely genuine"
    return "High authenticity confidence"


def calculate_authenticity_score(
    checks: List[VerificationCheckResult],
    contradictions: List[Dict[str, Any]],
) -> Tuple[float, str, List[ScoringCategoryBreakdown], str]:
    """
    Reproducible weighted authenticity score:
    - Each of the 8 categories has a fixed max weight (sum = 100).
    - Unavailable checks contribute 0 earned points AND 0 available points (never penalized as fraud, never awarded free points).
    - Completed checks earn weight scaled by source reliability; Suspicious/Failed checks lose points by severity.
    - Cross-verification contradictions deduct from relevant categories without double counting.
    - Final score scales earned/available ratio with an evidence-coverage confidence factor:
      score = (earned / available) * 100 * (0.45 + 0.55 * (available / 100)).
    """
    by_cat: Dict[str, List[VerificationCheckResult]] = {k: [] for k in CATEGORY_WEIGHTS}
    for chk in checks:
        if chk.category in by_cat:
            by_cat[chk.category].append(chk)

    breakdown: List[ScoringCategoryBreakdown] = []
    total_earned = 0.0
    total_available = 0.0

    for cat_key, max_pts in CATEGORY_WEIGHTS.items():
        cat_checks = by_cat[cat_key]
        if not cat_checks:
            breakdown.append(
                ScoringCategoryBreakdown(
                    category=CATEGORY_LABELS[cat_key],
                    key=cat_key,
                    max_points=max_pts,
                    earned_points=0.0,
                    available_points=0.0,
                    coverage_percentage=0.0,
                    status="Unavailable",
                    explanation="No checks executed in this category.",
                )
            )
            continue

        per_check_weight = max_pts / len(cat_checks)
        cat_available = 0.0
        cat_earned = 0.0
        notes: List[str] = []

        for chk in cat_checks:
            if chk.status in {CheckStatus.UNAVAILABLE, CheckStatus.PENDING, CheckStatus.RUNNING}:
                notes.append(f"{chk.check_name}: unavailable (excluded from penalty)")
                continue

            cat_available += per_check_weight
            if chk.status == CheckStatus.COMPLETED:
                mult = RELIABILITY_MULTIPLIER.get(chk.evidence_reliability, 0.85)
                pts = per_check_weight * mult
                cat_earned += pts
                notes.append(f"{chk.check_name}: +{pts:.1f}/{per_check_weight:.1f} ({chk.evidence_reliability} reliability)")
            elif chk.status == CheckStatus.SUSPICIOUS:
                pen = SEVERITY_PENALTY_RATIO.get(chk.risk_level, 0.6)
                pts = max(0.0, per_check_weight * (1.0 - pen))
                cat_earned += pts
                notes.append(f"{chk.check_name}: {chk.risk_level.value} risk (+{pts:.1f}/{per_check_weight:.1f})")
            elif chk.status == CheckStatus.FAILED:
                pts = per_check_weight * 0.25
                cat_earned += pts
                notes.append(f"{chk.check_name}: failed/unreachable (+{pts:.1f}/{per_check_weight:.1f})")

        # Apply cross-verification contradiction deductions to relevant categories
        for c in contradictions:
            cid = c.get("id", "")
            if (cat_key == "company_registration" and "company_name" in cid) or (
                cat_key == "email_authenticity" and "email_website" in cid
            ) or (cat_key == "document_forensics" and ("date" in cid or "qr" in cid or "cin" in cid)):
                cat_earned = max(0.0, cat_earned - 4.0)
                notes.append(f"Cross-verification penalty (-4.0): {c.get('title')}")

        cat_cov = round((cat_available / max_pts) * 100.0, 1) if max_pts > 0 else 0.0
        cat_status = "Unavailable" if cat_available == 0 else (
            "Suspicious" if cat_earned < cat_available * 0.55 else "Verified"
        )
        total_earned += cat_earned
        total_available += cat_available

        breakdown.append(
            ScoringCategoryBreakdown(
                category=CATEGORY_LABELS[cat_key],
                key=cat_key,
                max_points=max_pts,
                earned_points=round(cat_earned, 2),
                available_points=round(cat_available, 2),
                coverage_percentage=cat_cov,
                status=cat_status,
                explanation="; ".join(notes),
            )
        )

    if total_available <= 0.0:
        final_score = 0.0
    else:
        raw_ratio = total_earned / total_available
        coverage_factor = 0.65 + 0.35 * min(total_available / 100.0, 1.0)
        final_score = round(max(0.0, min(100.0, raw_ratio * 100.0 * coverage_factor)), 1)

    # Deduct strictly for every suspicious check, fraud rule match, and contradiction so fake/impersonated offers stay <= 65%
    severity_deduction = {
        RiskSeverity.CRITICAL: 25.0,
        RiskSeverity.HIGH: 18.0,
        RiskSeverity.MEDIUM: 12.0,
        RiskSeverity.LOW: 6.0,
        RiskSeverity.NONE: 0.0,
    }
    direct_penalty = 0.0
    for chk in checks:
        if chk.status == CheckStatus.SUSPICIOUS:
            if chk.check_id == "fraud_indicators":
                matched_rules = (chk.details or {}).get("matched_rules") or []
                direct_penalty += min(60.0, 20.0 * max(1, len(matched_rules)))
            else:
                direct_penalty += severity_deduction.get(chk.risk_level, 12.0)

    has_company_website_missing = False
    for c in contradictions:
        c_sev = c.get("severity", RiskSeverity.MEDIUM)
        if isinstance(c_sev, str):
            c_sev = RiskSeverity(c_sev)
        direct_penalty += severity_deduction.get(c_sev, 12.0)
        if c.get("id") == "cross_company_and_website_unverified":
            has_company_website_missing = True

    if direct_penalty > 0.0:
        final_score = round(max(0.0, final_score - direct_penalty), 1)

    if has_company_website_missing:
        final_score = round(min(final_score, 45.0), 1)

    classification = classify_authenticity_score(final_score)
    formula_doc = (
        "Authenticity Score = (Sum of Earned Category Points / Sum of Available Category Points) * 100 * "
        "(0.65 + 0.35 * (Available Points / 100)) minus strict severity deductions for suspicious checks and "
        "cross-verification contradictions. Threshold > 65% indicates Genuine Offer Letter."
    )
    return final_score, classification, breakdown, formula_doc
