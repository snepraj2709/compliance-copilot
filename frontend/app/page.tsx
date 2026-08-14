"use client";

import { FormEvent, useState } from "react";

type Citation = {
  document: string;
  section: string;
  page: number;
  quote: string;
};

type QuestionResponse = {
  answer: string;
  citations: Citation[];
  confidence: "high" | "medium" | "low";
  abstained: boolean;
  abstain_reason: "INSUFFICIENT_EVIDENCE" | null;
};

const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function Home() {
  const [question, setQuestion] = useState("");
  const [response, setResponse] = useState<QuestionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || loading) return;

    setLoading(true);
    setError(null);
    setResponse(null);

    try {
      const apiResponse = await fetch(`${apiBaseUrl}/api/questions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmedQuestion }),
      });
      if (!apiResponse.ok) {
        throw new Error("Question request failed");
      }
      setResponse((await apiResponse.json()) as QuestionResponse);
    } catch {
      setError("The service could not answer right now. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <section className="query-panel">
        <p className="eyebrow">Policy Q&amp;A</p>
        <h1>Compliance Copilot</h1>
        <p className="intro">
          Ask a question about the selected Northwind policy documents. Answers
          include the exact source sections used.
        </p>

        <form onSubmit={submitQuestion}>
          <label htmlFor="question">Your question</label>
          <textarea
            id="question"
            name="question"
            rows={4}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="What is the incident reporting deadline?"
            disabled={loading}
          />
          <button type="submit" disabled={!question.trim() || loading}>
            {loading ? "Checking policies..." : "Ask question"}
          </button>
        </form>

        <div className="result-region" aria-live="polite">
          {error && <p className="error-message">{error}</p>}

          {response && (
            <article className={response.abstained ? "answer abstained" : "answer"}>
              <div className="answer-heading">
                <h2>{response.abstained ? "Not enough evidence" : "Answer"}</h2>
                <span className={`confidence confidence-${response.confidence}`}>
                  {response.confidence} confidence
                </span>
              </div>
              <p>{response.answer}</p>

              {response.citations.length > 0 && (
                <div className="citations">
                  <h3>Sources</h3>
                  {response.citations.map((citation, index) => (
                    <blockquote key={`${citation.document}-${citation.section}-${index}`}>
                      <p>{citation.quote}</p>
                      <footer>
                        {citation.document} · {citation.section} · page {citation.page}
                      </footer>
                    </blockquote>
                  ))}
                </div>
              )}
            </article>
          )}
        </div>
      </section>
    </main>
  );
}
