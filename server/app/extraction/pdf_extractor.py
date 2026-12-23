from __future__ import annotations

import logging
from typing import Any, Dict, List

import fitz  # PyMuPDF
import pdfplumber

from app.extraction.image_ocr import extract_text_from_image_bytes

logger = logging.getLogger(__name__)


def extract_pdf_content(file_path: str) -> Dict[str, Any]:
    """Extracts text, links, metadata, font stats, and runs OCR fallback for scanned PDFs."""
    text_chunks: List[str] = []
    links: List[str] = []
    fonts_used: set[str] = set()
    page_count = 0
    image_count = 0
    metadata: Dict[str, Any] = {}
    extraction_method = "pymupdf"
    ocr_used = False
    ocr_error = None

    try:
        doc = fitz.open(file_path)
        page_count = len(doc)
        raw_meta = doc.metadata or {}
        metadata = {
            "title": raw_meta.get("title") or "",
            "author": raw_meta.get("author") or "",
            "subject": raw_meta.get("subject") or "",
            "creator": raw_meta.get("creator") or "",
            "producer": raw_meta.get("producer") or "",
            "creation_date": raw_meta.get("creationDate") or "",
            "mod_date": raw_meta.get("modDate") or "",
            "encryption": doc.is_encrypted,
        }

        page_texts: List[str] = []
        page_image_counts: List[int] = []
        for page in doc:
            page_text = page.get_text("text") or ""
            page_texts.append(page_text)
            if page_text.strip():
                text_chunks.append(page_text)
            for link in page.get_links():
                uri = link.get("uri")
                if uri:
                    links.append(uri)
            imgs = page.get_images(full=True)
            page_image_counts.append(len(imgs))
            image_count += len(imgs)
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        font_name = span.get("font")
                        if font_name:
                            fonts_used.add(font_name)

        combined_text = "\n".join(text_chunks).strip()

        # Secondary pass with pdfplumber for structured tables if text is sparse
        if len(combined_text) < 220:
            try:
                plumber_chunks: List[str] = []
                with pdfplumber.open(file_path) as pdf:
                    for p in pdf.pages:
                        t = p.extract_text() or ""
                        if t.strip():
                            plumber_chunks.append(t)
                        for table in p.extract_tables() or []:
                            for row in table:
                                cells = [str(c).strip() for c in row if c]
                                if cells:
                                    plumber_chunks.append(" | ".join(cells))
                plumber_text = "\n".join(plumber_chunks).strip()
                if len(plumber_text) > len(combined_text):
                    combined_text = plumber_text
                    extraction_method = "pdfplumber"
            except Exception as exc:
                logger.warning("pdfplumber fallback error: %s", exc)

        # Per-page OCR fallback for scanned/image-only/vector-outlined/hybrid PDFs
        pages_needing_ocr = [
            idx
            for idx in range(min(page_count, 8))
            if len((page_texts[idx] or "").strip()) < 220
            or (page_image_counts[idx] > 0 and len((page_texts[idx] or "").strip()) < 450)
        ]
        if pages_needing_ocr:
            merged_pages: List[str] = []
            ocr_ran_cleanly = False
            ocr_used = True
            for idx in range(min(page_count, 8)):
                raw_p = (page_texts[idx] or "").strip()
                if idx in pages_needing_ocr:
                    pix = doc[idx].get_pixmap(dpi=220)
                    img_bytes = pix.tobytes("png")
                    ocr_res = extract_text_from_image_bytes(img_bytes)
                    ocr_txt = (ocr_res.get("text") or "").strip()
                    if ocr_res.get("error") and not ocr_error:
                        ocr_error = ocr_res["error"]
                    if ocr_txt:
                        ocr_ran_cleanly = True
                        if raw_p and len(ocr_txt) > len(raw_p):
                            # Preserve short overlaid text lines (e.g. dates/CTC/names) if missed by OCR
                            extra_lines = [
                                ln.strip()
                                for ln in raw_p.splitlines()
                                if ln.strip() and ln.strip().lower() not in ocr_txt.lower()
                            ]
                            merged_pages.append(
                                f"{ocr_txt}\n" + "\n".join(extra_lines) if extra_lines else ocr_txt
                            )
                        elif len(ocr_txt) >= len(raw_p):
                            merged_pages.append(ocr_txt)
                        else:
                            merged_pages.append(raw_p)
                    elif raw_p:
                        merged_pages.append(raw_p)
                elif raw_p:
                    merged_pages.append(raw_p)

            merged_combined = "\n\n".join(p for p in merged_pages if p).strip()
            if ocr_ran_cleanly and len(merged_combined) > len(combined_text):
                combined_text = merged_combined
                extraction_method = "pdf_ocr"

        doc.close()
    except Exception as exc:
        logger.exception("PDF extraction failed")
        return {
            "text": "",
            "links": [],
            "fonts": [],
            "page_count": 0,
            "image_count": 0,
            "metadata": {},
            "extraction_method": "failed",
            "ocr_used": ocr_used,
            "error": str(exc),
        }

    return {
        "text": combined_text,
        "links": sorted(set(links)),
        "fonts": sorted(fonts_used),
        "page_count": page_count,
        "image_count": image_count,
        "metadata": metadata,
        "extraction_method": extraction_method,
        "ocr_used": ocr_used,
        "error": ocr_error if not combined_text else None,
    }
