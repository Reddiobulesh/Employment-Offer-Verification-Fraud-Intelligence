from __future__ import annotations

from typing import Any, Dict, List, Tuple

from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult

RISK_POINTS_BY_SEVERITY = {
    RiskSeverity.NONE: 0.0,
    RiskSeverity.LOW: 5.0,
    RiskSeverity.MEDIUM: 13.0,
    RiskSeverity.HIGH: 23.0,
    RiskSeverity.CRITICAL: 36.0,
}


def classify_fraud_risk(score: float) -> str:
    if score <= 20.0:
        return "Low risk"
    if score <= 40.0:
        return "Moderate risk"
    if score <= 60.0:
        return "Elevated risk"
    if score <= 80.0:
        return "High risk"
    return "Critical risk"


def calculate_fraud_risk_score(
    checks: List[VerificationCheckResult],
    contradictions: List[Dict[str, Any]],
) -> Tuple[float, str]:
    """
    Independently computes Fraud Risk Score (0-100) from concrete negative signals only:
    - Suspicious check findings weighted by severity
    - Multi-rule fraud hits and ML fraud-language probability
    - Cross-verification contradictions
    - Unreachable external targets (small weight)
    Unavailable services contribute 0 to fraud risk.
    """
    risk_total = 0.0

    for chk in checks:
        if chk.status == CheckStatus.SUSPICIOUS:
            if chk.check_id == "fraud_indicators":
                matched_rules = chk.details.get("matched_rules") or []
                for rule in matched_rules:
                    sev = RiskSeverity(rule.get("severity", "Medium"))
                    risk_total += RISK_POINTS_BY_SEVERITY.get(sev, 13.0)
                ml_prob = float(chk.details.get("ml_fraud_probability") or 0.0)
                if ml_prob > 0.5:
                    risk_total += (ml_prob - 0.5) * 24.0
                if not matched_rules and ml_prob >= 0.72:
                    risk_total += 12.0
            else:
                risk_total += RISK_POINTS_BY_SEVERITY.get(chk.risk_level, 10.0)
        elif chk.status == CheckStatus.FAILED:
            risk_total += 8.0

    for c in contradictions:
        sev = c.get("severity", RiskSeverity.MEDIUM)
        if isinstance(sev, str):
            sev = RiskSeverity(sev)
        risk_total += RISK_POINTS_BY_SEVERITY.get(sev, 12.0)

    final_risk = round(max(0.0, min(100.0, risk_total)), 1)
    return final_risk, classify_fraud_risk(final_risk)
