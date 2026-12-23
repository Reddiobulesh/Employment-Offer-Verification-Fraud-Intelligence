from __future__ import annotations

import logging
from typing import Any, Dict, List

from docx import Document

logger = logging.getLogger(__name__)


def extract_docx_content(file_path: str) -> Dict[str, Any]:
    """Extracts paragraphs, tables, headers, footers, and core properties from DOCX."""
    try:
        doc = Document(file_path)
        chunks: List[str] = []

        for section in doc.sections:
            for p in section.header.paragraphs:
                if p.text.strip():
                    chunks.append(p.text.strip())
            for p in section.footer.paragraphs:
                if p.text.strip():
                    chunks.append(p.text.strip())

        for p in doc.paragraphs:
            if p.text.strip():
                chunks.append(p.text.strip())

        for table in doc.tables:
            for row in table.rows:
                row_vals = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_vals:
                    chunks.append(" | ".join(row_vals))

        props = doc.core_properties
        metadata = {
            "author": props.author or "",
            "last_modified_by": props.last_modified_by or "",
            "created": props.created.isoformat() if props.created else "",
            "modified": props.modified.isoformat() if props.modified else "",
            "title": props.title or "",
            "subject": props.subject or "",
        }

        text = "\n".join(chunks).strip()
        return {
            "text": text,
            "links": [],
            "fonts": [],
            "page_count": max(1, len(text) // 2500 + 1),
            "image_count": len(doc.inline_shapes),
            "metadata": metadata,
            "extraction_method": "python-docx",
            "ocr_used": False,
            "error": None if text else "DOCX document contains no readable text.",
        }
    except Exception as exc:
        logger.exception("DOCX extraction failed")
        return {
            "text": "",
            "links": [],
            "fonts": [],
            "page_count": 0,
            "image_count": 0,
            "metadata": {},
            "extraction_method": "failed",
            "ocr_used": False,
            "error": str(exc),
        }
