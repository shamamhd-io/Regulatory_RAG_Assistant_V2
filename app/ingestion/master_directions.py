
from pathlib import Path
from urllib.parse import urljoin, urlparse
import logging
import re
import sqlite3
import requests

from bs4 import BeautifulSoup

from app.config import DATABASE_PATH
from app.ingestion.parser import parse_document

BASE = Path(__file__).resolve().parents[2]
RAW = BASE / "data" / "raw"

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)

HEADERS = {"User-Agent": "Mozilla/5.0"}

DETAIL_PATTERN = re.compile(
    r"BS_ViewMasDirections\.aspx\?id=\d+",
    re.IGNORECASE
)


def main():
    session = requests.Session()
    session.headers.update(HEADERS)

    with sqlite3.connect(DATABASE_PATH) as conn:
        records = conn.execute("""
            SELECT document_id, title, source_url
            FROM downloaded_documents
            WHERE authority = 'RBI'
              AND document_type = 'master_direction'
            ORDER BY title
        """).fetchall()

    logging.info("Existing Master Direction records: %d", len(records))

    processed = 0
    seen_urls = set()

    for index, (document_id, category, index_url) in enumerate(
        records, start=1
    ):
        try:
            logging.info(
                "Processing %d/%d: %s",
                index, len(records), category
            )

            response = session.get(index_url, timeout=(10, 30))
            response.raise_for_status()

            soup = BeautifulSoup(response.content, "html.parser")

            detail_links = []

            for anchor in soup.find_all("a", href=True):
                href = anchor["href"].strip()

                if DETAIL_PATTERN.search(href):
                    detail_url = urljoin(response.url, href)

                    if detail_url not in seen_urls:
                        detail_links.append(
                            (anchor.get_text(" ", strip=True), detail_url)
                        )

            if not detail_links:
                logging.warning(
                    "No individual direction found: %s", category
                )
                continue

            title, detail_url = detail_links[0]
            seen_urls.add(detail_url)

            detail_response = session.get(
                detail_url, timeout=(10, 30)
            )
            detail_response.raise_for_status()

            if len(detail_response.content) < 2000:
                logging.warning("Detail page too small: %s", title)
                continue

            path = RAW / f"{document_id}.html"
            text_path = RAW / f"{document_id}.txt"

            path.write_bytes(detail_response.content)

            extracted_text = parse_document(path)

            if not extracted_text or len(extracted_text.strip()) < 1000:
                logging.warning(
                    "Insufficient regulatory text: %s", title
                )
                continue

            text_path.write_text(
                extracted_text,
                encoding="utf-8"
            )

            with sqlite3.connect(DATABASE_PATH) as conn:
                conn.execute("""
                    UPDATE downloaded_documents
                    SET title = ?,
                        source_url = ?,
                        local_file_path = ?,
                        extracted_text_path = ?,
                        extraction_status = 'complete'
                    WHERE document_id = ?
                """, (
                    title,
                    detail_url,
                    str(path.relative_to(BASE)),
                    str(text_path.relative_to(BASE)),
                    document_id
                ))

            processed += 1
            logging.info(
                "Actual direction extracted: %s (%d characters)",
                title,
                len(extracted_text)
            )

        except Exception as exc:
            logging.warning(
                "Failed: %s | %s", category, exc
            )

    logging.info(
        "Master Directions extraction: %d/%d",
        processed,
        len(records)
    )


if __name__ == "__main__":
    main()
