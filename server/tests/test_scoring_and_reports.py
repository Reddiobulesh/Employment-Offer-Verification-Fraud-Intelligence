from datetime import datetime, timezone

from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.scoring.authenticity_score import calculate_authenticity_score
from app.scoring.evidence_coverage import compute_evidence_coverage
from app.scoring.fraud_risk_score import calculate_fraud_risk_score
from app.services.report_service import generate_pdf_report_bytes


def test_unavailable_checks_never_penalize_fraud_or_grant_free_points():
    checks = [
        VerificationCheckResult(
            check_id="company_registration",
            step_number=3,
            check_name="Checking company registration",
            category="company_registration",
            status=CheckStatus.UNAVAILABLE,
        ),
        VerificationCheckResult(
            check_id="email_authentication",
            step_number=8,
            check_name="Checking email authentication",
            category="email_authenticity",
            status=CheckStatus.COMPLETED,
            evidence_reliability="High",
        ),
        VerificationCheckResult(
            check_id="fraud_indicators",
            step_number=17,
            check_name="Checking known fraud indicators",
            category="fraud_indicators",
            status=CheckStatus.COMPLETED,
            evidence_reliability="Medium",
        ),
    ]
    cov = compute_evidence_coverage(checks)
    assert cov["evidence_coverage_percentage"] < 100.0

    auth_score, auth_class, breakdown, _ = calculate_authenticity_score(checks, [])
    fraud_score, fraud_class = calculate_fraud_risk_score(checks, [])

    # Unavailable registration did NOT increase fraud risk
    assert fraud_score == 0.0
    assert fraud_class == "Low risk"
    # Authenticity score reflects partial coverage rather than 100%
    assert 40.0 <= auth_score < 85.0
    assert len(breakdown) == 8


def test_high_fraud_risk_and_low_authenticity_on_suspicious_evidence():
    checks = [
        VerificationCheckResult(
            check_id="email_authentication",
            step_number=8,
            check_name="Checking email authentication",
            category="email_authenticity",
            status=CheckStatus.SUSPICIOUS,
            risk_level=RiskSeverity.HIGH,
        ),
        VerificationCheckResult(
            check_id="fraud_indicators",
            step_number=17,
            check_name="Checking known fraud indicators",
            category="fraud_indicators",
            status=CheckStatus.SUSPICIOUS,
            risk_level=RiskSeverity.CRITICAL,
            details={
                "matched_rules": [
                    {"severity": "Critical"},
                    {"severity": "High"},
                ],
                "ml_fraud_probability": 0.92,
            },
        ),
    ]
    auth_score, _, _, _ = calculate_authenticity_score(checks, [])
    fraud_score, fraud_class = calculate_fraud_risk_score(checks, [])
    assert auth_score < 40.0
    assert fraud_score >= 60.0
    assert fraud_class in {"High risk", "Critical risk"}


def test_pdf_report_generation_returns_valid_pdf():
    summary = {
        "scan_id": "scan_test123",
        "document_name": "synthetic.pdf",
        "analysis_date": datetime.now(timezone.utc).isoformat(),
        "authenticity_score": 76.5,
        "authenticity_classification": "Likely genuine",
        "fraud_risk_score": 8.0,
        "fraud_risk_classification": "Low risk",
        "evidence_coverage_percentage": 65.0,
        "scoring_formula_doc": "Weighted score formula.",
        "category_breakdown": [
            {
                "category": "Email & Recruiter Security",
                "earned_points": 13.5,
                "max_points": 15.0,
                "available_points": 15.0,
                "status": "Verified",
            }
        ],
        "recommendations": ["Confirm Job ID via official HR portal."],
    }
    pdf_bytes = generate_pdf_report_bytes(
        summary=summary,
        extracted={"candidate_name": "Test Candidate", "company_legal_name": "Example Pvt Ltd"},
        checks=[{"step_number": 1, "check_name": "Extract", "status": "Completed", "source": "PyMuPDF", "timestamp": "2026-12-22T09:00:00Z"}],
        findings={"trusted": [], "suspicious": [], "unverified": []},
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1200
