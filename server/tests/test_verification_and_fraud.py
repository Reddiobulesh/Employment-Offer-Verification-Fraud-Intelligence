from datetime import datetime, timedelta, timezone
import pytest

from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult
from app.utils.validators import is_safe_public_url, validate_cin, validate_email_syntax, validate_gstin
from app.verification import domain_verification, website_verification
from app.verification.cross_verification import run_cross_verification
from app.verification.document_forensics import inspect_pdf_metadata, scan_suspicious_urls
from app.verification.fraud_intelligence import verify_known_fraud_indicators
from app.verification.salary_verification import verify_salary_consistency


def test_cin_and_gstin_validation():
    ok_cin, _ = validate_cin("U72900KA2018PTC114231")
    assert ok_cin is True

    bad_cin, _ = validate_cin("INVALID123")
    assert bad_cin is False

    # Construct a mathematically valid GSTIN check digit for 29AABCN1234F1Z?
    from app.utils.validators import GST_CHARSET
    prefix = "29AABCN1234F1Z"
    total = 0
    for idx, ch in enumerate(prefix):
        cp = GST_CHARSET.index(ch)
        q, r = divmod(cp * (1 if idx % 2 == 0 else 2), 36)
        total += q + r
    valid_gstin = prefix + GST_CHARSET[(36 - (total % 36)) % 36]
    assert validate_gstin(valid_gstin)[0] is True
    assert validate_gstin(prefix + "0")[0] is False or valid_gstin[-1] == "0"


def test_ssrf_guard_blocks_private_hosts():
    assert is_safe_public_url("http://127.0.0.1:8000/admin")[0] is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data")[0] is False
    assert is_safe_public_url("file:///etc/passwd")[0] is False
    assert is_safe_public_url("https://example.com")[0] is True


def test_email_syntax_validator():
    assert validate_email_syntax("hr@example.com")[0] is True
    assert validate_email_syntax("not-an-email")[0] is False


@pytest.mark.asyncio
async def test_fraud_detection_flags_advance_fee_and_upi():
    details = ExtractedOfferDetails(company_legal_name="Fake Corp Pvt Ltd")
    scam_text = (
        "Congratulations! No interview required. Direct selection. "
        "Please pay a refundable registration fee of Rs 2,500 to UPI ID scam@ybl "
        "within 2 hours or offer will be cancelled."
    )
    res = await verify_known_fraud_indicators(details, scam_text)
    assert res.status == CheckStatus.SUSPICIOUS
    assert res.risk_level == RiskSeverity.CRITICAL
    assert len(res.details["matched_rules"]) >= 3


@pytest.mark.asyncio
async def test_fraud_detection_allows_clean_offer_text():
    details = ExtractedOfferDetails(company_legal_name="Legit Systems Pvt Ltd")
    clean_text = (
        "We are pleased to offer you the position of Software Engineer at Legit Systems Pvt Ltd. "
        "Your annual CTC is INR 12,00,000 with a probation period of 6 months and notice period of 60 days."
    )
    res = await verify_known_fraud_indicators(details, clean_text)
    assert res.status == CheckStatus.COMPLETED
    assert res.risk_level == RiskSeverity.NONE


@pytest.mark.asyncio
async def test_salary_contradiction_detected():
    details = ExtractedOfferDetails(
        job_designation="Software Engineer",
        annual_package="INR 12,00,000",
        annual_package_numeric=1200000.0,
        monthly_salary="INR 30,000",
        monthly_salary_numeric=30000.0,
    )
    res = await verify_salary_consistency(details, "Annual CTC: 12,00,000 Monthly Salary: 30,000")
    assert res.status == CheckStatus.SUSPICIOUS
    assert any("contradicts" in a for a in res.details["anomalies"])


@pytest.mark.asyncio
async def test_cross_verification_allows_valid_past_dates_and_flags_mismatches(monkeypatch):
    details = ExtractedOfferDetails(
        company_legal_name="Demo Corp Pvt Ltd",
        cin="U72900KA2022PTC114231",
        hr_email="hr@democorp.com",
        official_website="https://democorp.com",
        offer_date="01-02-2021",
        joining_date="15-03-2021",
    )
    checks = {
        "company_identity": VerificationCheckResult(
            check_id="company_identity",
            step_number=2,
            check_name="Identifying the company",
            category="company_registration",
            status=CheckStatus.COMPLETED,
        )
    }
    contradictions = run_cross_verification(details, checks)
    assert contradictions == []

    # Domain mismatch & inverted date timeline must now be strictly flagged
    bad_details = ExtractedOfferDetails(
        company_legal_name="Demo Corp Pvt Ltd",
        hr_email="hr@otherdomain.com",
        official_website="https://democorp.com",
        offer_date="15-03-2021",
        joining_date="01-02-2021",
    )
    bad_contras = run_cross_verification(bad_details, checks)
    bad_ids = {c["id"] for c in bad_contras}
    assert "cross_email_website_domain_mismatch" in bad_ids
    assert "cross_date_timeline_mismatch" in bad_ids

    async def fake_rdap(domain, timeout):
        return {
            "creation_date": datetime.now(timezone.utc) - timedelta(days=30),
            "expiration_date": datetime.now(timezone.utc) + timedelta(days=335),
            "registrar": "Test Registrar",
        }

    monkeypatch.setattr(domain_verification, "_query_rdap", fake_rdap)
    dom_res = await domain_verification.verify_domain_age(details)
    assert dom_res.status == CheckStatus.COMPLETED
    assert dom_res.risk_level == RiskSeverity.NONE


@pytest.mark.asyncio
async def test_opened_website_www_http_https_is_verified_not_suspicious(monkeypatch):
    class FakeResp:
        def __init__(self, url):
            self.status_code = 200
            self.url = url
            self.history = []
            self.text = "<html><head><title>Codveda</title></head><body>Welcome</body></html>"

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url):
            return FakeResp(url)

    async def fake_urlscan(domain, timeout=8):
        return None

    monkeypatch.setattr(website_verification.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(website_verification, "check_urlscan_public", fake_urlscan)
    monkeypatch.setattr(website_verification, "inspect_ssl_certificate", lambda host, timeout=6: {"valid": False})

    for raw_url in ("www.codveda.com", "http://codveda.com", "https://codveda.com"):
        res = await website_verification.verify_official_website(
            ExtractedOfferDetails(company_legal_name="Codveda", official_website=raw_url)
        )
        assert res.status == CheckStatus.COMPLETED
        assert res.risk_level == RiskSeverity.NONE
        assert res.evidence_reliability == "High"


@pytest.mark.asyncio
async def test_real_offer_www_urls_and_pdf_mod_dates_not_flagged_as_fake():
    details = ExtractedOfferDetails(
        company_legal_name="Legit Corp Pvt Ltd",
        urls_found=["www.example.com", "mailto:hr@example.com"],
    )
    url_res = await scan_suspicious_urls(details)
    assert url_res.status == CheckStatus.COMPLETED
    assert url_res.risk_level == RiskSeverity.NONE

    meta_res = await inspect_pdf_metadata(
        "dummy.pdf",
        "pdf",
        {
            "creator": "Microsoft Word",
            "producer": "Adobe PDF Library",
            "creation_date": "2026-01-01T10:00:00Z",
            "mod_date": "2026-01-01T10:05:00Z",
        },
    )
    assert meta_res.status == CheckStatus.COMPLETED
    assert meta_res.risk_level == RiskSeverity.NONE


@pytest.mark.asyncio
async def test_enhanced_contact_terms_wording_and_job_portal_checks(monkeypatch, tmp_path):
    from app.extraction.detail_extractor import extract_offer_details
    from app.verification import job_verification, recruiter_verification
    from app.verification.cross_verification import run_cross_verification
    from app.verification.document_forensics import check_document_integrity

    # 1. Legit offer with T&C clauses, phone, address, corporate mail matching website
    legit_text = (
        "Acme Technologies Private Limited\n"
        "Registered Office: 42 MG Road, Bengaluru, Karnataka 560001\n"
        "Website: https://acmetech.example\n"
        "HR Email: careers@acmetech.example\n"
        "Phone: +91 9845012345\n"
        "Offer Date: 10 November 2026\n"
        "Dear Candidate,\n"
        "Designation: Software Engineer\n"
        "Work Location: Bengaluru\n"
        "Annual CTC: INR 12,00,000\n"
        "Joining Date: 01 December 2026\n"
        "Terms and Conditions: Probation period of 6 months, notice period of 60 days, "
        "confidentiality NDA agreement, and background verification apply.\n"
        "Authorized Signatory: Priya Nair\n"
    )
    legit_details = extract_offer_details(legit_text)
    assert "probation_policy" in legit_details.terms_clauses
    assert "notice_period_clause" in legit_details.terms_clauses
    assert "confidentiality_nda" in legit_details.terms_clauses
    assert not legit_details.template_placeholders

    monkeypatch.setattr(recruiter_verification, "_check_mx", lambda dom, timeout: ["mx1.acmetech.example"])
    site_data = {
        "final_url": "https://acmetech.example",
        "website_emails": ["careers@acmetech.example"],
        "website_phones": ["9845012345"],
        "website_text_sample": "Acme Technologies Bengaluru Karnataka MG Road careers@acmetech.example",
        "careers_links": ["https://acmetech.example/careers"],
        "portal_links": ["https://www.linkedin.com/company/acme-technologies"],
    }
    rec_res = await recruiter_verification.verify_recruiter_details(legit_details, website_data=site_data)
    assert rec_res.status == CheckStatus.COMPLETED
    assert rec_res.details["mail_verified_on_site"] is True
    assert rec_res.details["phone_verified_on_site"] is True
    assert rec_res.details["location_verified_on_site"] is True

    dummy_file = tmp_path / "dummy.docx"
    dummy_file.write_bytes(b"PK")
    int_res = await check_document_integrity(str(dummy_file), "docx", {"text": legit_text}, details=legit_details)
    assert int_res.status == CheckStatus.COMPLETED
    assert len(int_res.details["terms_clauses"]) >= 3

    # 2. Fake template with placeholders, spam role, webmail impersonation, synthetic phone
    fake_text = (
        "Acme Technologies Private Limited\n"
        "Website: https://acmetech.example\n"
        "HR Email: acme.recruiter@gmail.com\n"
        "Phone: 9999999999\n"
        "Dear [Candidate Name],\n"
        "Designation: Daily Payout Copy Paste Agent\n"
        "Offer Date: 15 November 2026\n"
        "Joining Date: 01 January 2026\n"
        "Congratulation you are selected without interview!! Pay registration fee Rs 2500!!!\n"
    )
    fake_details = extract_offer_details(fake_text)
    assert fake_details.template_placeholders

    fake_rec = await recruiter_verification.verify_recruiter_details(fake_details, website_data=site_data)
    assert fake_rec.status == CheckStatus.SUSPICIOUS
    assert fake_rec.risk_level == RiskSeverity.HIGH

    fake_int = await check_document_integrity(str(dummy_file), "docx", {"text": fake_text}, details=fake_details)
    assert fake_int.status == CheckStatus.SUSPICIOUS

    fake_job = await job_verification.verify_job_listings(fake_details, website_data=site_data)
    assert fake_job.status == CheckStatus.SUSPICIOUS

    contras = run_cross_verification(fake_details, {"official_website": VerificationCheckResult(
        check_id="official_website", step_number=5, check_name="Site", category="website_domain",
        status=CheckStatus.COMPLETED, details={"final_url": "https://acmetech.example"}
    )})
    contra_ids = {c["id"] for c in contras}
    assert "cross_email_website_free_provider" in contra_ids
    assert "cross_date_timeline_mismatch" in contra_ids


@pytest.mark.asyncio
async def test_missing_company_role_or_package_flagged_suspicious_not_trusted():
    from app.verification import company_verification, job_verification, salary_verification

    empty_details = ExtractedOfferDetails(candidate_name="Test Candidate")
    comp_res = await company_verification.verify_company_identity(empty_details)
    role_res = await job_verification.verify_job_listings(empty_details)
    sal_res = await salary_verification.verify_salary_consistency(empty_details, "Offer letter text without package")

    assert comp_res.status == CheckStatus.SUSPICIOUS
    assert comp_res.risk_level == RiskSeverity.HIGH
    assert role_res.status == CheckStatus.SUSPICIOUS
    assert sal_res.status == CheckStatus.SUSPICIOUS


@pytest.mark.asyncio
async def test_missing_company_and_website_flagged_suspicious_and_fake_under_65():
    from app.scoring.authenticity_score import calculate_authenticity_score
    from app.verification import company_verification, website_verification

    unknown_details = ExtractedOfferDetails(
        company_legal_name="NonExistent Phantom Tech Pvt Ltd",
        job_designation="Developer",
        annual_package="INR 8,00,000",
    )
    comp_res = await company_verification.verify_company_identity(unknown_details)
    web_res = await website_verification.verify_official_website(unknown_details)

    assert comp_res.status == CheckStatus.SUSPICIOUS
    assert web_res.status == CheckStatus.SUSPICIOUS

    checks = [comp_res, web_res]
    contras = run_cross_verification(unknown_details, {"company_identity": comp_res, "official_website": web_res})
    assert any(c["id"] == "cross_company_and_website_unverified" for c in contras)

    score, classification, _, _ = calculate_authenticity_score(checks, contras)
    assert score <= 45.0
    assert classification in {"Low authenticity confidence", "Suspicious"}
