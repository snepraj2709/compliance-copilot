from collections.abc import Callable

from openai import OpenAI

from app.common.config import Settings


EmbeddingFunction = Callable[[str], list[float]]


def build_embedding_function(settings: Settings) -> EmbeddingFunction:
    client = OpenAI(api_key=settings.openai_api_key.get_secret_value())

    def embed(text: str) -> list[float]:
        response = client.embeddings.create(
            input=text,
            model=settings.openai_embedding_model,
            dimensions=settings.openai_embedding_dimensions,
        )
        embedding = response.data[0].embedding
        if len(embedding) != settings.openai_embedding_dimensions:
            raise RuntimeError(
                "OpenAI returned an embedding with an unexpected number of dimensions"
            )
        return embedding

    return embed
