import re
import sqlite3
from pathlib import Path

DB_PATH = Path("data/regulatory.db")

PATTERNS = {
    "repeal_reference": re.compile(
        r"\b(repeal(?:ed|s)?|rescinded|stands?\s+repealed)\b",
        re.IGNORECASE,
    ),
    "supersession_reference": re.compile(
        r"\b(supersed(?:e|ed|es|ing)|in\s+supersession\s+of|replac(?:e|ed|es))\b",
        re.IGNORECASE,
    ),
    "amendment_reference": re.compile(
        r"\b(amend(?:ment|ed|s)?|modif(?:y|ied|ication)|substitut(?:ed|ion))\b",
        re.IGNORECASE,
    ),
    "effective_date_reference": re.compile(
        r"\b(with\s+effect\s+from|effective\s+from|shall\s+come\s+into\s+force|comes?\s+into\s+force)\b",
        re.IGNORECASE,
    ),
}


def initialize_table(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS regulatory_lifecycle_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            evidence TEXT NOT NULL,
            review_status TEXT NOT NULL DEFAULT 'Pending',
            detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(document_id, event_type, evidence)
        )
    """)
    connection.commit()


def find_evidence(text, pattern):
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        sentence = sentence.strip()
        if sentence and pattern.search(sentence):
            return sentence[:1000]
    return None


def scan_documents(connection):
    documents = connection.execute("""
        SELECT document_id, extracted_text_path
        FROM downloaded_documents
        WHERE extraction_status = 'complete'
          AND extracted_text_path IS NOT NULL
          AND extracted_text_path != ''
    """).fetchall()

    inserted = 0
    scanned = 0

    for document_id, text_path in documents:
        path = Path(text_path)

        if not path.is_absolute():
            path = Path.cwd() / path

        if not path.is_file():
            continue

        text = path.read_text(encoding="utf-8", errors="ignore")
        scanned += 1

        for event_type, pattern in PATTERNS.items():
            evidence = find_evidence(text, pattern)

            if evidence:
                cursor = connection.execute("""
                    INSERT OR IGNORE INTO regulatory_lifecycle_events
                    (document_id, event_type, evidence)
                    VALUES (?, ?, ?)
                """, (document_id, event_type, evidence))

                inserted += cursor.rowcount

    connection.commit()
    return scanned, inserted


def main():
    connection = sqlite3.connect(DB_PATH)

    initialize_table(connection)
    scanned, inserted = scan_documents(connection)

    print(f"Completed documents scanned: {scanned}")
    print(f"New lifecycle candidates recorded: {inserted}")

    print("\nCANDIDATES BY TYPE:")
    for row in connection.execute("""
        SELECT event_type, COUNT(*)
        FROM regulatory_lifecycle_events
        GROUP BY event_type
        ORDER BY event_type
    """):
        print(row)

    print("\nREVIEW STATUS:")
    for row in connection.execute("""
        SELECT review_status, COUNT(*)
        FROM regulatory_lifecycle_events
        GROUP BY review_status
    """):
        print(row)

    connection.close()


if __name__ == "__main__":
    main()
