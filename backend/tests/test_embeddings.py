from types import SimpleNamespace

from app.common.config import Settings
from app.common.embeddings import build_embedding_function


class EmbeddingsStub:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.0] * 1024)]
        )


def test_embedding_request_uses_configured_model_and_dimensions(monkeypatch) -> None:
    embeddings = EmbeddingsStub()
    client = SimpleNamespace(embeddings=embeddings)
    monkeypatch.setattr(
        "app.common.embeddings.OpenAI",
        lambda api_key: client,
    )
    settings = Settings(
        openai_api_key="test-key",
        openai_synthesis_model="gpt-5.6-luna",
        openai_embedding_model="text-embedding-3-large",
        openai_embedding_dimensions=1024,
        database_url="postgresql+psycopg://test:test@localhost/test",
        _env_file=None,
    )

    embedding = build_embedding_function(settings)("Policy evidence")

    assert len(embedding) == 1024
    assert embeddings.calls == [
        {
            "input": "Policy evidence",
            "model": "text-embedding-3-large",
            "dimensions": 1024,
        }
    ]
