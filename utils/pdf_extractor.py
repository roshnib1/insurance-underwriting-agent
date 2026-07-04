import io

def extract_text_from_pdf(file_bytes: bytes) -> str:
    """
    Extract text from PDF using:
    1. pdfplumber (primary)
    2. pypdf (fallback)
    """

    text = ""

    # -----------------------
    # 1. pdfplumber
    # -----------------------
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            pages = []
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    pages.append(page_text)

            text = "\n".join(pages).strip()

    except Exception:
        text = ""

    # -----------------------
    # 2. fallback pypdf
    # -----------------------
    if not text:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(file_bytes))
            pages = []

            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    pages.append(page_text)

            text = "\n".join(pages).strip()

        except Exception:
            text = ""

    return text