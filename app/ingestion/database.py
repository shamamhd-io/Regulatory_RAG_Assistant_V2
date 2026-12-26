import sqlite3
from pathlib import Path
from typing import Iterable, Mapping

from app.config import DATABASE_PATH


def initialize_database(db_path: Path = DATABASE_PATH) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS regulatory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                item_id TEXT NOT NULL,
                title TEXT NOT NULL,
                link TEXT NOT NULL,
                summary TEXT NOT NULL,
                published_at TEXT NOT NULL,
                discovered_at TEXT NOT NULL,
                document_type TEXT NOT NULL,
                processing_status TEXT NOT NULL,
                UNIQUE (source, item_id)
            )
            """
        )


def insert_entries(
    entries: Iterable[Mapping[str, str]], db_path: Path = DATABASE_PATH
) -> int:
    initialize_database(db_path)
    with sqlite3.connect(db_path) as connection:
        cursor = connection.executemany(
            """
            INSERT OR IGNORE INTO regulatory_items (
                source, item_id, title, link, summary, published_at,
                discovered_at, document_type, processing_status
            ) VALUES (
                :source, :item_id, :title, :link, :summary, :published_at,
                :discovered_at, :document_type, :processing_status
            )
            """,
            entries,
        )
        return cursor.rowcount