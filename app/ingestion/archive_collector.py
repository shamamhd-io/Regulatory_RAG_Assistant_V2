from urllib.parse import urljoin, urlparse
from pathlib import Path
import hashlib
import logging
import re
import sqlite3
import time

import requests
from bs4 import BeautifulSoup

from app.config import DATABASE_PATH
from app.ingestion.parser import parse_document

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

SOURCES = [
    ("RBI", "master_direction",
     "https://www.rbi.org.in/Scripts/BS_ViewMasterDirections.aspx", 20),
    ("RBI", "circular",
     "https://www.rbi.org.in/Scripts/BS_CircularIndexDisplay.aspx", 40),
    ("SEBI", "circular",
     "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&smid=0&ssid=7", 30),
]

HEADERS = {"User-Agent": "Mozilla/5.0 RegulatoryResearchBot/1.0"}
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def get_page(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.url, BeautifulSoup(response.content, "html.parser")


def find_pdf(page_url, soup):
    for a in soup.select("a[href]"):
        href = a["href"].strip()
        target = urljoin(page_url, href)
        path = urlparse(target).path.lower()
        if path.endswith(".pdf") or "attachdocs" in path:
            return target
    return None


def collect_links(authority, doc_type, start_url, limit):
    found = []
    visited = set()
    queue = [start_url]

    while queue and len(found) < limit:
        page_url = queue.pop(0)
        if page_url in visited:
            continue
        visited.add(page_url)

        try:
            final_url, soup = get_page(page_url)
        except requests.RequestException as exc:
            logging.warning("Listing unavailable: %s (%s)", page_url, exc)
            continue

        for a in soup.select("a[href]"):
            href = a.get("href", "").strip()
            title = a.get_text(" ", strip=True)
            target = urljoin(final_url, href)

            if not title or not target.startswith("https://"):
                continue

            host = urlparse(target).netloc.lower()
            if authority.lower() not in host:
                continue

            if target.lower().endswith(".pdf"):
                candidate = (title, target, None)
                if target not in {x[1] for x in found}:
                    found.append(candidate)
            elif target != final_url and target not in visited:
                if authority == "SEBI" and (
                    "/legal/circulars/" in target or "HomeAction.do" in target
                ):
                    try:
                        detail_url, detail_soup = get_page(target)
                        pdf_url = find_pdf(detail_url, detail_soup)
                        if pdf_url and pdf_url not in {x[1] for x in found}:
                            found.append((title, pdf_url, target))
                    except requests.RequestException:
                        pass

            if len(found) >= limit:
                break

        # Follow archive pagination links where available.
        for a in soup.select("a[href]"):
            label = a.get_text(" ", strip=True).lower()
            target = urljoin(final_url, a["href"])
            if label in {"next", "»", "›", "2", "3", "4", "5"}:
                if target not in visited and target not in queue:
                    queue.append(target)

        time.sleep(0.3)

    return found[:limit]


def save_document(authority, doc_type, title, pdf_url, page_url=None):
    try:
        response = requests.get(pdf_url, headers=HEADERS, timeout=45)
        response.raise_for_status()

        if not response.content.startswith(b"%PDF-"):
            logging.warning("Not a PDF; skipped: %s", pdf_url)
            return False

        digest = hashlib.sha256(pdf_url.encode()).hexdigest()[:16]
        pdf_path = RAW_DIR / f"{authority}_{digest}.pdf"
        pdf_path.write_bytes(response.content)

        text = parse_document(pdf_path)
        text_path = pdf_path.with_suffix(".txt")

        if not text or len(text.strip()) < 1000:
            logging.warning("Insufficient extracted text: %s", title)
            extraction_status = "incomplete"
        else:
            extraction_status = "complete"

        document_id = f"{authority}_{digest}"

        with sqlite3.connect(DATABASE_PATH) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO downloaded_documents (
                    document_id, authority, title, circular_number,
                    publication_date, document_type, regulatory_status,
                    source_url, effective_date, supersedes,
                    local_file_path, extracted_text_path, extraction_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                document_id, authority, title, None, None, doc_type,
                "Unverified", page_url or pdf_url, None, None,
                str(pdf_path.relative_to(BASE_DIR)),
                str(text_path.relative_to(BASE_DIR)),
                extraction_status,
            ))

        logging.info("Saved: %s", pdf_path.name)
        return True

    except Exception as exc:
        logging.warning("Document failed: %s (%s)", title, exc)
        return False


def main():
    total = 0

    for authority, doc_type, url, target in SOURCES:
        logging.info("Collecting %d %s %s documents",
                     target, authority, doc_type)

        links = collect_links(authority, doc_type, url, target)
        logging.info("Found %d PDF candidates", len(links))

        saved = 0
        for title, pdf_url, page_url in links:
            if save_document(authority, doc_type, title, pdf_url, page_url):
                saved += 1

        total += saved
        logging.info("%s %s: %d/%d downloaded",
                     authority, doc_type, saved, target)

    logging.info("Archive collection finished: %d PDFs saved", total)


if __name__ == "__main__":
    main()
