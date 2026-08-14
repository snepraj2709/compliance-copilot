import pytest
from pydantic import ValidationError

from app.common.config import Settings


REQUIRED_ENVIRONMENT_VARIABLES = (
    "OPENAI_API_KEY",
    "OPENAI_SYNTHESIS_MODEL",
    "OPENAI_EMBEDDING_MODEL",
    "OPENAI_EMBEDDING_DIMENSIONS",
    "DATABASE_URL",
)


def test_required_settings_are_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in REQUIRED_ENVIRONMENT_VARIABLES:
        monkeypatch.delenv(variable, raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_embedding_dimensions_are_fixed_at_1024() -> None:
    with pytest.raises(ValidationError):
        Settings(
            openai_api_key="test-key",
            openai_synthesis_model="gpt-5.6-luna",
            openai_embedding_model="text-embedding-3-large",
            openai_embedding_dimensions=1536,
            database_url="postgresql+psycopg://test:test@localhost/test",
            _env_file=None,
        )


def test_retrieval_similarity_must_be_a_cosine_similarity() -> None:
    with pytest.raises(ValidationError):
        Settings(
            openai_api_key="test-key",
            openai_synthesis_model="gpt-5.6-luna",
            openai_embedding_model="text-embedding-3-large",
            openai_embedding_dimensions=1024,
            database_url="postgresql+psycopg://test:test@localhost/test",
            retrieval_min_similarity=1.1,
            _env_file=None,
        )
