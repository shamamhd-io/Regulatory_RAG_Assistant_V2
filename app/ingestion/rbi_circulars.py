from pathlib import Path
from urllib.parse import urljoin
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

INDEX = "https://www.rbi.org.in/Scripts/BS_CircularIndexDisplay.aspx"
TARGET = 40

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def extract_records(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    records = []
    seen = set()

    for anchor in soup.select(
        'a[href*="BS_CircularIndexDisplay.aspx?Id="], '
        'a[href*="BS_CircularIndexDisplay.aspx?id="]'
    ):
        url = urljoin(page_url, anchor["href"])
        match = re.search(r"[?&]Id=(\d+)", url, re.I)

        if not match or match.group(1) in seen:
            continue

        row = anchor.find_parent("tr")
        cells = row.find_all(["td", "th"]) if row else []

        circular_number = (
            cells[0].get_text(" ", strip=True) if cells else ""
        )
        date = (
            cells[1].get_text(" ", strip=True) if len(cells) >= 2 else ""
        )
        title = (
            cells[3].get_text(" ", strip=True) if len(cells) >= 4 else ""
        )
        title = title or anchor.get_text(" ", strip=True) or circular_number

        if title:
            records.append((title, circular_number, date, url))
            seen.add(match.group(1))

    return records


def get_records(session):
    logging.info("Reading RBI December archive...")

    response = session.get(INDEX, timeout=(5, 20))
    response.raise_for_status()

    records = extract_records(response.content, response.url)
    logging.info("December archive records: %d", len(records))

    # Submit the official RBI archive form for November 2026.
    soup = BeautifulSoup(response.content, "html.parser")
    form = soup.find("form")

    if not form:
        raise RuntimeError("RBI archive form was not found.")

    data = {}
    for field in form.select("input[name]"):
        data[field["name"]] = field.get("value", "")

    data["hdnYear"] = "2026"
    data["hdnMonth"] = "11"

    archive_url = urljoin(response.url, form.get("action", ""))

    logging.info("Submitting RBI archive request for November 2026...")

    previous = session.post(
        archive_url,
        data=data,
        timeout=(5, 20)
    )
    previous.raise_for_status()

    november_records = extract_records(previous.content, previous.url)
    logging.info("November archive records: %d", len(november_records))

    # Deduplicate using RBI's official circular ID.
    seen_ids = {
        re.search(r"[?&]Id=(\d+)", record[3], re.I).group(1)
        for record in records
    }

    for record in november_records:
        match = re.search(r"[?&]Id=(\d+)", record[3], re.I)
        if match and match.group(1) not in seen_ids:
            records.append(record)
            seen_ids.add(match.group(1))

    logging.info("Total unique RBI circulars discovered: %d", len(records))
    return records


def main():
    RAW.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        "Referer": INDEX,
    })

    records = get_records(session)
    saved = 0
    processed = 0

    for title, circular_number, date, url in records:
        if saved >= TARGET:
            break

        digest = hashlib.sha256(url.encode()).hexdigest()[:16]
        doc_id = f"RBI_CIRC_{digest}"

        pdf_path = RAW / f"{doc_id}.pdf"
        html_path = RAW / f"{doc_id}.html"
        text_path = RAW / f"{doc_id}.txt"

        # Reuse previously extracted documents.
        if text_path.exists():
            existing_text = text_path.read_text(
                encoding="utf-8", errors="replace"
            )
            if len(existing_text.strip()) >= 1000:
                saved += 1
                continue

        processed += 1

        try:
            logging.info("Processing %d: %s", processed, title)

            page = session.get(url, timeout=(5, 20))
            page.raise_for_status()

            source_path = html_path
            detail = BeautifulSoup(page.content, "html.parser")
            pdf_url = None

            for anchor in detail.select("a[href]"):
                target = urljoin(page.url, anchor["href"])
                if ".pdf" in target.lower():
                    pdf_url = target
                    break

            if pdf_url:
                try:
                    download = session.get(pdf_url, timeout=(5, 25))
                    download.raise_for_status()

                    if download.content.startswith(b"%PDF-"):
                        pdf_path.write_bytes(download.content)
                        source_path = pdf_path
                    else:
                        logging.info("PDF unavailable; using official HTML.")
                except requests.RequestException:
                    logging.info("PDF unavailable; using official HTML.")

            if source_path == html_path:
                html_path.write_bytes(page.content)

            extracted = parse_document(source_path)

            status = (
                "complete"
                if extracted and len(extracted.strip()) >= 1000
                else "incomplete"
            )

            with sqlite3.connect(DATABASE_PATH) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO downloaded_documents (
                        document_id, authority, title, circular_number,
                        publication_date, document_type, regulatory_status,
                        source_url, local_file_path, extracted_text_path,
                        extraction_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    doc_id,
                    "RBI",
                    title,
                    circular_number or None,
                    date or None,
                    "circular",
                    "Unverified",
                    url,
                    str(source_path.relative_to(BASE)),
                    str(text_path.relative_to(BASE)),
                    status,
                ))

            if status == "complete":
                saved += 1
                logging.info("Successfully extracted: %d/%d", saved, TARGET)
            else:
                logging.warning("Incomplete extraction: %s", title)

            time.sleep(0.3)

        except Exception as exc:
            logging.warning("Skipped %s: %s", title, exc)

    logging.info("RBI circular extraction: %d/%d", saved, TARGET)


if __name__ == "__main__":
    main()
