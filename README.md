# Regulatory RAG Assistant

**RBI and SEBI Regulatory Research and Internal Policy Impact Screening**

A Retrieval-Augmented Generation (RAG) application designed to support regulatory research across Reserve Bank of India (RBI) and Securities and Exchange Board of India (SEBI) documents, with semantic screening of internal policies against regulatory content.

## Overview

The Regulatory RAG Assistant combines document ingestion, hybrid retrieval, reranking and LLM-based answer generation to help users explore regulatory documents and identify potential internal policy impacts.

The application also includes regulatory lifecycle tracking to identify potential amendment, repeal, supersession and effective-date references.

It is designed as a human-assisted regulatory research and screening tool, not an autonomous legal compliance system.

## Key Features

- **Regulatory document ingestion:** Collects RBI and SEBI regulatory documents through RSS feeds and document-processing pipelines.
- **Document processing:** Extracts text, metadata and page information from regulatory PDFs.
- **Intelligent chunking:** Splits documents into overlapping text chunks.
- **Dense embeddings:** Uses BAAI/bge-small-en-v1.5.
- **Hybrid retrieval:** Combines dense vector retrieval and sparse BM25 retrieval using Qdrant and Reciprocal Rank Fusion (RRF).
- **Reranking:** Uses BAAI/bge-reranker-base to improve retrieved-context relevance.
- **RAG answer generation:** Uses Ollama with llama3.2:3b to generate answers grounded in retrieved regulatory context.
- **Source references:** Displays regulatory document titles and page references.
- **Lifecycle tracking:** Identifies potential amendment, repeal, supersession and effective-date references.
- **Policy impact screening:** Compares internal policy chunks with regulatory chunks using semantic similarity.
- **Evaluation:** Uses RAGAS metrics for faithfulness, context precision and context recall.
- **Interactive dashboard:** Provides regulatory research, document repository, policy impact screening and lifecycle tracking interfaces.

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.12 |
| Backend | FastAPI |
| Frontend | Streamlit |
| Vector database | Qdrant |
| Metadata database | SQLite |
| Dense embeddings | BAAI/bge-small-en-v1.5 |
| Sparse retrieval | FastEmbed BM25 |
| Reranker | BAAI/bge-reranker-base |
| LLM | Ollama – llama3.2:3b |
| Evaluation | RAGAS |
| Deployment | Docker and Docker Compose |

## Architecture

1. **Ingestion:** RBI and SEBI RSS feeds are polled and regulatory documents are collected.
2. **Extraction:** Regulatory PDFs are downloaded and parsed into text with page information.
3. **Chunking:** Extracted text is divided into overlapping chunks.
4. **Embedding and indexing:** Dense and sparse representations are generated and indexed in Qdrant.
5. **Retrieval:** Hybrid retrieval combines dense and sparse search results using RRF.
6. **Reranking:** Retrieved candidates are reranked using BGE reranker.
7. **Generation:** Ollama generates an answer using retrieved regulatory context.
8. **Screening:** Regulatory content is compared with internal policy chunks to identify potential impacts.
9. **Lifecycle detection:** Potential regulatory lifecycle references are identified for human review.

## Project Structure

```text
Regulatory_RAG_Assistant_V2/
│
├── app/
│   ├── __init__.py
│   ├── api.py
│   ├── config.py
│   ├── dashboard.py
│   ├── answer_generation.py
│   ├── hybrid_retrieval.py
│   ├── reranking.py
│   ├── lifecycle.py
│   ├── policy_impact.py
│   ├── evaluation.py
│   │
│   └── ingestion/
│       ├── database.py
│       ├── rss_poller.py
│       ├── scheduler.py
│       ├── downloader.py
│       ├── parser.py
│       ├── chunking.py
│       ├── metadata.py
│       ├── pipeline.py
│       ├── archive_collector.py
│       ├── master_directions.py
│       └── ...
│
├── data/
│   └── evaluation_results.json
│
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .dockerignore
├── .gitignore
├── run.py
└── README.md
```

## Running the Application

### Prerequisites

- Python 3.12
- Docker Desktop and Docker Compose
- Ollama installed and running
- Ollama model `llama3.2:3b`

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Regulatory_RAG_Assistant_V2
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Start Ollama

```bash
ollama pull llama3.2:3b
ollama serve
```

If Ollama is already running, use the existing service.

### 5. Start the FastAPI backend

```bash
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

### 6. Start the Streamlit dashboard

Open another terminal, activate the virtual environment and run:

```bash
streamlit run app/dashboard.py
```

### 7. Access the application

- Dashboard: http://localhost:8501
- API: http://localhost:8000
- API documentation: http://localhost:8000/docs
- Health endpoint: http://localhost:8000/health

The application requires its regulatory database, Qdrant index and supporting data to be populated. These local data assets are not included in the source repository.

## Docker Deployment

The project supports containerized deployment using Docker Compose.

Ollama must remain available on the host machine, with `llama3.2:3b` installed.

Build and start the services:

```bash
docker compose up -d --build
```

Check service status:

```bash
docker compose ps
```

View logs:

```bash
docker compose logs --tail=100
```

Stop services:

```bash
docker compose down
```

### Docker service URLs

- FastAPI: http://localhost:8000
- Streamlit: http://localhost:8501

The Docker deployment mounts the local `data/` directory to persist application data.

The RSS scheduler is a separate process and must be started separately when scheduled ingestion is required.

## RAGAS Evaluation

The system was evaluated using three manually prepared regulatory question-and-reference-answer cases.

Metrics:
- Faithfulness
- Context Precision
- Context Recall

### Evaluation Results

| Metric | Average Score |
|---|---:|
| Faithfulness | 0.743 |
| Context Precision | 1.000 |
| Context Recall | 0.574 |

### Interpretation

- High context precision indicates that retrieved context was generally relevant to the evaluation questions.
- Moderate context recall indicates that some relevant information was missed.
- Faithfulness varied between test cases, highlighting the need for further improvement in answer grounding.

These results are based on a small evaluation set and should not be interpreted as a comprehensive benchmark.

## Current Dataset and Screening Results

The implemented dataset and dashboard checks include:

- 110 completed documents processed.
- 1,697 regulatory chunks indexed.
- 10 internal sample policies.
- 153 lifecycle review candidates.
- 349 policy impact screening candidates identified in the earlier screening run.
- Dashboard currently displays up to 200 policy impact candidates.

## Limitations and Responsible Use

- Lifecycle detections are potential references, not automatically verified legal amendments or repeals.
- Policy impact results are semantic screening candidates, not confirmed compliance gaps.
- Semantic similarity can produce false positives and requires human validation.
- Generated answers may omit relevant provisions or misinterpret regulatory context.
- Evaluation was performed on a small manually prepared test set.
- Regulatory documents and applicable legal provisions should always be verified against official RBI and SEBI publications.

**This system is intended to assist regulatory research and internal screening. It does not replace professional legal, compliance or regulatory review.**

## Future Improvements

- Improve context recall and answer faithfulness.
- Expand the regulatory evaluation dataset.
- Improve lifecycle event validation and effective-date resolution.
- Reduce false positives in policy impact screening.
- Introduce more robust document versioning and provenance.
- Add authentication, authorization and audit logging for production deployment.

## Disclaimer

This project is developed for educational, research and regulatory technology demonstration purposes. It does not provide legal advice or guarantee regulatory compliance.

Always consult the original regulatory publications and qualified compliance professionals before making regulatory decisions.
