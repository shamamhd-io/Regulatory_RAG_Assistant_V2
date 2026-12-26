from sentence_transformers import CrossEncoder

RERANKER_MODEL = "BAAI/bge-reranker-base"

_model = None


def load_reranker():
    global _model

    if _model is None:
        print(f"Loading reranker: {RERANKER_MODEL}")
        _model = CrossEncoder(RERANKER_MODEL)

    return _model


def rerank_results(question, retrieved_chunks, top_k=5):
    """
    Rerank Qdrant retrieval results using a cross-encoder.

    Args:
        question: User's regulatory question.
        retrieved_chunks: Qdrant points from hybrid_search().
        top_k: Number of final chunks to return.
    """

    if not retrieved_chunks:
        return []

    model = load_reranker()

    pairs = [
        [question, point.payload.get("chunk_text", "")]
        for point in retrieved_chunks
    ]

    scores = model.predict(pairs)

    ranked_results = []

    for point, score in zip(retrieved_chunks, scores):
        ranked_results.append({
            "document_id": point.payload.get("document_id"),
            "chunk_id": point.payload.get("chunk_id"),
            "chunk_index": point.payload.get("chunk_index"),
            "text": point.payload.get("chunk_text", ""),
            "rerank_score": float(score),
            "metadata": {
                key: value
                for key, value in point.payload.items()
                if key not in {
                    "document_id",
                    "chunk_id",
                    "chunk_index",
                    "chunk_text",
                }
            },
        })

    ranked_results.sort(
        key=lambda item: item["rerank_score"],
        reverse=True,
    )

    return ranked_results[:top_k]
