
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer


# Step 1: Configuration

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "regulatory.db"

MODEL_NAME = "BAAI/bge-small-en-v1.5"

BATCH_SIZE = 32
MAX_CHUNK_CHARS = 1800
OVERLAP_CHARS = 200

METADATA_FIELDS = [
    "document_id",
    "authority",
    "title",
    "circular_number",
    "publication_date",
    "document_type",
    "regulatory_status",
    "source_url",
    "effective_date",
    "supersedes",
]


# Step 2: Normalize extracted text

def normalize_text(text):
    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")
    text = text.replace("\x0c", "\n\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Step 3: Split oversized paragraphs into sentences

def split_long_paragraph(paragraph):
    sentences = re.split(
        r"(?<=[.!?])\s+(?=[A-Z0-9(])",
        paragraph
    )

    units = []

    for sentence in sentences:
        sentence = sentence.strip()

        if not sentence:
            continue

        if len(sentence) <= MAX_CHUNK_CHARS:
            units.append(sentence)
            continue

        # Hard-split unusually long sentences safely by words.
        words = sentence.split()
        current = ""

        for word in words:
            candidate = f"{current} {word}".strip()

            if len(candidate) > MAX_CHUNK_CHARS and current:
                units.append(current)
                current = word
            else:
                current = candidate

        if current:
            units.append(current)

    return units


# Step 4: Paragraph-based chunking with size limit and overlap

def split_paragraphs(text):
    text = normalize_text(text)

    if not text:
        return []

    paragraphs = re.split(r"\n\s*\n", text)

    units = []

    for paragraph in paragraphs:
        paragraph = paragraph.strip()

        if not paragraph:
            continue

        # Handle documents whose extractor produced single-line text.
        if len(paragraph) > MAX_CHUNK_CHARS:
            units.extend(split_long_paragraph(paragraph))
        else:
            units.append(paragraph)

    chunks = []
    current = ""

    for unit in units:
        candidate = f"{current}\n\n{unit}".strip()

        if len(candidate) <= MAX_CHUNK_CHARS:
            current = candidate
        else:
            if current:
                chunks.append(current)

            if (
                OVERLAP_CHARS > 0
                and len(current) > OVERLAP_CHARS
            ):
                overlap = current[-OVERLAP_CHARS:]

                # Avoid beginning overlap in the middle of a word.
                overlap = overlap.lstrip()
                current = f"{overlap}\n\n{unit}"
            else:
                current = unit

            # Handle any oversized overlap combination.
            if len(current) > MAX_CHUNK_CHARS:
                chunks.extend(
                    split_long_paragraph(current)
                )
                current = ""

    if current:
        chunks.append(current)

    return chunks


# Step 5: Create chunk storage table

def create_chunks_table(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS document_chunks (
            chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id TEXT NOT NULL,
            chunk_index INTEGER NOT NULL,
            chunk_text TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            embedding BLOB NOT NULL,
            embedding_dim INTEGER NOT NULL,
            UNIQUE(document_id, chunk_index)
        )
    """)
    connection.commit()


# Step 6: Resolve extracted text paths

def resolve_text_path(value):
    path = Path(value)

    if not path.is_absolute():
        path = BASE_DIR / path

    return path


# Step 7: Load successfully extracted documents

def load_documents(connection):
    connection.row_factory = sqlite3.Row

    return connection.execute("""
        SELECT *
        FROM downloaded_documents
        WHERE extraction_status = 'complete'
          AND extracted_text_path IS NOT NULL
    """).fetchall()


# Step 8: Generate and store embeddings

def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}"
        )

    connection = sqlite3.connect(DB_PATH)

    try:
        create_chunks_table(connection)

        documents = load_documents(connection)

        print(
            f"Completed documents found: {len(documents)}"
        )

        model = SentenceTransformer(MODEL_NAME)

        total_chunks = 0
        processed_documents = 0

        for document in documents:
            document = dict(document)

            document_id = document.get("document_id")
            text_path_value = document.get(
                "extracted_text_path"
            )

            if not document_id or not text_path_value:
                continue

            text_path = resolve_text_path(text_path_value)

            if not text_path.is_file():
                print(
                    f"SKIPPED: Text file not found: {text_path}"
                )
                continue

            text = text_path.read_text(encoding="utf-8")
            chunks = split_paragraphs(text)

            if not chunks:
                print(
                    f"SKIPPED: No chunks: {document_id}"
                )
                continue

            metadata = {
                field: document.get(field)
                for field in METADATA_FIELDS
                if field in document
            }

            # Replace old chunks when rerunning.
            connection.execute("""
                DELETE FROM document_chunks
                WHERE document_id = ?
            """, (document_id,))

            for start in range(0, len(chunks), BATCH_SIZE):
                batch = chunks[start:start + BATCH_SIZE]

                vectors = model.encode(
                    batch,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )

                for offset, (chunk, vector) in enumerate(
                    zip(batch, vectors)
                ):
                    connection.execute("""
                        INSERT INTO document_chunks (
                            document_id,
                            chunk_index,
                            chunk_text,
                            metadata_json,
                            embedding,
                            embedding_dim
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        document_id,
                        start + offset,
                        chunk,
                        json.dumps(
                            metadata,
                            ensure_ascii=False
                        ),
                        np.asarray(
                            vector,
                            dtype=np.float32
                        ).tobytes(),
                        len(vector),
                    ))

            connection.commit()

            total_chunks += len(chunks)
            processed_documents += 1

            print(
                f"Processed {processed_documents}/"
                f"{len(documents)}: {document_id} "
                f"- {len(chunks)} chunks"
            )

        print("\nSTEP 3 SUMMARY")
        print(f"Documents processed: {processed_documents}")
        print(f"Total paragraph chunks: {total_chunks}")
        print(f"Embedding model: {MODEL_NAME}")
        print(
            f"Embedding dimensions: "
            f"{model.get_embedding_dimension()}"
        )
        print(f"Maximum chunk characters: {MAX_CHUNK_CHARS}")

    finally:
        connection.close()


if __name__ == "__main__":
    main()
