from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from app.models.offer_letter import ExtractedOfferDetails
from app.utils.validators import CIN_REGEX, GSTIN_REGEX

EMAIL_FINDER = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
URL_FINDER = re.compile(r"(?:https?://|www\.)[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s<>\"]*)?", re.IGNORECASE)
OCR_WWW_FINDER = re.compile(r"\b(?:www|wrw|wrew|wow)[.\s]+([a-zA-Z0-9-]{3,}\.[a-zA-Z]{2,}(?:\.[a-zA-Z]{2,})?)\b", re.IGNORECASE)
BARE_DOMAIN_FINDER = re.compile(r"(?<![a-zA-Z0-9._%+-@])\b([a-zA-Z0-9-]{3,}\.(?:com|in|co\.in|org|net|io|ai|tech|co))\b", re.IGNORECASE)
CIN_FINDER = re.compile(r"\b([LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6})\b")
GSTIN_FINDER = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1})\b")
PHONE_FINDER = re.compile(r"(?:\+?91[\s\-().]?)?[6-9][0-9]{9}\b|\+[1-9][0-9\s\-().]{8,16}[0-9]")
PIN_CODE_FINDER = re.compile(r"\b[1-9][0-9]{5}\b")
PLACEHOLDER_FINDER = re.compile(
    r"\[(?:insert|company|candidate|name|date|salary|ctc|location|designation|address|role)[^\]]{0,40}\]|"
    r"\{\{[A-Za-z0-9_\s]{2,30}\}\}|"
    r"<<[A-Za-z0-9_\s]{2,30}>>|"
    r"\b(?:XXXX+|TBD|TO BE DECIDED)\b",
    re.IGNORECASE,
)

TERMS_CLAUSE_PATTERNS: Dict[str, re.Pattern[str]] = {
    "probation_policy": re.compile(r"(?i)\b(probation(?:\s+period)?|confirmation\s+of\s+service)\b"),
    "notice_period_clause": re.compile(r"(?i)\b(notice\s+period|resignation|termination\s+notice)\b"),
    "working_hours_leave": re.compile(r"(?i)\b(working\s+hours|work\s+hours|shift\s+timings|leave\s+policy|annual\s+leave|paid\s+leave)\b"),
    "confidentiality_nda": re.compile(r"(?i)\b(confidential(?:ity)?|non[\s-]disclosure|nda|proprietary\s+information)\b"),
    "background_verification": re.compile(r"(?i)\b(background\s+(?:verification|check)|document\s+verification|medical\s+fitness)\b"),
    "compensation_breakup": re.compile(r"(?i)\b(basic\s+salary|hra|house\s+rent\s+allowance|provident\s+fund|pf|gratuity|ctc|cost\s+to\s+company)\b"),
    "governing_law_conduct": re.compile(r"(?i)\b(code\s+of\s+conduct|company\s+policies|rules\s+and\s+regulations|jurisdiction|terms\s+(?:&|and)\s+conditions)\b"),
    "acceptance_signoff": re.compile(r"(?i)\b(acceptance\s+of\s+offer|sign\s+and\s+return|candidate\s+signature|authorized\s+signatory|authorised\s+signatory)\b"),
}

PORTAL_DOMAINS = (
    "linkedin.com", "naukri.com", "indeed.com", "glassdoor.", "internshala.com", "foundit.in", "monster.",
)

COMPANY_SUFFIX_PATTERN = re.compile(
    r"\b((?:[A-Z0-9][A-Za-z0-9&.,'\-]*[ ]+){1,6}(?i:Private Limited|Pvt\.?[ ]*Ltd\.?|Limited|Ltd\.?|LLP|Inc\.?|Corporation|Corp\.?|Solutions[ ]+Pvt\.?[ ]*Ltd\.?|Technologies[ ]+Pvt\.?[ ]*Ltd\.?))\b"
)


def _search_label(text: str, labels: List[str], max_len: int = 100) -> Optional[str]:
    for label in labels:
        pattern = re.compile(
            rf"(?im)^\s*(?:{label})\s*[:\-–]\s*([^\n\r|]{{2,{max_len}}})"
        )
        m = pattern.search(text)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" .,-|")
            if val:
                return val
    return None


def _search_inline_label(text: str, labels: List[str], max_len: int = 90) -> Optional[str]:
    for label in labels:
        pattern = re.compile(
            rf"(?i)\b(?:{label})\s*[:\-–]?\s*([A-Za-z0-9₹$,.\-/\s&()']{{2,{max_len}}})(?=\n|\r|\.|,|;|\||$)"
        )
        m = pattern.search(text)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" .,-|")
            if val:
                return val
    return None


def _parse_money_to_inr(raw: Optional[str], is_monthly: bool = False) -> Optional[float]:
    if not raw:
        return None
    cleaned = raw.replace(",", "").strip()
    m_lpa = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:LPA|Lakhs?|Lacs?)", cleaned, re.IGNORECASE)
    if m_lpa:
        val = float(m_lpa.group(1)) * 100_000.0
        return val / 12.0 if is_monthly else val

    m_num = re.search(r"([0-9]+(?:\.[0-9]+)?)", cleaned)
    if not m_num:
        return None
    val = float(m_num.group(1))
    if "$" in raw or "USD" in raw.upper():
        val *= 83.0
    return val


def extract_offer_details(
    text: str,
    embedded_links: Optional[List[str]] = None,
    extraction_method: str = "unknown",
) -> ExtractedOfferDetails:
    embedded_links = embedded_links or []
    normalized = text or ""

    mailto_emails = [
        link[7:].split("?")[0].strip()
        for link in embedded_links
        if isinstance(link, str) and link.lower().startswith("mailto:")
    ]
    web_embedded_links = [
        link for link in embedded_links
        if isinstance(link, str) and link.lower().startswith(("http://", "https://", "www."))
    ]

    emails = sorted(set(EMAIL_FINDER.findall(normalized) + [e for e in mailto_emails if EMAIL_FINDER.fullmatch(e)]))
    from app.utils.validators import FREE_EMAIL_PROVIDERS
    raw_urls = URL_FINDER.findall(normalized) + web_embedded_links
    for m_www in OCR_WWW_FINDER.finditer(normalized):
        raw_urls.append(f"https://www.{m_www.group(1).lower()}")
    for m_dom in BARE_DOMAIN_FINDER.finditer(normalized):
        dom = m_dom.group(1).lower()
        if dom not in FREE_EMAIL_PROVIDERS:
            raw_urls.append(f"https://{dom}")

    urls = sorted({
        (f"https://{u.strip()}" if u.strip().lower().startswith("www.") else u.strip())
        for u in raw_urls
        if u and u.strip()
    })

    cin_match = CIN_FINDER.search(normalized.upper())
    cin = cin_match.group(1) if cin_match else _search_label(normalized, ["CIN", "Corporate Identification Number", "Company Registration No", "Registration No"])
    if cin:
        cin = cin.strip().upper().split()[0]

    gst_match = GSTIN_FINDER.search(normalized.upper())
    gstin = gst_match.group(1) if gst_match else _search_label(normalized, ["GSTIN", "GST No", "GST Number", "GST"])
    if gstin:
        gstin = gstin.strip().upper().split()[0]

    candidate_name = _search_label(
        normalized,
        ["Candidate Name", "Name of Candidate", "Applicant Name", "To", "Dear"],
        max_len=70,
    )
    if not candidate_name:
        m_dear = re.search(r"(?im)^\s*Dear\s+([A-Z][A-Za-z.\s]{2,50}?)(?:,|\n|$)", normalized)
        if m_dear:
            candidate_name = m_dear.group(1).strip()

    company_legal_name = _search_label(
        normalized,
        ["Company Name", "Organization", "Employer", "Legal Name", "Registered Name"],
        max_len=90,
    )
    if not company_legal_name:
        m_comp = COMPANY_SUFFIX_PATTERN.search(normalized[:1500])
        if m_comp:
            company_legal_name = re.sub(r"\s+", " ", m_comp.group(1)).strip()
    if not company_legal_name:
        m_welcome = re.search(
            r"(?i)(?:welcome to|offer of employment (?:with|at)|internship (?:position|role) at|on behalf of|join)\s+(?:the\s+)?([A-Z][A-Za-z0-9&.,'\- ]{2,60}?)(?:\s+family\b|\s+as\b|\s+for\b|\.|,|\n|$)",
            normalized[:2000],
        )
        if not m_welcome:
            m_welcome = re.search(
                r"(?m)^\s*For\s+([A-Z][A-Za-z0-9&.,'\- ]{2,60}?)(?:\n|$)",
                normalized,
            )
        if m_welcome:
            candidate_comp = re.sub(r"\s+", " ", m_welcome.group(1)).strip(" ,.-")
            bad_cands = {"our team", "the company", "our company", "purpose of your", "role of java"}
            if (
                len(candidate_comp) >= 3
                and candidate_comp.lower() not in bad_cands
                and not candidate_comp.lower().startswith(("purpose of", "role of", "position of"))
            ):
                company_legal_name = candidate_comp

    company_trade_name = _search_label(normalized, ["Trade Name", "Brand Name", "Doing Business As", "DBA"], max_len=80)
    if not company_trade_name and company_legal_name:
        company_trade_name = re.sub(
            r"\b(?:Private Limited|Pvt\.?\s*Ltd\.?|Limited|Ltd\.?|LLP|Inc\.?)\b",
            "",
            company_legal_name,
            flags=re.IGNORECASE,
        ).strip(" ,.")

    company_address = _search_label(
        normalized,
        ["Registered Office", "Company Address", "Registered Address", "Office Address", "Corporate Office", "Address"],
        max_len=180,
    )
    if not company_address:
        m_addr = re.search(
            r"(?im)(?:Registered\s+Office|Corporate\s+Office|Office\s+Address|Address)\s*[:\-–]?\s*\n?\s*([^\n]{8,140}(?:\n[^\n]{4,100})?)",
            normalized,
        )
        if m_addr:
            cand_addr = re.sub(r"\s+", " ", m_addr.group(1)).strip(" ,.-")
            if len(cand_addr) >= 10:
                company_address = cand_addr[:180]
    if not company_address:
        m_pin = re.search(r"([A-Z][A-Za-z\s,.\-]{2,50}[-,\s]+[1-9][0-9]{5})\b", normalized)
        if m_pin:
            company_address = re.sub(r"\s+", " ", m_pin.group(1)).strip(" ,.-")

    official_website = _search_label(normalized, ["Website", "Official Website", "Company Website", "URL", "Web"], max_len=100)
    ignored_domains = (
        "bit.ly", "tinyurl", "t.co", "goo.gl", "maps.google",
        "linkedin.com", "instagram.com", "facebook.com", "twitter.com", "x.com", "youtube.com", "github.com",
        "docusign", "hellosign", "adobesign", "signnow",
        "zoom.us", "meet.google.com", "teams.microsoft.com",
        "workday", "myworkdayjobs", "greenhouse.io", "lever.co", "smartrecruiters", "icims", "taleo", "bamboohr",
        "wa.me",
    )
    if not official_website and urls:
        candidate_urls = [u for u in urls if not any(s in u.lower() for s in ignored_domains)]
        if candidate_urls:
            brand_toks = [
                t.lower()
                for t in re.findall(r"[A-Za-z]{4,}", company_trade_name or company_legal_name or "")
                if t.lower() not in {"private", "limited", "india", "solutions", "technologies", "services", "group"}
            ]
            if brand_toks:
                candidate_urls.sort(
                    key=lambda u: (0 if any(bt in u.lower() for bt in brand_toks) else 1, u)
                )
            official_website = candidate_urls[0]

    hr_email = _search_label(normalized, ["HR Email", "Official Email", "Recruiter Email", "Contact Email"], max_len=80)
    if not hr_email:
        hr_email = _search_label(normalized, ["Email"], max_len=80)
    if hr_email:
        em = EMAIL_FINDER.search(hr_email)
        hr_email = em.group(0) if em else hr_email
    if (not hr_email or any(hr_email.lower().endswith(f"@{p}") for p in ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "rediffmail.com", "protonmail.com"))) and emails:
        corp_emails = [
            e for e in emails
            if not any(e.lower().endswith(f"@{p}") for p in ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "rediffmail.com", "protonmail.com"))
        ]
        if corp_emails:
            hr_email = corp_emails[0]
        elif not hr_email:
            hr_email = emails[0]

    recruiter_name = _search_label(normalized, ["Recruiter Name", "HR Name", "Recruiter", "Contact Person", "Issued By", "HR Representative"], max_len=70)
    recruiter_designation = _search_label(normalized, ["Recruiter Designation", "HR Designation", "Sender Designation"], max_len=70)
    signatory_name = _search_label(normalized, ["Authorized Signatory", "Signatory", "Signed By", "For and on behalf of", "Approved By"], max_len=70)
    if not signatory_name:
        m_sig = re.search(r"(?im)(?:Sincerely|Regards|Warm Regards|Yours Truly),?\s*\n+\s*([A-Z][A-Za-z.\s]{2,50})", normalized)
        if m_sig:
            signatory_name = m_sig.group(1).strip()

    job_designation = _search_label(normalized, ["Designation", "Job Title", "Position", "Role", "Job Designation", "Post"], max_len=80)
    if not job_designation:
        m_role = re.search(
            r"(?i)(?:offer you the (?:position|role|post) of|appointed\s+as|selected\s+(?:as|for\s+the\s+(?:position|role|post)\s+of)|join\s+(?:us\s+)?as)\s+(?:an?\s+)?([A-Za-z0-9\s\-/&]{3,60}?)(?:\s+at|\s+in|\s+with|\s+on|\.|,|\n|$)",
            normalized,
        )
        if m_role:
            job_designation = m_role.group(1).strip(" .,-")

    department = _search_label(normalized, ["Department", "Division", "Business Unit", "Team"], max_len=70)
    work_location = _search_label(normalized, ["Work Location", "Job Location", "Location", "Posting Location", "Base Location", "Place of Posting"], max_len=80)
    if not work_location:
        m_loc = re.search(
            r"(?i)(?:based\s+(?:in|out\s+of)|posted\s+at|work\s+location\s+(?:is|will\s+be)(?:\s+in|\s+at)?|at\s+our)\s+([A-Z][A-Za-z\s,]{2,40}?)(?:\s+office|\.|,|\n|$)",
            normalized,
        )
        if m_loc:
            cand_loc = m_loc.group(1).strip(" ,.-")
            if len(cand_loc) >= 3 and cand_loc.lower() not in {"the", "our", "company"}:
                work_location = cand_loc

    annual_package = _search_label(
        normalized,
        ["Annual CTC", "Annual Package", "Total CTC", "CTC", "Cost to Company", "Annual Compensation", "Total Compensation", "Annual Salary", "Gross Salary", "Salary Package", "Remuneration", "Fixed Pay", "Package"],
        max_len=60,
    )
    if not annual_package:
        m_ctc = re.search(
            r"(?i)(?:(?:annual\s+(?:ctc|package|compensation|salary)|ctc|package|compensation|remuneration)\s+(?:will\s+be|of|is)\s+(?:INR|Rs\.?|₹|\$|USD)?\s*[0-9,]+(?:\.[0-9]+)?(?:\s*(?:per\s+annum|per\s+year|p\.a\.|PA|LPA|Lakhs?))?|(?:INR|Rs\.?|₹|\$)\s*[0-9,]+(?:\.[0-9]+)?\s*(?:per\s+annum|per\s+year|p\.a\.|PA|LPA|Lakhs?)|[0-9]+(?:\.[0-9]+)?\s*LPA)",
            normalized,
        )
        if m_ctc:
            annual_package = m_ctc.group(0).strip()

    monthly_salary = _search_label(normalized, ["Monthly Salary", "Gross Monthly", "In-Hand Salary", "Monthly Compensation", "Monthly Pay"], max_len=60)
    if not monthly_salary:
        m_mon = re.search(
            r"(?i)(?:INR|Rs\.?|₹|\$)\s*[0-9,]+(?:\.[0-9]+)?\s*(?:per\s+month|p\.m\.|/month|/mo)\b",
            normalized,
        )
        if m_mon:
            monthly_salary = m_mon.group(0).strip()

    stipend = _search_label(normalized, ["Stipend", "Monthly Stipend", "Training Stipend"], max_len=60)
    if not stipend:
        m_stip = re.search(
            r"(?i)stipend\s+(?:of|is|will\s+be)\s+(?:INR|Rs\.?|₹|\$)?\s*[0-9,]+(?:\.[0-9]+)?",
            normalized,
        )
        if m_stip:
            stipend = m_stip.group(0).strip()
    basic_salary = _search_label(normalized, ["Basic Salary", "Basic Pay", "Basic"], max_len=50)
    hra = _search_label(normalized, ["HRA", "House Rent Allowance"], max_len=50)
    variable_pay = _search_label(normalized, ["Variable Pay", "Performance Bonus", "Bonus", "Variable Compensation"], max_len=50)

    joining_date = _search_label(normalized, ["Joining Date", "Date of Joining", "DOJ", "Start Date", "Commencement Date"], max_len=50)
    offer_date = _search_label(normalized, ["Offer Date", "Date of Offer", "Issue Date", "Date"], max_len=50)
    if not offer_date:
        m_date = re.search(
            r"\b([0-9]{1,2}[/\-][0-9]{1,2}[/\-](?:19|20)[0-9]{2}|(?:19|20)[0-9]{2}[/\-][0-9]{1,2}[/\-][0-9]{1,2}|[0-9]{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*,?\s+(?:19|20)[0-9]{2})\b",
            normalized[:1800],
            re.IGNORECASE,
        )
        if m_date:
            offer_date = m_date.group(1).strip()
    reporting_manager = _search_label(normalized, ["Reporting Manager", "Reporting To", "Reports To", "Manager"], max_len=70)
    working_hours = _search_label(normalized, ["Working Hours", "Work Hours", "Shift Timings", "Office Hours"], max_len=60)
    probation_period = _search_label(normalized, ["Probation Period", "Probation"], max_len=50)
    notice_period = _search_label(normalized, ["Notice Period", "Notice"], max_len=50)
    job_id = _search_label(normalized, ["Job ID", "Requisition ID", "Req ID", "Reference No", "Offer Ref", "Ref No"], max_len=50)

    all_phones = sorted({
        re.sub(r"\s+", " ", p.group(0)).strip()
        for p in PHONE_FINDER.finditer(normalized)
        if len(re.sub(r"\D", "", p.group(0))) >= 10
    })
    contact_number = _search_label(normalized, ["Phone", "Contact Number", "Mobile", "Tel", "Telephone", "Helpline"], max_len=40)
    if not contact_number and all_phones:
        contact_number = all_phones[0]

    portal_urls = sorted({u for u in urls if any(pd in u.lower() for pd in PORTAL_DOMAINS)})
    terms_clauses = [
        clause_name
        for clause_name, clause_re in TERMS_CLAUSE_PATTERNS.items()
        if clause_re.search(normalized)
    ]
    template_placeholders = sorted({
        m.group(0).strip()
        for m in PLACEHOLDER_FINDER.finditer(normalized)
    })[:10]

    if not company_legal_name and not company_trade_name:
        from app.utils.validators import FREE_EMAIL_PROVIDERS, normalize_domain
        dom = normalize_domain(official_website) if official_website else (
            normalize_domain(hr_email) if hr_email and normalize_domain(hr_email) not in FREE_EMAIL_PROVIDERS else None
        )
        if dom:
            company_trade_name = dom.split(".")[0].capitalize()

    annual_num = _parse_money_to_inr(annual_package, is_monthly=False)
    monthly_num = _parse_money_to_inr(monthly_salary, is_monthly=True)
    if annual_num is None and monthly_num is not None:
        annual_num = monthly_num * 12.0
    if monthly_num is None and annual_num is not None:
        monthly_num = round(annual_num / 12.0, 2)

    details = ExtractedOfferDetails(
        candidate_name=candidate_name,
        company_legal_name=company_legal_name,
        company_trade_name=company_trade_name,
        company_address=company_address,
        cin=cin,
        gstin=gstin,
        official_website=official_website,
        hr_email=hr_email,
        recruiter_name=recruiter_name,
        recruiter_designation=recruiter_designation,
        job_designation=job_designation,
        department=department,
        work_location=work_location,
        annual_package=annual_package,
        annual_package_numeric=annual_num,
        monthly_salary=monthly_salary,
        monthly_salary_numeric=monthly_num,
        stipend=stipend,
        basic_salary=basic_salary,
        hra=hra,
        variable_pay=variable_pay,
        joining_date=joining_date,
        offer_date=offer_date,
        reporting_manager=reporting_manager,
        working_hours=working_hours,
        probation_period=probation_period,
        notice_period=notice_period,
        job_id=job_id,
        signatory_name=signatory_name,
        contact_number=contact_number,
        phone_numbers_found=all_phones,
        urls_found=urls,
        portal_urls_found=portal_urls,
        emails_found=emails,
        terms_clauses=terms_clauses,
        template_placeholders=template_placeholders,
        extraction_method=extraction_method,
        raw_text_length=len(normalized),
        raw_text_excerpt=normalized[:6000],
    )

    confidence: Dict[str, float] = {}
    for field_name, val in details.model_dump().items():
        if field_name in {"urls_found", "portal_urls_found", "emails_found", "phone_numbers_found", "terms_clauses", "template_placeholders", "extraction_method", "raw_text_length", "raw_text_excerpt", "field_confidence", "annual_package_numeric", "monthly_salary_numeric"}:
            continue
        if val:
            confidence[field_name] = 0.9 if field_name in {"cin", "gstin", "hr_email"} else 0.78
        else:
            confidence[field_name] = 0.0
    details.field_confidence = confidence

    return details


_EXPLICIT_OFFER_PHRASES = (
    "offer letter",
    "letter of offer",
    "letter of appointment",
    "appointment letter",
    "offer of employment",
    "employment offer",
    "offer cum appointment",
    "provisional offer",
    "letter of intent",
    "employment letter",
    "joining letter",
    "pleased to offer",
    "delighted to offer",
    "glad to offer",
    "happy to offer",
    "thrilled to offer",
    "excited to offer",
    "pleased to appoint",
    "pleased to confirm",
    "we are offering you",
    "welcome aboard",
    "congratulations on your selection",
    "internship offer",
    "offer of internship",
    "offer you the position",
    "offer you the role",
    "offer you the post",
    "selected for the position",
    "selected for the role",
    "appointed as",
    "terms of employment",
    "terms of your employment",
    "terms and conditions of employment",
    "acceptance of offer",
    "accept this offer",
    "offer will be cancelled",
    "sub: offer",
    "subject: offer",
    "subject: internship",
    "subject: employment",
)

_SUPPORTING_OFFER_PHRASES = (
    "date of joining",
    "joining date",
    "annual ctc",
    "cost to company",
    "compensation package",
    "salary structure",
    "probation period",
    "notice period",
    "reporting manager",
    "authorized signatory",
    "authorised signatory",
    "stipend",
    "gross salary",
    "basic salary",
    "hra",
    "commencement date",
    "employment agreement",
    "remuneration",
    "work location",
    "designation",
    "dear ",
)

_RESUME_SIGNALS = (
    "curriculum vitae",
    "career objective",
    "professional summary",
    "profile summary",
    "employment history",
    "educational qualification",
    "academic background",
    "technical skills",
    "core competencies",
    "key skills",
    "extracurricular",
    "hobbies",
    "languages known",
    "cgpa",
    "linkedin.com/in/",
    "github.com/",
    "references available upon request",
)

_OTHER_NON_OFFER_SIGNALS = (
    "tax invoice",
    "invoice no",
    "bill to",
    "total amount due",
    "marksheet",
    "grade card",
    "hall ticket",
    "admit card",
    "abstract",
    "literature review",
    "bibliography",
)


def classify_offer_letter_document(
    raw_text: str, details: ExtractedOfferDetails
) -> Tuple[bool, Optional[str]]:
    """
    Determines whether extracted document text represents an employment/internship offer letter
    versus an unrelated document such as a resume/CV, invoice, or academic record.
    Returns (is_offer_letter, reason_if_not).
    """
    text_low = re.sub(r"\s+", " ", (raw_text or "").lower()).strip()
    if not text_low:
        return False, "No readable text was found in this document, so it could not be verified as an offer letter."

    explicit_hits = [p for p in _EXPLICIT_OFFER_PHRASES if p in text_low]
    supporting_hits = [p for p in _SUPPORTING_OFFER_PHRASES if p in text_low]

    if details.annual_package or details.monthly_salary or details.stipend:
        supporting_hits.append("compensation_field")
    if details.job_designation:
        supporting_hits.append("designation_field")
    if details.joining_date:
        supporting_hits.append("joining_date_field")
    if details.probation_period or details.notice_period or details.terms_clauses:
        supporting_hits.append("employment_terms_field")
    if details.offer_date:
        supporting_hits.append("offer_date_field")
    if details.company_legal_name or details.company_trade_name:
        supporting_hits.append("company_field")

    resume_hits = [p for p in _RESUME_SIGNALS if re.search(rf"\b{re.escape(p)}\b", text_low)]
    if re.search(r"(?im)^\s*(?:resume|curriculum\s+vitae)\s*$", raw_text or ""):
        resume_hits.append("resume_heading")
    other_hits = [p for p in _OTHER_NON_OFFER_SIGNALS if p in text_low]

    # Clear Resume / CV detection only when explicit offer phrasing is absent AND strong CV cues dominate
    if len(resume_hits) >= 4 and len(explicit_hits) == 0:
        return (
            False,
            "This document appears to be a Resume / CV (contains resume sections like skills, education, or career objective) rather than an employment offer letter.",
        )
    if len(resume_hits) >= 6 and len(explicit_hits) <= 1 and len(supporting_hits) <= 2:
        return (
            False,
            "This document appears to be a Resume / CV rather than an employment offer letter.",
        )

    # Clear Invoice / Marksheet / Academic paper detection
    if len(other_hits) >= 2 and len(explicit_hits) == 0 and len(supporting_hits) <= 1:
        return (
            False,
            "This document appears to be an invoice, academic record, or general document rather than an employment offer letter.",
        )

    # General non-offer check: require either an explicit offer cue, scam offer cue, or 2+ offer fields/terms
    has_scam_offer_cue = bool(
        re.search(r"(?i)\b(registration\s+fee|security\s+deposit|joining\s+fee|interview\s+fee|no\s+interview|offer\s+cancelled|appointed|selection)\b", text_low)
    )
    if len(explicit_hits) == 0 and len(supporting_hits) < 2 and not has_scam_offer_cue:
        return (
            False,
            "This document does not contain employment offer terms (such as an offer statement, role compensation, or joining details), so it is not an offer letter.",
        )

    return True, None
