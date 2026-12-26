
import sqlite3
import json
import numpy as np

from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / "data" / "regulatory.db"

SIMILARITY_THRESHOLD = 0.45


def get_embedding(blob, dimension):
    vector = np.frombuffer(blob, dtype=np.float32)

    if len(vector) != dimension:
        return None

    return vector


def create_table(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS policy_impact_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            regulatory_document_id TEXT NOT NULL,
            policy_document_id TEXT NOT NULL,
            regulatory_title TEXT,
            policy_title TEXT,
            similarity_score REAL NOT NULL,
            screening_priority TEXT NOT NULL,
            regulatory_evidence TEXT NOT NULL,
            policy_evidence TEXT NOT NULL,
            review_status TEXT DEFAULT 'Pending Review',
            created_at TEXT NOT NULL,
            UNIQUE (
                regulatory_document_id,
                policy_document_id
            )
        )
    """)

    connection.commit()


def load_chunks(connection, document_type):
    return connection.execute("""
        SELECT
            c.chunk_id,
            c.document_id,
            c.chunk_text,
            c.embedding,
            c.embedding_dim,
            d.title,
            d.authority
        FROM document_chunks c
        JOIN downloaded_documents d
            ON c.document_id = d.document_id
        WHERE d.document_type = ?
          AND d.extraction_status = 'complete'
    """, (document_type,)).fetchall()


def load_regulatory_chunks(connection):
    return connection.execute("""
        SELECT
            c.chunk_id,
            c.document_id,
            c.chunk_text,
            c.embedding,
            c.embedding_dim,
            d.title,
            d.authority
        FROM document_chunks c
        JOIN downloaded_documents d
            ON c.document_id = d.document_id
        WHERE d.document_type != 'internal_policy'
          AND d.extraction_status = 'complete'
    """).fetchall()


def get_priority(score):
    if score >= 0.65:
        return "High"
    elif score >= 0.55:
        return "Medium"
    return "Low"


def detect_policy_impacts():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    create_table(connection)

    policies = load_chunks(connection, "internal_policy")
    regulations = load_regulatory_chunks(connection)

    print(f"Internal policy chunks: {len(policies)}")
    print(f"Regulatory chunks: {len(regulations)}")

    if not policies or not regulations:
        print("Insufficient chunks for comparison.")
        connection.close()
        return

    policy_vectors = []
    valid_policies = []

    for policy in policies:
        vector = get_embedding(
            policy["embedding"],
            policy["embedding_dim"],
        )

        if vector is not None:
            policy_vectors.append(vector)
            valid_policies.append(policy)

    if not policy_vectors:
        print("No valid policy embeddings found.")
        connection.close()
        return

    policy_matrix = np.vstack(policy_vectors)

    # Existing BGE embeddings are normalized.
    policy_matrix = policy_matrix / np.maximum(
        np.linalg.norm(policy_matrix, axis=1, keepdims=True),
        1e-12,
    )

    best_matches = {}

    for regulation in regulations:
        regulatory_vector = get_embedding(
            regulation["embedding"],
            regulation["embedding_dim"],
        )

        if regulatory_vector is None:
            continue

        regulatory_vector = regulatory_vector / max(
            np.linalg.norm(regulatory_vector),
            1e-12,
        )

        scores = policy_matrix @ regulatory_vector

        best_index = int(np.argmax(scores))
        best_score = float(scores[best_index])

        if best_score < SIMILARITY_THRESHOLD:
            continue

        policy = valid_policies[best_index]

        key = (
            regulation["document_id"],
            policy["document_id"],
        )

        if (
            key not in best_matches
            or best_score > best_matches[key]["score"]
        ):
            best_matches[key] = {
                "regulatory": regulation,
                "policy": policy,
                "score": best_score,
            }

    now = datetime.now(timezone.utc).isoformat()

    for match in best_matches.values():
        regulation = match["regulatory"]
        policy = match["policy"]
        score = match["score"]

        connection.execute("""
            INSERT INTO policy_impact_candidates (
                regulatory_document_id,
                policy_document_id,
                regulatory_title,
                policy_title,
                similarity_score,
                screening_priority,
                regulatory_evidence,
                policy_evidence,
                review_status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (
                regulatory_document_id,
                policy_document_id
            )
            DO UPDATE SET
                similarity_score = excluded.similarity_score,
                screening_priority = excluded.screening_priority,
                regulatory_evidence = excluded.regulatory_evidence,
                policy_evidence = excluded.policy_evidence,
                review_status = 'Pending Review',
                created_at = excluded.created_at
        """, (
            regulation["document_id"],
            policy["document_id"],
            regulation["title"],
            policy["title"],
            score,
            get_priority(score),
            regulation["chunk_text"],
            policy["chunk_text"],
            "Pending Review",
            now,
        ))

    connection.commit()

    print("\nPOLICY IMPACT DETECTION COMPLETED")
    print("Candidate regulatory-policy pairs:", len(best_matches))

    print("\nSCREENING PRIORITIES:")

    for row in connection.execute("""
        SELECT screening_priority, COUNT(*)
        FROM policy_impact_candidates
        GROUP BY screening_priority
        ORDER BY screening_priority
    """):
        print(row)

    print("\nPENDING REVIEW:")

    print(connection.execute("""
        SELECT COUNT(*)
        FROM policy_impact_candidates
        WHERE review_status = 'Pending Review'
    """).fetchone()[0])

    connection.close()


if __name__ == "__main__":
    detect_policy_impacts()
