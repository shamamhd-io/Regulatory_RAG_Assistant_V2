
import sqlite3

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import DATABASE_PATH


app = FastAPI(
    title="Regulatory RAG Assistant API",
    description="RBI and SEBI regulatory research and policy impact API",
    version="1.0.0",
)


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


class QuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


@app.get("/")
def root():
    return {
        "message": "Regulatory RAG Assistant API is running",
        "docs": "/docs",
    }


@app.get("/health")
def health():
    try:
        with get_connection() as connection:
            connection.execute("SELECT 1")

        return {
            "status": "healthy",
            "database": "connected",
        }

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Database unavailable: {exc}",
        )


@app.post("/ask")
def ask_question(request: QuestionRequest):
    try:
        from app.answer_generation import answer_question

        result = answer_question(request.question)

        return {
            "question": request.question,
            "answer": result["answer"],
            "sources": result["sources"],
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Answer generation failed: {exc}",
        )


@app.get("/documents")
def get_documents(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    authority: str | None = None,
):
    try:
        with get_connection() as connection:
            query = """
                SELECT
                    document_id,
                    authority,
                    title,
                    publication_date,
                    document_type,
                    regulatory_status,
                    effective_date,
                    source_url,
                    extraction_status
                FROM downloaded_documents
            """

            params = []

            if authority:
                query += " WHERE authority = ?"
                params.append(authority.upper())

            query += """
                ORDER BY publication_date DESC
                LIMIT ? OFFSET ?
            """

            params.extend([limit, offset])

            rows = connection.execute(
                query, params
            ).fetchall()

            return {
                "count": len(rows),
                "documents": [dict(row) for row in rows],
            }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/policy-impacts")
def get_policy_impacts(
    priority: str | None = None,
    review_status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    try:
        with get_connection() as connection:
            query = """
                SELECT
                    id,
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
                FROM policy_impact_candidates
            """

            conditions = []
            params = []

            if priority:
                conditions.append("screening_priority = ?")
                params.append(priority.capitalize())

            if review_status:
                conditions.append("review_status = ?")
                params.append(review_status)

            if conditions:
                query += " WHERE " + " AND ".join(conditions)

            query += """
                ORDER BY similarity_score DESC
                LIMIT ? OFFSET ?
            """

            params.extend([limit, offset])

            rows = connection.execute(
                query, params
            ).fetchall()

            return {
                "count": len(rows),
                "candidates": [dict(row) for row in rows],
            }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/lifecycle-events")
def get_lifecycle_events(
    review_status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    try:
        with get_connection() as connection:
            query = """
                SELECT
                    e.event_id,
                    e.document_id,
                    d.title,
                    d.authority,
                    e.event_type,
                    e.evidence,
                    e.review_status,
                    e.detected_at
                FROM regulatory_lifecycle_events e
                LEFT JOIN downloaded_documents d
                    ON e.document_id = d.document_id
            """

            params = []

            if review_status:
                query += " WHERE e.review_status = ?"
                params.append(review_status)

            query += """
                ORDER BY e.detected_at DESC
                LIMIT ? OFFSET ?
            """

            params.extend([limit, offset])

            rows = connection.execute(
                query, params
            ).fetchall()

            return {
                "count": len(rows),
                "events": [dict(row) for row in rows],
            }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
