from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "backend"))

from sqlalchemy.orm import Session

from app.answering.service import (
    AnswerFunction,
    QuestionResponse,
    answer_question,
    build_answer_function,
)
from app.common.config import get_settings
from app.common.database import get_session_factory
from app.common.embeddings import EmbeddingFunction, build_embedding_function
from app.retrieval.service import RetrievalResult, retrieve_chunks


CASES_PATH = Path(__file__).with_name("cases.json")


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    question: str
    answerable: bool
    expected_document: str | None = None
    expected_section: str | None = None


@dataclass(frozen=True)
class CaseResult:
    case: EvalCase
    retrieval_hit: bool | None
    citation_accurate: bool | None
    refusal_accurate: bool | None
    answer_succeeded: bool | None

    @property
    def passed(self) -> bool:
        scores = (
            self.retrieval_hit,
            self.citation_accurate,
            self.refusal_accurate,
            self.answer_succeeded,
        )
        return all(score for score in scores if score is not None)


@dataclass(frozen=True)
class EvaluationSummary:
    results: list[CaseResult]
    retrieval_hits: int
    citation_hits: int
    refusal_hits: int
    answer_successes: int

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)


def load_cases(path: Path = CASES_PATH) -> list[EvalCase]:
    raw_cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_cases, list) or len(raw_cases) != 8:
        raise ValueError("Evaluation must contain exactly 8 cases")

    cases: list[EvalCase] = []
    for raw_case in raw_cases:
        case = EvalCase(
            case_id=raw_case["id"],
            question=raw_case["question"],
            answerable=raw_case["answerable"],
            expected_document=raw_case.get("expected_document"),
            expected_section=raw_case.get("expected_section"),
        )
        if not case.case_id.strip() or not case.question.strip():
            raise ValueError("Every evaluation case needs an ID and question")
        if case.answerable and not (
            case.expected_document and case.expected_section
        ):
            raise ValueError(
                f"{case.case_id}: answerable cases need an expected source"
            )
        if not case.answerable and (
            case.expected_document is not None or case.expected_section is not None
        ):
            raise ValueError(
                f"{case.case_id}: unanswerable cases must not define a source"
            )
        cases.append(case)

    answerable_count = sum(case.answerable for case in cases)
    if answerable_count != 5:
        raise ValueError("Evaluation must contain 5 answerable and 3 unanswerable cases")
    return cases


def score_case(
    case: EvalCase,
    retrieval: RetrievalResult,
    response: QuestionResponse,
) -> CaseResult:
    retrieved_sources = {
        (chunk.document_title, chunk.section) for chunk in retrieval.chunks
    }
    cited_sources = {
        (citation.document, citation.section) for citation in response.citations
    }

    if case.answerable:
        expected_source = (case.expected_document, case.expected_section)
        return CaseResult(
            case=case,
            retrieval_hit=expected_source in retrieved_sources,
            citation_accurate=(
                bool(cited_sources)
                and expected_source in cited_sources
                and cited_sources.issubset(retrieved_sources)
            ),
            refusal_accurate=None,
            answer_succeeded=(
                not response.abstained
                and bool(response.answer.strip())
                and bool(response.citations)
            ),
        )

    return CaseResult(
        case=case,
        retrieval_hit=None,
        citation_accurate=None,
        refusal_accurate=response.abstained,
        answer_succeeded=None,
    )


def run_evaluation(
    cases: list[EvalCase],
    session: Session,
    embed: EmbeddingFunction,
    generate: AnswerFunction,
    min_similarity: float,
) -> EvaluationSummary:
    results: list[CaseResult] = []
    for case in cases:
        retrieval = retrieve_chunks(
            session,
            case.question,
            embed,
            min_similarity,
        )
        response = answer_question(case.question, retrieval, generate)
        result = score_case(case, retrieval, response)
        results.append(result)
        print(f"[{_status(result.passed)}] {case.case_id}")
        if case.answerable:
            print(f"  retrieval hit: {_status(result.retrieval_hit)}")
            print(f"  citation accurate: {_status(result.citation_accurate)}")
            print(f"  answer succeeded: {_status(result.answer_succeeded)}")
        else:
            print(f"  refusal accurate: {_status(result.refusal_accurate)}")

    summary = EvaluationSummary(
        results=results,
        retrieval_hits=sum(result.retrieval_hit is True for result in results),
        citation_hits=sum(result.citation_accurate is True for result in results),
        refusal_hits=sum(result.refusal_accurate is True for result in results),
        answer_successes=sum(result.answer_succeeded is True for result in results),
    )
    print("\nTotals")
    _print_metric("Retrieval hit rate", summary.retrieval_hits, 5)
    _print_metric("Citation accuracy", summary.citation_hits, 5)
    _print_metric("Refusal accuracy", summary.refusal_hits, 3)
    _print_metric("Answer success rate", summary.answer_successes, 5)
    return summary


def _status(value: bool | None) -> str:
    if value is None:
        return "N/A"
    return "PASS" if value else "FAIL"


def _print_metric(label: str, hits: int, total: int) -> None:
    print(f"{label}: {hits}/{total} ({hits / total:.0%})")


def main() -> int:
    settings = get_settings()
    embed = build_embedding_function(settings)
    generate = build_answer_function(settings)
    with get_session_factory()() as session:
        summary = run_evaluation(
            load_cases(),
            session,
            embed,
            generate,
            settings.retrieval_min_similarity,
        )
    return 0 if summary.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
