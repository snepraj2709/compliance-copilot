from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr = Field(min_length=1)
    openai_synthesis_model: str = Field(min_length=1)
    openai_embedding_model: str = Field(min_length=1)
    openai_embedding_dimensions: int = Field(ge=1024, le=1024)
    database_url: SecretStr = Field(min_length=1)
    cors_allowed_origins: str = "http://localhost:3000"
    retrieval_min_similarity: float = Field(default=0.3, ge=-1.0, le=1.0)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
