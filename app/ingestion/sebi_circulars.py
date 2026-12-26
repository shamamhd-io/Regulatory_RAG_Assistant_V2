from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, unquote
from html import unescape
import hashlib
import logging
import re
import sqlite3
import time

import requests
from bs4 import BeautifulSoup

from app.config import DATABASE_PATH
from app.ingestion.parser import parse_document

BASE = Path(__file__).resolve().parents[2]
RAW = BASE / "data" / "raw"

INDEX = (
    "https://www.sebi.gov.in/sebiweb/home/"
    "HomeAction.do?doListing=yes&sid=1&smid=0&ssid=7"
)
AJAX = (
    "https://www.sebi.gov.in/sebiweb/ajax/home/"
    "getnewslistinfo.jsp"
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

PDF_PATTERN = re.compile(
    r"https?://www\.sebi\.gov\.in/sebi_data/attachdocs/[^\"'<>\s]+?\.pdf",
    re.I,
)


def extract_pdf_url(html, page_url):
    content = unescape(html.decode("utf-8", errors="ignore"))
    soup = BeautifulSoup(content, "html.parser")

    # Direct PDF URLs embedded in page source.
    match = PDF_PATTERN.search(content)
    if match:
        return unquote(match.group(0))

    # SEBI frequently embeds the PDF through an iframe or wrapper.
    for tag in soup.select("iframe[src], embed[src], a[href]"):
        value = tag.get("src") or tag.get("href")
        if not value:
            continue

        value = unquote(value)
        target = urljoin(page_url, value)

        match = PDF_PATTERN.search(target)
        if match:
            return unquote(match.group(0))

        parsed = urlparse(target)
        query = parse_qs(parsed.query)

        for key in ("file", "url", "pdf"):
            for candidate in query.get(key, []):
                candidate = unquote(candidate)
                match = PDF_PATTERN.search(candidate)
                if match:
                    return match.group(0)

    return None


def listing_records(html, base_url):
    soup = BeautifulSoup(html, "html.parser")
    records = []

    for row in soup.select("tr"):
        cells = row.find_all("td")
        if not cells:
            continue

        date = cells[0].get_text(" ", strip=True)

        for anchor in row.select("a[href]"):
            url = urljoin(base_url, anchor["href"])
            title = anchor.get_text(" ", strip=True)

            if "/legal/circulars/" not in url.lower():
                continue
            if title:
                records.append((title, date, url))

    return records


def get_records(session):
    response = session.get(INDEX, timeout=(5, 20))
    response.raise_for_status()

    records = listing_records(response.content, response.url)
    logging.info("Initial SEBI listing records: %d", len(records))

    # SEBI uses AJAX for subsequent listing pages.
    payload = {
        "nextValue": "1",
        "next": "n",
        "search": "",
        "fromDate": "",
        "toDate": "",
        "fromYear": "",
        "toYear": "",
        "deptId": "-1",
        "sid": "1",
        "ssid": "7",
        "smid": "0",
        "ssidhidden": "7",
        "intmid": "-1",
        "sText": "Legal",
        "ssText": "Circulars",
        "smText": "",
        "doDirect": "1",
    }

    seen = {record[2] for record in records}

    for page_no in range(1, 5):
        payload["doDirect"] = str(page_no)

        result = session.post(
            AJAX,
            data=payload,
            headers={"Referer": INDEX},
            timeout=(5, 20),
        )
        result.raise_for_status()

        page_records = listing_records(result.content, INDEX)
        new_count = 0

        for record in page_records:
            if record[2] not in seen:
                records.append(record)
                seen.add(record[2])
                new_count += 1

        logging.info(
            "SEBI AJAX page %d: %d new circulars",
            page_no,
            new_count,
        )

        if new_count == 0:
            break

        if len(records) >= 30:
            break

        time.sleep(0.4)

    return records


def main():
    RAW.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    })

    records = get_records(session)
    logging.info("Unique SEBI circular pages found: %d", len(records))

    saved = 0
    processed = 0

    for title, date, page_url in records:
        if saved >= 30:
            break

        digest = hashlib.sha256(page_url.encode()).hexdigest()[:16]
        doc_id = f"SEBI_CIRC_{digest}"
        pdf_path = RAW / f"{doc_id}.pdf"
        text_path = RAW / f"{doc_id}.txt"

        # Preserve already extracted documents from the successful run.
        if pdf_path.exists() and text_path.exists():
            existing_text = text_path.read_text(
                encoding="utf-8", errors="replace"
            )
            if len(existing_text.strip()) >= 1000:
                saved += 1
                continue

        processed += 1

        try:
            logging.info("Processing %d: %s", processed, title)

            page = session.get(page_url, timeout=(5, 20))
            page.raise_for_status()

            pdf_url = extract_pdf_url(page.content, page.url)

            if not pdf_url:
                logging.warning("PDF attachment not found: %s", title)
                continue

            download = session.get(pdf_url, timeout=(5, 30))
            download.raise_for_status()

            if not download.content.startswith(b"%PDF-"):
                logging.warning("Invalid PDF response: %s", title)
                continue

            pdf_path.write_bytes(download.content)
            extracted = parse_document(pdf_path)

            status = (
                "complete"
                if extracted and len(extracted.strip()) >= 1000
                else "incomplete"
            )

            with sqlite3.connect(DATABASE_PATH) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO downloaded_documents (
                        document_id, authority, title, publication_date,
                        document_type, regulatory_status, source_url,
                        local_file_path, extracted_text_path,
                        extraction_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    doc_id,
                    "SEBI",
                    title,
                    date,
                    "circular",
                    "Unverified",
                    page_url,
                    str(pdf_path.relative_to(BASE)),
                    str(text_path.relative_to(BASE)),
                    status,
                ))

            if status == "complete":
                saved += 1
                logging.info("Successfully extracted: %d/30", saved)
            else:
                logging.warning("Incomplete extraction: %s", title)

            time.sleep(0.3)

        except Exception as exc:
            logging.warning("Skipped %s: %s", title, exc)

    logging.info("SEBI circular extraction: %d/30", saved)


if __name__ == "__main__":
    main()
