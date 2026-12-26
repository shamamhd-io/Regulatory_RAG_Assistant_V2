import hashlib
import re
import sqlite3

from pathlib import Path
from app.config import DATABASE_PATH

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"


def extract_circular_number(text):
    patterns = [
        r"Circular\s+No\.?\s*[:\-]?\s*([A-Z0-9/().\-]+)",
        r"Notification\s+No\.?\s*[:\-]?\s*([A-Z0-9/().\-]+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip()

    return None


def store_document_metadata():
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS downloaded_documents (
                document_id TEXT PRIMARY KEY,
                authority TEXT NOT NULL,
                title TEXT NOT NULL,
                circular_number TEXT,
                publication_date TEXT,
                document_type TEXT,
                regulatory_status TEXT DEFAULT 'Unverified',
                source_url TEXT NOT NULL,
                effective_date TEXT,
                supersedes TEXT,
                local_file_path TEXT,
                extracted_text_path TEXT,
                extraction_status TEXT
            )
        """)

        records = connection.execute("""
            SELECT source, item_id, title, link,
                   published_at, document_type
            FROM regulatory_items
            WHERE processing_status = 'parsed'
              AND document_type IN ('notification', 'circular')
        """).fetchall()

        stored = 0

        for source, item_id, title, link, published_at, document_type in records:
            identity = f"{source}_{item_id}_{link}"
            digest = hashlib.sha256(identity.encode()).hexdigest()[:12]
            filename = f"{source}_{digest}"

            document_path = next(
                (RAW_DIR / f"{filename}{ext}"
                 for ext in (".pdf", ".html")
                 if (RAW_DIR / f"{filename}{ext}").exists()),
                None
            )

            if document_path is None:
                continue

            text_path = document_path.with_suffix(".txt")

            if not text_path.exists():
                continue

            extracted_text = text_path.read_text(
                encoding="utf-8",
                errors="replace"
            )

            extraction_status = (
                "complete" if len(extracted_text.strip()) >= 1000
                else "incomplete"
            )

            document_id = f"{source}_{item_id}"

            connection.execute("""
                INSERT OR REPLACE INTO downloaded_documents (
                    document_id, authority, title, circular_number,
                    publication_date, document_type, regulatory_status,
                    source_url, effective_date, supersedes,
                    local_file_path, extracted_text_path, extraction_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                document_id,
                source,
                title,
                extract_circular_number(extracted_text),
                published_at,
                document_type,
                "Unverified",
                link,
                None,
                None,
                str(document_path.relative_to(BASE_DIR)),
                str(text_path.relative_to(BASE_DIR)),
                extraction_status,
            ))

            stored += 1

        connection.commit()

    print(f"Metadata records stored: {stored}")


if __name__ == "__main__":
    store_document_metadata()
