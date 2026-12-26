import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI
from instructor import Mode
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    Faithfulness,
    ContextPrecision,
    ContextRecall,
)

from app.hybrid_retrieval import hybrid_search
from app.reranking import rerank_results
from app.answer_generation import generate_answer


# Step 1: Evaluation questions and manually grounded reference answers.
EVALUATION_CASES = [
    {
        "id": "RBI_AI_GOVERNANCE",
        "question": (
            "What are the Board's and senior management's "
            "responsibilities under RBI's 2026 AI guidance?"
        ),
        "reference": (
            "The Board should provide strategic direction and oversight "
            "for AI adoption, approve the AI strategy and policy, ensure "
            "appropriate resource allocation, understand significant AI "
            "opportunities and limitations, and receive suitable AI "
            "skilling. Senior management should translate the strategy "
            "into implementation and facilitate coordination across "
            "business, technology, data, risk, compliance and information "
            "security functions."
        ),
    },
    {
        "id": "SEBI_BCP_DR",
        "question": (
            "What DR-drill requirements apply to stock exchanges and "
            "clearing corporations under the December 2026 SEBI circular?"
        ),
        "reference": (
            "The framework requires intraday operations to be switched "
            "from the Primary Site to the Disaster Recovery Site during "
            "the prescribed non-working-day drill. Testing should cover "
            "exhaustive scenarios based on system architecture and "
            "business operations, with scenarios tested across drills. "
            "Market operations should continue for at least four hours, "
            "including the switch to the DRS within the prescribed RTO "
            "and RPO. Market-operation scenarios should be tested using "
            "simulated real-life load and participation, under an SOP "
            "guided by SCOT."
        ),
    },
    {
        "id": "SEBI_ACCREDITED_INVESTORS",
        "question": (
            "How long is manager-led accreditation valid, and when is "
            "fresh accreditation required?"
        ),
        "reference": (
            "Manager-led accreditation is valid for three years from "
            "the date of accreditation. Fresh determination is required "
            "when an investor is onboarded by a manager that is not in "
            "the same group as the manager that made the earlier "
            "determination. An investor accredited at onboarding remains "
            "accredited for the remaining life of that scheme."
        ),
    },
]


def create_evaluator():
    client = OpenAI(
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        timeout=300.0,
    )

    return llm_factory(
        "llama3.2:3b",
        provider="openai",
        client=client,
        mode=Mode.JSON_SCHEMA,
        max_tokens=4096,
    )


async def main():
    print("=" * 70)
    print("REGULATORY RAG ASSISTANT - RAGAS EVALUATION")
    print("=" * 70)

    evaluator = create_evaluator()

    faithfulness = Faithfulness(llm=evaluator)
    context_precision = ContextPrecision(llm=evaluator)
    context_recall = ContextRecall(llm=evaluator)

    results = []

    for case in EVALUATION_CASES:
        question = case["question"]
        reference = case["reference"]

        print(f"\n{'=' * 70}")
        print(f"CASE: {case['id']}")
        print(f"QUESTION: {question}")
        print("=" * 70)

        # Step 2: Retrieve candidate chunks.
        retrieved = hybrid_search(question, limit=10)

        # Step 3: Rerank and retain the top three chunks.
        ranked = rerank_results(
            question,
            retrieved,
            top_k=3,
        )

        # Step 4: Generate the answer using the existing pipeline.
        answer_result = generate_answer(question, ranked)
        answer = answer_result["answer"]

        # Step 5: Retain the actual retrieved text for RAGAS.
        contexts = [
            item["text"]
            for item in ranked
            if item.get("text")
        ]

        print(f"\nRetrieved chunks: {len(retrieved)}")
        print(f"Reranked chunks: {len(ranked)}")
        print(f"Evaluation contexts: {len(contexts)}")
        print(f"\nGENERATED ANSWER:\n{answer}")

        if not contexts:
            print("\nNo retrieved context. Skipping metric scoring.")
            results.append({
                "id": case["id"],
                "question": question,
                "answer": answer,
                "retrieved_context_count": 0,
                "faithfulness": None,
                "context_precision": None,
                "context_recall": None,
                "error": "No retrieved contexts",
            })
            continue

        # Step 6: Calculate RAGAS metrics.
        faithfulness_score = await faithfulness.ascore(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts,
        )

        precision_score = await context_precision.ascore(
            user_input=question,
            reference=reference,
            retrieved_contexts=contexts,
        )

        recall_score = await context_recall.ascore(
            user_input=question,
            retrieved_contexts=contexts,
            reference=reference,
        )

        case_result = {
            "id": case["id"],
            "question": question,
            "answer": answer,
            "reference": reference,
            "retrieved_context_count": len(contexts),
            "faithfulness": faithfulness_score.value,
            "context_precision": precision_score.value,
            "context_recall": recall_score.value,
        }

        results.append(case_result)

        print("\nRAGAS SCORES:")
        print(f"Faithfulness:      {faithfulness_score.value}")
        print(f"Context Precision: {precision_score.value}")
        print(f"Context Recall:    {recall_score.value}")

    # Step 7: Calculate average scores.
    metric_names = [
        "faithfulness",
        "context_precision",
        "context_recall",
    ]

    averages = {}

    for metric in metric_names:
        valid_scores = [
            result[metric]
            for result in results
            if result.get(metric) is not None
        ]

        averages[metric] = (
            sum(valid_scores) / len(valid_scores)
            if valid_scores
            else None
        )

    output = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "model": "llama3.2:3b",
        "evaluation_cases": len(EVALUATION_CASES),
        "averages": averages,
        "results": results,
    }

    # Step 8: Save evaluation results.
    output_path = Path("data/evaluation_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=4, ensure_ascii=False)

    print("\n" + "=" * 70)
    print("OVERALL RAGAS RESULTS")
    print("=" * 70)

    for metric, score in averages.items():
        print(f"{metric}: {score}")

    print(f"\nResults saved to: {output_path}")
    print("EVALUATION COMPLETED")


if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI
from instructor import Mode
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    Faithfulness,
    ContextPrecision,
    ContextRecall,
)

from app.hybrid_retrieval import hybrid_search
from app.reranking import rerank_results
from app.answer_generation import generate_answer


# Step 1: Evaluation questions and manually grounded reference answers.
EVALUATION_CASES = [
    {
        "id": "RBI_AI_GOVERNANCE",
        "question": (
            "What are the Board's and senior management's "
            "responsibilities under RBI's 2026 AI guidance?"
        ),
        "reference": (
            "The Board should provide strategic direction and oversight "
            "for AI adoption, approve the AI strategy and policy, ensure "
            "appropriate resource allocation, understand significant AI "
            "opportunities and limitations, and receive suitable AI "
            "skilling. Senior management should translate the strategy "
            "into implementation and facilitate coordination across "
            "business, technology, data, risk, compliance and information "
            "security functions."
        ),
    },
    {
        "id": "SEBI_BCP_DR",
        "question": (
            "What DR-drill requirements apply to stock exchanges and "
            "clearing corporations under the December 2026 SEBI circular?"
        ),
        "reference": (
            "The framework requires intraday operations to be switched "
            "from the Primary Site to the Disaster Recovery Site during "
            "the prescribed non-working-day drill. Testing should cover "
            "exhaustive scenarios based on system architecture and "
            "business operations, with scenarios tested across drills. "
            "Market operations should continue for at least four hours, "
            "including the switch to the DRS within the prescribed RTO "
            "and RPO. Market-operation scenarios should be tested using "
            "simulated real-life load and participation, under an SOP "
            "guided by SCOT."
        ),
    },
    {
        "id": "SEBI_ACCREDITED_INVESTORS",
        "question": (
            "How long is manager-led accreditation valid, and when is "
            "fresh accreditation required?"
        ),
        "reference": (
            "Manager-led accreditation is valid for three years from "
            "the date of accreditation. Fresh determination is required "
            "when an investor is onboarded by a manager that is not in "
            "the same group as the manager that made the earlier "
            "determination. An investor accredited at onboarding remains "
            "accredited for the remaining life of that scheme."
        ),
    },
]


def create_evaluator():
    client = OpenAI(
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        timeout=300.0,
    )

    return llm_factory(
        "llama3.2:3b",
        provider="openai",
        client=client,
    )


async def main():
    print("=" * 70)
    print("REGULATORY RAG ASSISTANT - RAGAS EVALUATION")
    print("=" * 70)

    evaluator = create_evaluator()

    faithfulness = Faithfulness(llm=evaluator)
    context_precision = ContextPrecision(llm=evaluator)
    context_recall = ContextRecall(llm=evaluator)

    results = []

    for case in EVALUATION_CASES:
        question = case["question"]
        reference = case["reference"]

        print(f"\n{'=' * 70}")
        print(f"CASE: {case['id']}")
        print(f"QUESTION: {question}")
        print("=" * 70)

        # Step 2: Retrieve candidate chunks.
        retrieved = hybrid_search(question, limit=10)

        # Step 3: Rerank and retain the top three chunks.
        ranked = rerank_results(
            question,
            retrieved,
            top_k=3,
        )

        # Step 4: Generate the answer using the existing pipeline.
        answer_result = generate_answer(question, ranked)
        answer = answer_result["answer"]

        # Step 5: Retain the actual retrieved text for RAGAS.
        contexts = [
            item["text"]
            for item in ranked
            if item.get("text")
        ]

        print(f"\nRetrieved chunks: {len(retrieved)}")
        print(f"Reranked chunks: {len(ranked)}")
        print(f"Evaluation contexts: {len(contexts)}")
        print(f"\nGENERATED ANSWER:\n{answer}")

        if not contexts:
            print("\nNo retrieved context. Skipping metric scoring.")
            results.append({
                "id": case["id"],
                "question": question,
                "answer": answer,
                "retrieved_context_count": 0,
                "faithfulness": None,
                "context_precision": None,
                "context_recall": None,
                "error": "No retrieved contexts",
            })
            continue

        # Step 6: Calculate RAGAS metrics.
        faithfulness_score = await faithfulness.ascore(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts,
        )

        precision_score = await context_precision.ascore(
            user_input=question,
            reference=reference,
            retrieved_contexts=contexts,
        )

        recall_score = await context_recall.ascore(
            user_input=question,
            retrieved_contexts=contexts,
            reference=reference,
        )

        case_result = {
            "id": case["id"],
            "question": question,
            "answer": answer,
            "reference": reference,
            "retrieved_context_count": len(contexts),
            "faithfulness": faithfulness_score.value,
            "context_precision": precision_score.value,
            "context_recall": recall_score.value,
        }

        results.append(case_result)

        print("\nRAGAS SCORES:")
        print(f"Faithfulness:      {faithfulness_score.value}")
        print(f"Context Precision: {precision_score.value}")
        print(f"Context Recall:    {recall_score.value}")

    # Step 7: Calculate average scores.
    metric_names = [
        "faithfulness",
        "context_precision",
        "context_recall",
    ]

    averages = {}

    for metric in metric_names:
        valid_scores = [
            result[metric]
            for result in results
            if result.get(metric) is not None
        ]

        averages[metric] = (
            sum(valid_scores) / len(valid_scores)
            if valid_scores
            else None
        )

    output = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "model": "llama3.2:3b",
        "evaluation_cases": len(EVALUATION_CASES),
        "averages": averages,
        "results": results,
    }

    # Step 8: Save evaluation results.
    output_path = Path("data/evaluation_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(output, file, indent=4, ensure_ascii=False)

    print("\n" + "=" * 70)
    print("OVERALL RAGAS RESULTS")
    print("=" * 70)

    for metric, score in averages.items():
        print(f"{metric}: {score}")

    print(f"\nResults saved to: {output_path}")
    print("EVALUATION COMPLETED")


if __name__ == "__main__":
    asyncio.run(main())
