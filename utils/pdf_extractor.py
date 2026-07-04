"""
utils/pdf_extractor.py

Extracts plain text from a PDF byte string.
Tries pdfplumber first (better layout handling), falls back to pypdf.
"""

import io


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """
    Returns extracted plain text from a PDF.
    Returns an empty string if both extractors fail or the PDF is scanned.
    """
    text = ""

    # ── Primary: pdfplumber ───────────────────────────────────
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            pages = [p.extract_text() for p in pdf.pages if p.extract_text()]
        text = "\n".join(pages).strip()
    except Exception:
        text = ""

    # ── Fallback: pypdf ───────────────────────────────────────
    if not text:
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            pages  = [p.extract_text() for p in reader.pages if p.extract_text()]
            text   = "\n".join(pages).strip()
        except Exception:
            text = ""

    return text