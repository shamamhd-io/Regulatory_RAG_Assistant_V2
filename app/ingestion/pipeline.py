import logging
import sqlite3

from app.config import DATABASE_PATH
from app.ingestion.downloader import download_document
from app.ingestion.parser import parse_document

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)


def process_pending_documents():
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row

        documents = connection.execute("""
            SELECT source, item_id, title, link, document_type
            FROM regulatory_items
            WHERE processing_status = 'pending'
              AND document_type IN ('notification', 'circular')
            ORDER BY discovered_at
        """).fetchall()

    logger.info("Found %d regulatory documents to process", len(documents))

    parsed_count = 0
    failed_count = 0

    for document in documents:
        logger.info("Processing: %s", document["title"])

        file_path = download_document(
            source=document["source"],
            item_id=document["item_id"],
            url=document["link"],
        )

        if file_path is None:
            failed_count += 1
            continue

        try:
            extracted_text = parse_document(file_path)

            new_status = "parsed" if extracted_text else "parse_failed"

            with sqlite3.connect(DATABASE_PATH) as connection:
                connection.execute("""
                    UPDATE regulatory_items
                    SET processing_status = ?
                    WHERE source = ? AND item_id = ?
                """, (
                    new_status,
                    document["source"],
                    document["item_id"],
                ))

            if extracted_text:
                parsed_count += 1
                logger.info(
                    "Parsed successfully: %s (%d characters)",
                    file_path.name,
                    len(extracted_text),
                )
            else:
                failed_count += 1

        except Exception:
            failed_count += 1
            logger.exception("Parsing failed: %s", document["title"])

            with sqlite3.connect(DATABASE_PATH) as connection:
                connection.execute("""
                    UPDATE regulatory_items
                    SET processing_status = 'parse_failed'
                    WHERE source = ? AND item_id = ?
                """, (document["source"], document["item_id"]))

    logger.info(
        "Document processing finished: %d parsed, %d failed",
        parsed_count,
        failed_count,
    )


if __name__ == "__main__":
    process_pending_documents()
