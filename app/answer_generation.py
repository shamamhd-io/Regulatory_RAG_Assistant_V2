
import os
import requests

from app.hybrid_retrieval import hybrid_search
from app.reranking import rerank_results


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL_NAME = "llama3.2:3b"


def generate_answer(question, retrieved_chunks):
    if not retrieved_chunks:
        return {
            "answer": "Insufficient evidence in the retrieved documents.",
            "sources": [],
        }

    grouped_sources = {}

    for chunk in retrieved_chunks:
        metadata = chunk.get("metadata", {})

        title = metadata.get("title", "Untitled document")
        authority = metadata.get("authority", "Unknown")
        publication_date = metadata.get("publication_date", "Unknown")
        source_url = metadata.get("source_url", "")

        # Group chunks belonging to the same document.
        key = (
            str(authority).strip().lower(),
            " ".join(str(title).lower().split()),
        )
        if key not in grouped_sources:
            grouped_sources[key] = {
                "reference": f"S{len(grouped_sources) + 1}",
                "title": title,
                "authority": authority,
                "publication_date": publication_date,
                "source_url": source_url,
                "document_ids": [],
                "chunk_ids": [],
                "chunks": [],
            }

        source = grouped_sources[key]

        document_id = chunk.get("document_id")
        chunk_id = chunk.get("chunk_id")

        if document_id and document_id not in source["document_ids"]:
            source["document_ids"].append(document_id)

        if chunk_id and chunk_id not in source["chunk_ids"]:
            source["chunk_ids"].append(chunk_id)

        source["chunks"].append(chunk.get("text", ""))

    sources = []
    context_parts = []

    for source in grouped_sources.values():
        reference = source["reference"]

        sources.append({
            "reference": reference,
            "title": source["title"],
            "authority": source["authority"],
            "publication_date": source["publication_date"],
            "source_url": source["source_url"],
            "document_ids": source["document_ids"],
            "chunk_ids": source["chunk_ids"],
        })

        chunk_content = "\n\n".join(
            source["chunks"]
        )

        context_parts.append(
            f"""
[{reference}]
Authority: {source["authority"]}
Document: {source["title"]}
Publication date: {source["publication_date"]}

Retrieved evidence:
{chunk_content}
"""
        )

    context = "\n".join(context_parts)

    system_prompt = """
You are a regulatory research assistant specializing in RBI and SEBI regulations.

STRICT RULES:

1. Answer using ONLY the supplied document context.
2. Never invent regulatory requirements, dates, thresholds or obligations.
3. If evidence is insufficient, explicitly state:
   "Insufficient evidence in the retrieved documents."
4. Distinguish RBI and SEBI requirements.
5. Do not treat amendment candidates as proof of an actual amendment or repeal.
6. Cite factual claims using ONLY the supplied references, such as [S1].
7. Never invent source references, section numbers or clause numbers.
8. Do not append section numbers or clause numbers to citations.
9. If documents conflict, identify the conflict.
10. Do not make claims unsupported by retrieved evidence.
11. Use clear, structured language.
"""

    user_prompt = f"""
Question:
{question}

Retrieved regulatory document context:
{context}

Answer the question using the supplied evidence.
Place the appropriate source reference beside each factual claim.
"""

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL_NAME,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {
                "temperature": 0,
            },
        },
        timeout=(10, 300),
    )

    response.raise_for_status()

    answer = response.json()["message"]["content"]

    return {
        "answer": answer,
        "sources": sources,
    }


def answer_question(question, retrieval_limit=10, top_k=3):
    retrieved = hybrid_search(
        question,
        limit=retrieval_limit,
    )

    ranked = rerank_results(
        question,
        retrieved,
        top_k=top_k,
    )

    return generate_answer(question, ranked)


if __name__ == "__main__":
    question = "What are the RBI requirements for NBFC risk management?"

    result = answer_question(question)

    print("\nQUESTION:")
    print(question)

    print("\nGENERATED ANSWER:")
    print(result["answer"])

    print("\nSOURCES:")

    for source in result["sources"]:
        print(
            f"\n[{source['reference']}] {source['title']}"
            f"\nAuthority: {source['authority']}"
            f"\nPublication date: {source['publication_date']}"
            f"\nDocument IDs: {source['document_ids']}"
            f"\nChunk IDs: {source['chunk_ids']}"
            f"\nURL: {source['source_url']}"
        )
