from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _safe_text(val: Any) -> str:
    if val is None or val == "":
        return "Not found / Unavailable"
    s = str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s


def generate_pdf_report_bytes(
    summary: Dict[str, Any],
    extracted: Dict[str, Any],
    checks: List[Dict[str, Any]],
    findings: Dict[str, List[Dict[str, Any]]],
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"VeritasOffer Report - {summary.get('scan_id', '')}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleHeader",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#0B1324"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "SubHeader",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#1E293B"),
    )

    story: List[Any] = []
    story.append(Paragraph("VeritasOffer — Employment Offer Verification Report", title_style))
    story.append(
        Paragraph(
            f"Report Reference ID: <b>{_safe_text(summary.get('scan_id'))}</b> | "
            f"Document: <b>{_safe_text(summary.get('document_name'))}</b> | "
            f"Analyzed: {_safe_text(summary.get('analysis_date'))}",
            subtitle_style,
        )
    )

    # Executive Score Table
    score_data = [
        ["Authenticity Score", "Classification", "Fraud Risk Score", "Risk Level", "Evidence Coverage"],
        [
            f"{summary.get('authenticity_score', 0)}%",
            _safe_text(summary.get("authenticity_classification")),
            f"{summary.get('fraud_risk_score', 0)}%",
            _safe_text(summary.get("fraud_risk_classification")),
            f"{summary.get('evidence_coverage_percentage', 0)}%",
        ],
    ]
    score_table = Table(score_data, colWidths=[32 * mm, 44 * mm, 30 * mm, 36 * mm, 34 * mm])
    score_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1324")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(score_table)
    story.append(Spacer(1, 8))

    # Extracted Offer Details
    story.append(Paragraph("1. Extracted Offer Letter Information", h2_style))
    fields = [
        ("Candidate Name", extracted.get("candidate_name")),
        ("Company Legal Name", extracted.get("company_legal_name")),
        ("CIN / GSTIN", f"{extracted.get('cin') or 'Not found'} / {extracted.get('gstin') or 'Not found'}"),
        ("Official Website", extracted.get("official_website")),
        ("HR Email", extracted.get("hr_email")),
        ("Recruiter / Signatory", f"{extracted.get('recruiter_name') or 'Not found'} / {extracted.get('signatory_name') or 'Not found'}"),
        ("Job Designation / ID", f"{extracted.get('job_designation') or 'Not found'} ({extracted.get('job_id') or 'No ID'})"),
        ("Work Location", extracted.get("work_location")),
        ("Annual Package / Monthly", f"{extracted.get('annual_package') or 'Not found'} / {extracted.get('monthly_salary') or 'Not found'}"),
        ("Offer Date / Joining Date", f"{extracted.get('offer_date') or 'Not found'} / {extracted.get('joining_date') or 'Not found'}"),
    ]
    ext_rows = [["Field", "Extracted Value"]] + [[k, _safe_text(v)] for k, v in fields]
    ext_table = Table(ext_rows, colWidths=[52 * mm, 124 * mm])
    ext_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(ext_table)

    # Trusted Findings
    story.append(Paragraph(f"2. What Can Be Trusted ({len(findings.get('trusted', []))})", h2_style))
    if findings.get("trusted"):
        for item in findings["trusted"]:
            story.append(
                Paragraph(
                    f"<b>[VERIFIED] {_safe_text(item.get('title'))}</b> — {_safe_text(item.get('explanation'))} "
                    f"<i>(Source: {_safe_text(item.get('source_name'))})</i>",
                    body_style,
                )
            )
            story.append(Spacer(1, 3))
    else:
        story.append(Paragraph("No high-confidence external verifications succeeded for this document.", body_style))

    # Suspicious Findings
    story.append(Paragraph(f"3. Suspicious Things Detected ({len(findings.get('suspicious', []))})", h2_style))
    if findings.get("suspicious"):
        for item in findings["suspicious"]:
            story.append(
                Paragraph(
                    f"<b>[{_safe_text(item.get('severity')).upper()}] {_safe_text(item.get('title'))}</b><br/>"
                    f"Extracted: {_safe_text(item.get('actual_extracted_value'))}<br/>"
                    f"Reason: {_safe_text(item.get('why_suspicious'))}<br/>"
                    f"Action: {_safe_text(item.get('recommended_action'))}",
                    body_style,
                )
            )
            story.append(Spacer(1, 4))
    else:
        story.append(Paragraph("No suspicious patterns or cross-verification contradictions detected.", body_style))

    # Unverified Findings
    story.append(Paragraph(f"4. Unable to Verify ({len(findings.get('unverified', []))})", h2_style))
    if findings.get("unverified"):
        for item in findings["unverified"]:
            story.append(
                Paragraph(
                    f"<b>[UNVERIFIED] {_safe_text(item.get('title'))}</b> — {_safe_text(item.get('explanation'))}",
                    body_style,
                )
            )
            story.append(Spacer(1, 3))
    else:
        story.append(Paragraph("All attempted verification steps returned verifiable responses.", body_style))

    # Scoring Breakdown
    story.append(Paragraph("5. Authenticity Score Breakdown", h2_style))
    cat_rows = [["Category", "Earned / Max", "Available", "Status"]]
    for c in summary.get("category_breakdown", []):
        cat_rows.append([
            _safe_text(c.get("category")),
            f"{c.get('earned_points', 0)} / {c.get('max_points', 0)}",
            f"{c.get('available_points', 0)}",
            _safe_text(c.get("status")),
        ])
    cat_table = Table(cat_rows, colWidths=[68 * mm, 36 * mm, 34 * mm, 38 * mm])
    cat_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(cat_table)
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"<i>Formula: {_safe_text(summary.get('scoring_formula_doc'))}</i>", body_style))

    # Recommendations
    story.append(Paragraph("6. Candidate Recommendations", h2_style))
    for rec in summary.get("recommendations", []):
        story.append(Paragraph(f"• {_safe_text(rec)}", body_style))
        story.append(Spacer(1, 2))

    # Verification Sources & Timestamps
    story.append(Paragraph("7. Verification Checks & Source Log", h2_style))
    chk_rows = [["#", "Check", "Status", "Source", "Timestamp"]]
    for ch in checks:
        chk_rows.append([
            str(ch.get("step_number", "")),
            _safe_text(ch.get("check_name")),
            _safe_text(ch.get("status")),
            _safe_text(ch.get("source"))[:34],
            _safe_text(ch.get("timestamp"))[:19],
        ])
    chk_table = Table(chk_rows, colWidths=[10 * mm, 52 * mm, 24 * mm, 52 * mm, 38 * mm])
    chk_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1324")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ])
    )
    story.append(chk_table)

    doc.build(story)
    return buffer.getvalue()
