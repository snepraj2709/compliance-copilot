import sys
from pathlib import Path
from uuid import uuid4


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import evals.run as evaluation
from app.answering.service import ModelAnswer
from app.retrieval.service import RetrievalResult, RetrievedChunk


def test_fixed_evaluation_has_required_case_mix_and_expected_sources() -> None:
    cases = evaluation.load_cases()

    assert len(cases) == 8
    assert sum(case.answerable for case in cases) == 5
    assert sum(not case.answerable for case in cases) == 3
    assert all(
        case.expected_document and case.expected_section
        for case in cases
        if case.answerable
    )
    assert all(
        case.expected_document is None and case.expected_section is None
        for case in cases
        if not case.answerable
    )


def test_evaluation_runs_retrieval_and_answer_path_with_mocked_calls(
    monkeypatch,
) -> None:
    cases = evaluation.load_cases()
    chunks_by_question: dict[str, RetrievedChunk] = {}
    for case in cases:
        chunks_by_question[case.question] = RetrievedChunk(
            chunk_id=uuid4(),
            document_title=(
                case.expected_document if case.answerable else "Unrelated Policy"
            ),
            section=case.expected_section if case.answerable else "Scope",
            page_number=1,
            text="Stored evidence from the selected corpus.",
            relevance=0.9,
        )

    embedding_calls: list[str] = []

    def retrieve(session, question, embed, min_similarity):
        embed(question)
        return RetrievalResult(
            chunks=[chunks_by_question[question]],
            insufficient_evidence=False,
        )

    monkeypatch.setattr(evaluation, "retrieve_chunks", retrieve)
    answer_calls: list[str] = []

    def generate(question, chunks):
        answer_calls.append(question)
        case = next(case for case in cases if case.question == question)
        if not case.answerable:
            return ModelAnswer(
                answer="",
                cited_chunk_ids=[],
                confidence="low",
                insufficient_evidence=True,
            )
        return ModelAnswer(
            answer="Supported answer.",
            cited_chunk_ids=[str(chunks[0].chunk_id)],
            confidence="high",
            insufficient_evidence=False,
        )

    summary = evaluation.run_evaluation(
        cases,
        object(),
        lambda question: embedding_calls.append(question) or [0.0] * 1024,
        generate,
        0.3,
    )

    assert summary.passed
    assert summary.retrieval_hits == 5
    assert summary.citation_hits == 5
    assert summary.refusal_hits == 3
    assert summary.answer_successes == 5
    assert embedding_calls == [case.question for case in cases]
    assert answer_calls == [case.question for case in cases]
