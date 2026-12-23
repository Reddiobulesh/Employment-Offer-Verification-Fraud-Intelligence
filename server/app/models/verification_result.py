from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CheckStatus(str, Enum):
    PENDING = "Pending"
    RUNNING = "Running"
    COMPLETED = "Completed"
    SUSPICIOUS = "Suspicious"
    FAILED = "Failed"
    UNAVAILABLE = "Unavailable"


class RiskSeverity(str, Enum):
    NONE = "None"
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class VerificationCheckResult(BaseModel):
    check_id: str
    step_number: int
    check_name: str
    category: str
    status: CheckStatus = CheckStatus.PENDING
    extracted_value: Optional[str] = None
    verified_value: Optional[str] = None
    source: str = ""
    source_url: Optional[str] = None
    timestamp: Optional[datetime] = None
    explanation: str = ""
    risk_level: RiskSeverity = RiskSeverity.NONE
    evidence_reliability: str = "Medium"  # High, Medium, Low, N/A
    error_message: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class TrustedFinding(BaseModel):
    id: str
    title: str
    category: str
    extracted_information: str
    verified_external_information: str
    explanation: str
    source_name: str
    source_link: Optional[str] = None
    verification_time: datetime
    evidence_reliability: str
    score_percentage: Optional[float] = None


class SuspiciousFinding(BaseModel):
    id: str
    title: str
    category: str
    severity: RiskSeverity
    actual_extracted_value: str
    why_suspicious: str
    supporting_evidence: str
    potential_danger: str
    recommended_action: str
    source_name: Optional[str] = None
    source_link: Optional[str] = None
    score_percentage: Optional[float] = None


class UnverifiedFinding(BaseModel):
    id: str
    title: str
    category: str
    reason_code: str
    explanation: str
    source_attempted: str
    impact_on_score: str


class ScoringCategoryBreakdown(BaseModel):
    category: str
    key: str
    max_points: float
    earned_points: float
    available_points: float
    coverage_percentage: float
    status: str
    explanation: str


class AuthenticityReportSummary(BaseModel):
    scan_id: str
    document_name: str
    analysis_date: datetime
    authenticity_score: float
    authenticity_classification: str
    fraud_risk_score: float
    fraud_risk_classification: str
    evidence_coverage_percentage: float
    total_checks_performed: int
    trusted_findings_count: int
    suspicious_findings_count: int
    unverified_findings_count: int
    scoring_formula_doc: str
    is_offer_letter: bool = True
    document_type_note: Optional[str] = None
    category_breakdown: List[ScoringCategoryBreakdown] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
