import io
import time
import fitz
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import app
from app.services.comparison_engine import _select_best_recommendation


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((50, 60), text)
    out = doc.tobytes()
    doc.close()
    return out


def _make_offer_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1100, 600), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=22)
    y = 50
    for ln in lines:
        draw.text((60, y), ln, fill="black", font=font)
        y += 50
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_batch_mixed_pdf_and_image_handles_failures_independently(monkeypatch):
    from datetime import datetime, timezone
    from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
    from app.services import verification_engine

    orig_verify_site = verification_engine.verify_official_website

    async def fake_verify_site(details, discovered_website=None):
        if details.official_website and "acmetech.example" in details.official_website:
            return VerificationCheckResult(
                check_id="official_website",
                step_number=5,
                check_name="Checking the official website",
                category="website_domain",
                status=CheckStatus.COMPLETED,
                extracted_value=details.official_website,
                verified_value="Opened (https://acmetech.example) | HTTP 200",
                source="Live Website Inspector",
                timestamp=datetime.now(timezone.utc),
                explanation="Official website opened successfully.",
                risk_level=RiskSeverity.NONE,
                evidence_reliability="High",
                details={
                    "final_url": "https://acmetech.example",
                    "website_emails": ["hr@acmetech.example"],
                    "website_phones": ["9845012345"],
                    "website_text_sample": "Acme Technologies Bengaluru",
                    "brand_matched": True,
                },
            )
        return await orig_verify_site(details, discovered_website=discovered_website)

    monkeypatch.setattr(verification_engine, "verify_official_website", fake_verify_site)

    good_pdf = _make_pdf(
        "OFFER OF EMPLOYMENT\n"
        "Acme Technologies Private Limited\n"
        "Registered Office: 42 MG Road, Bengaluru, Karnataka 560001\n"
        "Website: https://acmetech.example\n"
        "HR Email: hr@acmetech.example\n"
        "Phone: +91 9845012345\n"
        "Offer Date: 10 November 2026\n"
        "Dear Candidate,\n"
        "Designation: Software Engineer\n"
        "Work Location: Bengaluru\n"
        "Annual CTC: INR 12,00,000\n"
        "Joining Date: 01 December 2026\n"
        "Terms and Conditions: Probation period 6 months, Notice period 60 days, NDA.\n"
        "Authorized Signatory: Priya Nair\n"
    )
    scam_pdf = _make_pdf(
        "OFFER LETTER\n"
        "Acme Technologies Private Limited\n"
        "HR Email: acme.hiring@gmail.com\n"
        "Phone: 9999999999\n"
        "Dear [Candidate Name],\n"
        "Designation: Daily Payout Copy Paste Agent\n"
        "Annual CTC: INR 85,00,000\n"
        "Pay registration fee of Rs 3500 via UPI @okaxis immediately!\n"
    )
    offer_png = _make_offer_png(
        [
            "OFFER LETTER - BETA CLOUD PVT LTD",
            "Candidate Name: Anita Rao",
            "Designation: QA Analyst",
            "Annual CTC: INR 7,50,000",
            "Joining Date: 15 December 2026",
            "HR Email: hr@betacloud.example | Website: https://betacloud.example",
        ]
    )

    with TestClient(app) as client:
        res = client.post(
            "/api/batch/upload-and-analyze",
            files=[
                ("files", ("good_offer.pdf", good_pdf, "application/pdf")),
                ("files", ("ocr_offer.png", offer_png, "image/png")),
                ("files", ("scam_offer.pdf", scam_pdf, "application/pdf")),
                ("files", ("bad_binary.exe", b"MZ\x90\x00not_valid", "application/octet-stream")),
            ],
        )
        assert res.status_code == 202, res.text
        batch_id = res.json()["batch_id"]
        assert res.json()["total_documents"] == 4
        assert res.json()["failed_documents"] == 1

        final_report = None
        for _ in range(90):
            poll = client.get(f"/api/batch/{batch_id}")
            assert poll.status_code == 200
            final_report = poll.json()
            if final_report["status"] == "completed":
                break
            time.sleep(0.25)

        assert final_report is not None
        assert final_report["status"] == "completed"
        assert final_report["total_documents"] == 4
        assert final_report["successfully_analysed"] == 3
        assert final_report["failed_documents"] == 1

        docs_by_name = {d["filename"]: d for d in final_report["documents"]}
        assert docs_by_name["bad_binary.exe"]["status"] == "failed"
        assert docs_by_name["good_offer.pdf"]["status"] == "completed"
        assert docs_by_name["ocr_offer.png"]["status"] == "completed"
        assert docs_by_name["scam_offer.pdf"]["status"] == "completed"
        assert docs_by_name["scam_offer.pdf"]["authenticity_score"] < docs_by_name["good_offer.pdf"]["authenticity_score"]
        assert docs_by_name["good_offer.pdf"]["authenticity_score"] > 65.0
        assert final_report["recommendation"]["has_recommendation"] is True
        assert final_report["recommendation"]["recommended_filename"] == "good_offer.pdf"


def test_recommendation_rejects_high_salary_fake_and_refuses_when_all_untrustworthy():
    # High salary alone does NOT override stronger authenticity evidence
    docs = [
        {
            "scan_id": "s1",
            "filename": "genuine_moderate_pay.pdf",
            "status": "completed",
            "is_offer_letter": True,
            "authenticity_score": 88.0,
            "authenticity_classification": "High authenticity confidence",
            "fraud_risk_score": 4.0,
            "evidence_coverage_percentage": 75.0,
            "offer_quality_score": 72.0,
            "company_name": "Reliable Tech Pvt Ltd",
            "job_role": "Software Engineer",
            "salary_package": "INR 10,00,000",
            "positive_indicators": [{"title": "OFFICIAL WEBSITE", "detail": "HTTP 200"}],
            "suspicious_indicators": [],
            "missing_details": [],
            "unverified_count": 1,
        },
        {
            "scan_id": "s2",
            "filename": "questionable_high_pay.pdf",
            "status": "completed",
            "is_offer_letter": True,
            "authenticity_score": 68.0,
            "authenticity_classification": "Likely genuine",
            "fraud_risk_score": 18.0,
            "evidence_coverage_percentage": 50.0,
            "offer_quality_score": 92.0,
            "company_name": "Startup X",
            "job_role": "Architect",
            "salary_package": "INR 45,00,000",
            "positive_indicators": [],
            "suspicious_indicators": [],
            "missing_details": [],
            "unverified_count": 3,
        },
    ]
    rec = _select_best_recommendation(docs)
    assert rec["has_recommendation"] is True
    assert rec["recommended_scan_id"] == "s1"

    # When all documents are untrustworthy (< 65% or critical risk), do NOT force a recommendation
    bad_docs = [
        {
            "scan_id": "b1",
            "filename": "fake1.pdf",
            "status": "completed",
            "is_offer_letter": True,
            "authenticity_score": 32.0,
            "fraud_risk_score": 70.0,
            "evidence_coverage_percentage": 60.0,
            "suspicious_indicators": [{"severity": "Critical"}],
        },
        {
            "scan_id": "b2",
            "filename": "unverified2.pdf",
            "status": "completed",
            "is_offer_letter": True,
            "authenticity_score": 52.0,
            "fraud_risk_score": 25.0,
            "evidence_coverage_percentage": 40.0,
            "suspicious_indicators": [],
        },
    ]
    no_rec = _select_best_recommendation(bad_docs)
    assert no_rec["has_recommendation"] is False
    assert no_rec["headline"] == "No sufficiently trustworthy offer found."
