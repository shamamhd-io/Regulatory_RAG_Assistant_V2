from pathlib import Path
import logging

import pymupdf
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def parse_pdf(file_path: Path) -> str:
    """Extract text from every page of a PDF."""
    pages = []

    with pymupdf.open(file_path) as document:
        for page_number, page in enumerate(document, start=1):
            text = page.get_text("text").strip()

            if text:
                pages.append(f"[Page {page_number}]\n{text}")

    return "\n\n".join(pages).strip()


def parse_html(file_path: Path) -> str:
    """Extract readable text from an HTML document."""
    html = file_path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")

    for element in soup(["script", "style", "nav", "footer", "header"]):
        element.decompose()

    return soup.get_text(separator="\n", strip=True)


def parse_document(file_path: Path) -> str:
    """Extract text based on the downloaded file type."""
    suffix = file_path.suffix.lower()

    if suffix == ".pdf":
        extracted_text = parse_pdf(file_path)
    elif suffix in {".html", ".htm"}:
        extracted_text = parse_html(file_path)
    else:
        raise ValueError(f"Unsupported document format: {suffix}")

    if not extracted_text:
        logger.warning("No extractable text found in %s", file_path.name)
        return ""

    text_path = file_path.with_suffix(".txt")
    text_path.write_text(extracted_text, encoding="utf-8")

    logger.info("Extracted text from %s", file_path.name)
    return extracted_text
