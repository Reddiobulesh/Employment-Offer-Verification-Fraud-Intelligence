from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult

# Benchmark annual INR ranges (min, typical_high, extreme_threshold)
ROLE_BENCHMARKS_INR: Dict[str, Tuple[float, float, float]] = {
    "intern": (60_000, 600_000, 1_500_000),
    "trainee": (120_000, 700_000, 1_800_000),
    "fresher": (180_000, 1_200_000, 3_000_000),
    "support": (150_000, 900_000, 2_200_000),
    "data entry": (120_000, 500_000, 1_200_000),
    "software": (300_000, 3_500_000, 8_500_000),
    "developer": (300_000, 3_200_000, 8_000_000),
    "engineer": (300_000, 3_200_000, 8_000_000),
    "analyst": (280_000, 2_400_000, 6_000_000),
    "manager": (600_000, 5_000_000, 12_000_000),
    "senior": (700_000, 5_500_000, 13_000_000),
    "default": (180_000, 2_500_000, 6_500_000),
}


def _match_benchmark(designation: str | None) -> Tuple[str, Tuple[float, float, float]]:
    if not designation:
        return "default", ROLE_BENCHMARKS_INR["default"]
    low = designation.lower()
    for key in ("intern", "trainee", "data entry", "support", "fresher", "senior", "manager", "software", "developer", "engineer", "analyst"):
        if key in low:
            return key, ROLE_BENCHMARKS_INR[key]
    return "default", ROLE_BENCHMARKS_INR["default"]


async def verify_salary_consistency(details: ExtractedOfferDetails, raw_text: str) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    annual = details.annual_package_numeric
    monthly = details.monthly_salary_numeric

    if annual is None and monthly is None and not details.stipend:
        return VerificationCheckResult(
            check_id="salary_consistency",
            step_number=12,
            check_name="Checking salary consistency",
            category="salary_consistency",
            status=CheckStatus.SUSPICIOUS,
            extracted_value="Package / salary not found",
            verified_value="Missing compensation figures",
            source="Compensation & Benchmark Analyzer",
            timestamp=now,
            explanation="No annual CTC, monthly salary, or stipend was found in this offer letter. Legitimate offers specify clear compensation terms.",
            risk_level=RiskSeverity.MEDIUM,
            evidence_reliability="High",
        )

    anomalies: List[str] = []
    notes: List[str] = []

    # Check monthly vs annual arithmetic contradiction when both are explicitly present
    if details.annual_package and details.monthly_salary and annual and monthly:
        annual_from_monthly = monthly * 12.0
        ratio = abs(annual - annual_from_monthly) / max(annual, 1.0)
        if ratio > 0.40:
            anomalies.append(
                f"Monthly salary (~INR {monthly:,.0f}/mo -> INR {annual_from_monthly:,.0f}/yr) contradicts stated Annual CTC (INR {annual:,.0f}/yr) by {ratio * 100:.0f}%."
            )
        else:
            notes.append("Annual CTC and monthly salary figures are mathematically consistent.")

    # Check stipend realism
    if details.stipend:
        m = re.search(r"([0-9][0-9,]*(?:\.[0-9]+)?)", details.stipend.replace(",", ""))
        if m:
            stipend_val = float(m.group(1))
            if stipend_val > 150_000:
                anomalies.append(f"Stipend value ({details.stipend}) is unusually high for an internship/training role.")

    # Benchmark comparison (skip INR ceiling checks for explicit foreign currency offers)
    is_foreign_currency = bool(details.annual_package and any(tok in details.annual_package.upper() for tok in ("$", "USD", "EUR", "GBP")))
    bench_key, (low_b, typical_hi, extreme_b) = _match_benchmark(details.job_designation)
    if annual is not None and not is_foreign_currency:
        if annual > extreme_b:
            anomalies.append(
                f"Stated compensation (INR {annual:,.0f}/yr) significantly exceeds typical market upper range for '{bench_key}' roles (benchmark ceiling ~INR {typical_hi:,.0f}/yr). High pay alone is not proof of fraud, but extreme figures are a common lure."
            )
        elif annual < 60_000:
            anomalies.append(f"Stated annual package (INR {annual:,.0f}/yr) is unusually low for full-time employment.")
        else:
            notes.append(f"Package (INR {annual:,.0f}/yr) falls within plausible market range for '{bench_key}' benchmark.")

    # Training fee deduction pattern in salary clause
    if re.search(r"(?i)(?:deduct|refundable\s+deposit|security\s+amount|training\s+fee|uniform\s+charge).{0,50}(?:salary|ctc|stipend|joining)", raw_text or ""):
        anomalies.append("Offer text mentions fee/deposit deductions or charges alongside salary terms.")

    status = CheckStatus.SUSPICIOUS if anomalies else CheckStatus.COMPLETED
    risk = RiskSeverity.HIGH if any("deduct" in a.lower() or "contradicts" in a.lower() for a in anomalies) else (
        RiskSeverity.MEDIUM if anomalies else RiskSeverity.NONE
    )

    extracted_summary = details.annual_package or details.monthly_salary or details.stipend or "Extracted"
    explanation = " ".join(anomalies + notes) or "Compensation terms evaluated against role benchmarks."

    return VerificationCheckResult(
        check_id="salary_consistency",
        step_number=12,
        check_name="Checking salary consistency",
        category="salary_consistency",
        status=status,
        extracted_value=extracted_summary,
        verified_value=f"Benchmark '{bench_key}': INR {low_b:,.0f} – {typical_hi:,.0f}/yr",
        source="Role Compensation Benchmark & Consistency Engine",
        timestamp=now,
        explanation=explanation,
        risk_level=risk,
        evidence_reliability="Medium",
        details={
            "annual_inr": annual,
            "monthly_inr": monthly,
            "benchmark_role": bench_key,
            "benchmark_range_inr": [low_b, typical_hi],
            "anomalies": anomalies,
        },
    )
