from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from app.models.offer_letter import ExtractedOfferDetails
from app.models.verification_result import CheckStatus, RiskSeverity, VerificationCheckResult

logger = logging.getLogger(__name__)

FRAUD_RULES: List[Dict[str, Any]] = [
    {
        "id": "registration_or_security_fee",
        "title": "Advance Payment / Registration / Security Deposit Request",
        "severity": RiskSeverity.CRITICAL,
        "pattern": re.compile(
            r"(?i)\b(registration\s+fee|security\s+deposit|refundable\s+deposit|refundable\s+fee|processing\s+fee|documentation\s+charge|interview\s+fee|placement\s+fee|training\s+fee|joining\s+fee|onboarding\s+fee|verification\s+fee|offer\s+letter\s+fee|caution\s+deposit|laptop\s+deposit|verification\s+charge|pay\s+before\s+joining|fee\s+of\s+(?:rs\.?|inr|₹|\$)|charge\s+of\s+(?:rs\.?|inr|₹|\$))\b"
        ),
        "why": "Legitimate employers do not charge candidates upfront registration, interview, training, or security deposit fees as a condition of an offer.",
        "danger": "Direct financial loss to advance-fee employment scams.",
        "action": "Do not pay any money. Verify directly via the company's official corporate domain or HR helpline.",
    },
    {
        "id": "upi_or_personal_bank",
        "title": "Personal UPI / Direct Bank Transfer Solicitation",
        "severity": RiskSeverity.CRITICAL,
        "pattern": re.compile(
            r"(?i)(?:@[a-z]*upi|@okaxis|@okicici|@ybl|@paytm|gpay|phonepe|paytm\s+number|upi\s+id|transfer\s+to\s+account|neft|imps\s+charges)"
        ),
        "why": "Requests for UPI or personal bank transfers inside an employment offer letter are a major hallmark of recruitment fraud.",
        "danger": "Irreversible monetary loss and potential bank account targeting.",
        "action": "Stop all financial transactions immediately and report the sender.",
    },
    {
        "id": "credential_or_otp_harvest",
        "title": "Sensitive Credential / OTP / PIN Request",
        "severity": RiskSeverity.CRITICAL,
        "pattern": re.compile(
            r"(?i)\b(share\s+(?:your\s+)?otp|one[\s-]time\s+password|atm\s+pin|upi\s+pin|netbanking\s+password|cvv|bank\s+login|aadhaar\s+otp)\b"
        ),
        "why": "Employers never require OTPs, banking PINs, or account passwords in an offer letter.",
        "danger": "Identity theft and unauthorized banking access.",
        "action": "Never share OTPs, PINs, or passwords with any recruiter.",
    },
    {
        "id": "no_interview_guarantee",
        "title": "Guaranteed Job / No-Interview Selection Claim",
        "severity": RiskSeverity.HIGH,
        "pattern": re.compile(
            r"(?i)\b(no\s+interview\s+required|direct\s+joining\s+without\s+interview|100%\s+job\s+guarantee|guaranteed\s+placement|selected\s+without\s+assessment)\b"
        ),
        "why": "Genuine corporate hiring requires interviews or verified assessments; 'no interview required' promises are typical of mass scam templates.",
        "danger": "Phishing or advance-fee follow-up demands.",
        "action": "Confirm your interview history and requisition ID on the company's official portal.",
    },
    {
        "id": "artificial_urgency",
        "title": "High-Pressure Payment or Acceptance Urgency",
        "severity": RiskSeverity.MEDIUM,
        "pattern": re.compile(
            r"(?i)\b(within\s+(?:2|3|4|6|12|24)\s+hours\s+(?:or|otherwise)\s+(?:offer|seat)\s+(?:will\s+be\s+)?cancel|last\s+chance\s+to\s+pay|immediate\s+payment\s+required|offer\s+expires\s+today\s+unless\s+paid)\b"
        ),
        "why": "Scammers apply extreme time pressure alongside payment or document demands to stop candidates from verifying facts.",
        "danger": "Coerced payment or premature sharing of sensitive personal documents.",
        "action": "Take time to independently verify the company and HR contact before responding.",
    },
    {
        "id": "whatsapp_only_recruiting",
        "title": "Informal Messaging-Only Onboarding Channel",
        "severity": RiskSeverity.LOW,
        "pattern": re.compile(
            r"(?i)\b(whatsapp\s+only|contact\s+on\s+telegram|telegram\s+hr|message\s+on\s+whatsapp\s+for\s+payment|telegram\s+channel\s+for\s+joining)\b"
        ),
        "why": "Official onboarding and fee/document collection conducted exclusively via WhatsApp or Telegram is irregular for established employers.",
        "danger": "Impersonation by unverified third parties.",
        "action": "Request official communication from a verified corporate email address.",
    },
    {
        "id": "equipment_or_id_card_fee",
        "title": "Laptop / Kit / ID Card / Uniform Payment Demand",
        "severity": RiskSeverity.CRITICAL,
        "pattern": re.compile(
            r"(?i)\b(laptop\s+(?:charges?|fee|cost)|welcome\s+kit\s+(?:fee|charges?)|id\s+card\s+(?:fee|charges?)|uniform\s+(?:fee|charges?)|pay\s+for\s+(?:laptop|equipment|training\s+kit))\b"
        ),
        "why": "Genuine companies supply work equipment and ID badges without asking candidates to pay upfront.",
        "danger": "Advance-fee equipment scam targeting job seekers.",
        "action": "Refuse any payment request for laptops, onboarding kits, or ID cards.",
    },
    {
        "id": "fake_data_entry_task_bait",
        "title": "Data-Entry / Task-Completion Bait Pattern",
        "severity": RiskSeverity.HIGH,
        "pattern": re.compile(
            r"(?i)\b(weekly\s+payout\s+for\s+(?:typing|copy\s+paste|form\s+filling)|earn\s+(?:rs\.?|inr|₹)?\s*[0-9,]+\s+(?:daily|per\s+day)\s+from\s+home|prepaid\s+task\s+commission)\b"
        ),
        "why": "Guaranteed daily-payout typing or prepaid task offers are widely associated with online task-scam fraud rings.",
        "danger": "Escalating deposit traps and loss of personal bank details.",
        "action": "Do not join prepaid task or typing-fee schemes.",
    },
]

# Curated training corpus for ML fraud-language probability estimation (legitimate vs fraudulent phrases)
_TRAINING_SAMPLES: List[Tuple[str, int]] = [
    ("We are pleased to offer you the position of Software Engineer with annual CTC 1200000 subject to background verification", 0),
    ("Your employment will be governed by company policies probation period of six months and notice period of sixty days", 0),
    ("Please report to our Bengaluru office with original academic certificates and PAN card on your date of joining", 0),
    ("Compensation includes basic salary HRA and performance bonus payable monthly through corporate payroll", 0),
    ("Kindly sign and return a scanned copy of this offer letter to our official HR email within seven days", 0),
    ("No interview required direct selection pay registration fee of 2500 via UPI before joining", 1),
    ("Security deposit of Rs 5000 refundable after training must be paid within 2 hours or offer cancelled", 1),
    ("Send your OTP and bank login details for salary account activation and placement fee processing", 1),
    ("100 percent guaranteed job pay laptop deposit and documentation charge to personal Paytm number", 1),
    ("Contact Telegram HR immediately and transfer interview fee via NEFT to confirm your appointment letter", 1),
]


@lru_cache(maxsize=1)
def _get_fraud_nlp_model() -> Tuple[TfidfVectorizer, LogisticRegression]:
    texts = [t for t, _ in _TRAINING_SAMPLES]
    labels = [y for _, y in _TRAINING_SAMPLES]
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
    X = vec.fit_transform(texts)
    clf = LogisticRegression(C=2.0, max_iter=500)
    clf.fit(X, labels)
    return vec, clf


def score_fraud_language_ml(text: str) -> float:
    if not text or len(text.strip()) < 20:
        return 0.0
    vec, clf = _get_fraud_nlp_model()
    prob = float(clf.predict_proba(vec.transform([text]))[0][1])
    return round(prob, 4)


async def verify_known_fraud_indicators(
    details: ExtractedOfferDetails, raw_text: str
) -> VerificationCheckResult:
    now = datetime.now(timezone.utc)
    text = raw_text or ""

    if not text.strip():
        return VerificationCheckResult(
            check_id="fraud_indicators",
            step_number=17,
            check_name="Checking known fraud indicators",
            category="fraud_indicators",
            status=CheckStatus.UNAVAILABLE,
            extracted_value="No text available",
            source="Rule-Based & NLP Fraud Engine",
            timestamp=now,
            explanation="Document text could not be extracted, so fraud keyword and NLP analysis could not run.",
            risk_level=RiskSeverity.NONE,
            evidence_reliability="N/A",
        )

    matched_rules: List[Dict[str, Any]] = []
    highest_severity = RiskSeverity.NONE
    severity_rank = {
        RiskSeverity.NONE: 0,
        RiskSeverity.LOW: 1,
        RiskSeverity.MEDIUM: 2,
        RiskSeverity.HIGH: 3,
        RiskSeverity.CRITICAL: 4,
    }

    for rule in FRAUD_RULES:
        m = rule["pattern"].search(text)
        if m:
            snippet = text[max(0, m.start() - 35):min(len(text), m.end() + 45)].replace("\n", " ").strip()
            matched_rules.append({
                "id": rule["id"],
                "title": rule["title"],
                "severity": rule["severity"].value,
                "matched_phrase": m.group(0),
                "context_snippet": snippet,
                "why": rule["why"],
                "danger": rule["danger"],
                "action": rule["action"],
            })
            if severity_rank[rule["severity"]] > severity_rank[highest_severity]:
                highest_severity = rule["severity"]

    ml_fraud_prob = score_fraud_language_ml(text)

    if matched_rules:
        status = CheckStatus.SUSPICIOUS
        explanation = (
            f"Detected {len(matched_rules)} high-signal fraud indicator(s): "
            + "; ".join(r["title"] for r in matched_rules)
            + f". NLP fraud-language probability: {ml_fraud_prob * 100:.1f}%."
        )
    elif ml_fraud_prob >= 0.72:
        status = CheckStatus.SUSPICIOUS
        highest_severity = RiskSeverity.MEDIUM
        explanation = (
            f"No explicit fee/OTP rule matched, but NLP classifier flagged elevated fraud-style phrasing ({ml_fraud_prob * 100:.1f}%)."
        )
    else:
        status = CheckStatus.COMPLETED
        explanation = (
            f"No advance-fee, UPI payment, OTP/credential request, or coercion patterns detected. "
            f"NLP fraud-language probability: {ml_fraud_prob * 100:.1f}%."
        )

    return VerificationCheckResult(
        check_id="fraud_indicators",
        step_number=17,
        check_name="Checking known fraud indicators",
        category="fraud_indicators",
        status=status,
        extracted_value=f"{len(matched_rules)} pattern match(es) | NLP score: {ml_fraud_prob * 100:.1f}%",
        verified_value="Fraud patterns detected" if matched_rules else "Clean against known scam rules",
        source="Rule-Based NLP & Scikit-Learn Classifier",
        timestamp=now,
        explanation=explanation,
        risk_level=highest_severity,
        evidence_reliability="High" if matched_rules else "Medium",
        details={
            "matched_rules": matched_rules,
            "ml_fraud_probability": ml_fraud_prob,
        },
    )
