from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExtractedOfferDetails(BaseModel):
    candidate_name: Optional[str] = None
    company_legal_name: Optional[str] = None
    company_trade_name: Optional[str] = None
    company_address: Optional[str] = None
    cin: Optional[str] = None
    gstin: Optional[str] = None
    official_website: Optional[str] = None
    hr_email: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_designation: Optional[str] = None
    job_designation: Optional[str] = None
    department: Optional[str] = None
    work_location: Optional[str] = None
    annual_package: Optional[str] = None
    annual_package_numeric: Optional[float] = None
    monthly_salary: Optional[str] = None
    monthly_salary_numeric: Optional[float] = None
    stipend: Optional[str] = None
    basic_salary: Optional[str] = None
    hra: Optional[str] = None
    variable_pay: Optional[str] = None
    joining_date: Optional[str] = None
    offer_date: Optional[str] = None
    reporting_manager: Optional[str] = None
    working_hours: Optional[str] = None
    probation_period: Optional[str] = None
    notice_period: Optional[str] = None
    job_id: Optional[str] = None
    signatory_name: Optional[str] = None
    contact_number: Optional[str] = None
    phone_numbers_found: List[str] = Field(default_factory=list)
    urls_found: List[str] = Field(default_factory=list)
    portal_urls_found: List[str] = Field(default_factory=list)
    emails_found: List[str] = Field(default_factory=list)
    terms_clauses: List[str] = Field(default_factory=list)
    template_placeholders: List[str] = Field(default_factory=list)
    extraction_method: str = "unknown"
    raw_text_length: int = 0
    raw_text_excerpt: str = ""
    field_confidence: Dict[str, float] = Field(default_factory=dict)


class OfferLetterRecord(BaseModel):
    scan_id: str
    original_filename: str
    stored_filename: str
    file_extension: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    uploaded_at: datetime
    expires_at: datetime
    status: str = "uploaded"  # uploaded, queued, running, completed, failed
    file_deleted: bool = False
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
