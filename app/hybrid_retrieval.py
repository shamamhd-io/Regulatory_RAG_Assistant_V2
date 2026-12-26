import json
import sqlite3
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer
from fastembed import SparseTextEmbedding
from qdrant_client import QdrantClient, models


# Step 1: Configuration

BASE_DIR = Path(__file__).resolve().parents[1]

DB_PATH = BASE_DIR / "data" / "regulatory.db"
QDRANT_PATH = BASE_DIR / "data" / "qdrant_storage"

COLLECTION_NAME = "regulatory_chunks"

DENSE_MODEL_NAME = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL_NAME = "Qdrant/bm25"

VECTOR_SIZE = 384
BATCH_SIZE = 64


# Step 2: Initialize Qdrant collection

def initialize_qdrant(client):
    if client.collection_exists(COLLECTION_NAME):
        print(f"Qdrant collection already exists: {COLLECTION_NAME}")
        return

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            "dense": models.VectorParams(
                size=VECTOR_SIZE,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            "sparse": models.SparseVectorParams(
                index=models.SparseIndexParams(
                    on_disk=False
                )
            )
        },
    )

    print(f"Created Qdrant collection: {COLLECTION_NAME}")


# Step 3: Load existing SQLite chunks

def load_chunks():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        rows = connection.execute("""
            SELECT
                chunk_id,
                document_id,
                chunk_index,
                chunk_text,
                metadata_json,
                embedding,
                embedding_dim
            FROM document_chunks
            ORDER BY chunk_id
        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


# Step 4: Transfer existing chunks into Qdrant

def index_chunks(client):
    chunks = load_chunks()

    if not chunks:
        raise ValueError("No chunks found in SQLite.")

    print(f"Chunks loaded from SQLite: {len(chunks)}")

    sparse_model = SparseTextEmbedding(
        model_name=SPARSE_MODEL_NAME
    )

    indexed = 0

    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]

        points = []

        texts = [row["chunk_text"] for row in batch]

        sparse_vectors = list(sparse_model.embed(texts))

        for row, sparse_vector in zip(batch, sparse_vectors):

            if row["embedding_dim"] != VECTOR_SIZE:
                raise ValueError(
                    f"Invalid embedding dimension for chunk "
                    f"{row['chunk_id']}"
                )

            dense_vector = np.frombuffer(
                row["embedding"],
                dtype=np.float32
            )

            if len(dense_vector) != VECTOR_SIZE:
                raise ValueError(
                    f"Invalid embedding data for chunk "
                    f"{row['chunk_id']}"
                )

            metadata = json.loads(row["metadata_json"])

            payload = {
                "chunk_id": row["chunk_id"],
                "document_id": row["document_id"],
                "chunk_index": row["chunk_index"],
                "chunk_text": row["chunk_text"],
                **metadata,
            }

            points.append(
                models.PointStruct(
                    id=row["chunk_id"],
                    vector={
                        "dense": dense_vector.tolist(),
                        "sparse": models.SparseVector(
                            indices=sparse_vector.indices.tolist(),
                            values=sparse_vector.values.tolist(),
                        ),
                    },
                    payload=payload,
                )
            )

        client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
            wait=True,
        )

        indexed += len(points)

        print(f"Indexed {indexed}/{len(chunks)} chunks")

    print("\nQDRANT INDEXING COMPLETED")
    print(f"Total indexed chunks: {indexed}")


# Step 5: Hybrid retrieval

def hybrid_search(question, limit=5):
    client = QdrantClient(path=str(QDRANT_PATH))

    try:
        dense_model = SentenceTransformer(DENSE_MODEL_NAME)

        sparse_model = SparseTextEmbedding(
            model_name=SPARSE_MODEL_NAME
        )

        dense_vector = dense_model.encode(
            [question],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )[0]

        sparse_vector = next(
            sparse_model.query_embed(question)
        )

        results = client.query_points(
            collection_name=COLLECTION_NAME,
            prefetch=[
                models.Prefetch(
                    query=dense_vector.tolist(),
                    using="dense",
                    limit=20,
                ),
                models.Prefetch(
                    query=models.SparseVector(
                        indices=sparse_vector.indices.tolist(),
                        values=sparse_vector.values.tolist(),
                    ),
                    using="sparse",
                    limit=20,
                ),
            ],
            query=models.FusionQuery(
                fusion=models.Fusion.RRF
            ),
            limit=limit,
            with_payload=True,
        )

        return results.points

    finally:
        client.close()


# Step 6: Main indexing execution

def main():
    QDRANT_PATH.mkdir(parents=True, exist_ok=True)

    client = QdrantClient(path=str(QDRANT_PATH))

    try:
        initialize_qdrant(client)
        index_chunks(client)

        info = client.get_collection(COLLECTION_NAME)

        print("\nCOLLECTION VERIFICATION")
        print(f"Collection: {COLLECTION_NAME}")
        print(f"Stored points: {info.points_count}")

    finally:
        client.close()


if __name__ == "__main__":
    main()
