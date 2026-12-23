import fitz
from docx import Document
from PIL import Image
import io

from app.extraction.detail_extractor import extract_offer_details
from app.extraction.docx_extractor import extract_docx_content
from app.extraction.image_ocr import extract_text_from_image_bytes
from app.extraction.pdf_extractor import extract_pdf_content


def test_pdf_extraction_and_detail_parsing(tmp_path):
    pdf_path = tmp_path / "synthetic_offer.pdf"
    doc = fitz.open()
    page = doc.new_page()
    sample_text = (
        "Northstar Tech Systems Private Limited\n"
        "CIN: U72900KA2018PTC114231\n"
        "GSTIN: 29AABCN1234F1Z5\n"
        "Website: https://example.com\n"
        "Offer Date: 10-03-2026\n"
        "Candidate Name: Rohan Sharma\n"
        "Designation: Software Engineer\n"
        "Work Location: Bengaluru, Karnataka\n"
        "Annual CTC: INR 12,00,000\n"
        "Monthly Salary: INR 1,00,000\n"
        "Joining Date: 01-04-2026\n"
        "HR Email: hr@example.com\n"
        "Recruiter Name: Ananya Verma\n"
        "Job ID: REQ-4091\n"
    )
    page.insert_text((50, 60), sample_text)
    doc.save(str(pdf_path))
    doc.close()

    extracted = extract_pdf_content(str(pdf_path))
    assert "Northstar Tech Systems Private Limited" in extracted["text"]
    assert extracted["page_count"] == 1

    details = extract_offer_details(extracted["text"], extraction_method=extracted["extraction_method"])
    assert details.candidate_name == "Rohan Sharma"
    assert details.company_legal_name == "Northstar Tech Systems Private Limited"
    assert details.cin == "U72900KA2018PTC114231"
    assert details.gstin == "29AABCN1234F1Z5"
    assert details.job_designation == "Software Engineer"
    assert details.hr_email == "hr@example.com"
    assert details.annual_package_numeric == 1200000.0
    assert details.job_id == "REQ-4091"


def test_docx_extraction_and_detail_parsing(tmp_path):
    docx_path = tmp_path / "synthetic_offer.docx"
    d = Document()
    d.add_paragraph("Acme Cloud Solutions Pvt Ltd")
    d.add_paragraph("Candidate Name: Priya Nair")
    d.add_paragraph("Designation: Backend Developer")
    d.add_paragraph("Annual CTC: 9.6 LPA")
    d.add_paragraph("HR Email: talent@acmecloud.example")
    d.save(str(docx_path))

    extracted = extract_docx_content(str(docx_path))
    assert "Priya Nair" in extracted["text"]
    details = extract_offer_details(extracted["text"], extraction_method="python-docx")
    assert details.candidate_name == "Priya Nair"
    assert details.job_designation == "Backend Developer"
    assert details.annual_package_numeric == 960000.0


def test_image_ocr_handles_missing_tesseract_or_blank_image_gracefully():
    buf = io.BytesIO()
    Image.new("RGB", (300, 120), color="white").save(buf, format="PNG")
    res = extract_text_from_image_bytes(buf.getvalue())
    assert "image_info" in res
    assert res["image_info"]["width"] == 300
    assert res["method"] == "ocr"


def test_scanned_pdf_ocr_and_varied_genuine_offer_classification(tmp_path):
    from PIL import ImageDraw, ImageFont
    from app.extraction.detail_extractor import classify_offer_letter_document

    # 1. Mixed scanned PDF (small 90-char footer + image body containing the offer text)
    img = Image.new("RGB", (1200, 650), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)
    y = 50
    for line in [
        "LETTER OF INTENT - NOVATECH SYSTEMS PVT LTD",
        "Date: 12 November 2026 | Location: Hyderabad",
        "We are thrilled to offer you the position of Cloud Engineer.",
        "Annual CTC: INR 14,00,000 per annum. Joining Date: 05 Dec 2026.",
        "Subject to verification of your education, projects, and certifications.",
        "HR Email: careers@novatech.example | https://novatech.example",
    ]:
        draw.text((60, y), line, fill="black", font=font)
        y += 55
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    scanned_pdf = tmp_path / "scanned_offer.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 780), "Confidential HR Document | Page 1 of 1 | Reference ID: NT-9921-2026 | Internal Copy")
    page.insert_image(fitz.Rect(30, 30, 560, 400), stream=img_buf.getvalue())
    doc.save(str(scanned_pdf))
    doc.close()

    extracted = extract_pdf_content(str(scanned_pdf))
    assert extracted["ocr_used"] is True
    assert "NOVATECH" in extracted["text"].upper() or "CLOUD ENGINEER" in extracted["text"].upper()

    details = extract_offer_details(extracted["text"], extraction_method=extracted["extraction_method"])
    is_offer, reason = classify_offer_letter_document(extracted["text"], details)
    assert is_offer is True, f"Genuine varied offer rejected: {reason}"

    # 2. Actual resume/CV must still be classified as NOT an offer letter
    resume_text = (
        "Curriculum Vitae\n"
        "Career Objective: Seeking a challenging software engineering role.\n"
        "Educational Qualification: B.Tech CSE, CGPA 8.7\n"
        "Technical Skills: Python, React, SQL, Docker\n"
        "Projects: E-Commerce App, ChatBot\n"
        "LinkedIn.com/in/candidate-profile | GitHub.com/candidate\n"
    )
    res_details = extract_offer_details(resume_text)
    is_cv_offer, cv_reason = classify_offer_letter_document(resume_text, res_details)
    assert is_cv_offer is False
    assert "Resume" in (cv_reason or "")

    # 3. Ensure company suffix & 'for' prose phrases do not grab whole sentences
    prose_text = (
        "Subject: Internship Offer\n"
        "For the purpose of your background verification and for the role of Java Developer,\n"
        "We are pleased to offer you an internship position at Zaalima Development Pvt. Ltd.\n"
        "Website: https://www.zaalima.in | HR Email: hr@zaalima.in | Annual CTC: 4.5 LPA\n"
    )
    prose_details = extract_offer_details(prose_text)
    assert prose_details.company_legal_name == "Zaalima Development Pvt. Ltd"
