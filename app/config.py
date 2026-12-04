"""Application configuration.

Single source of config for the whole app. Values come from (highest priority first):
real environment variables -> `.env` file -> defaults below. Values are type-checked
at startup so bad config fails fast instead of mid-request.

Usage:
    from app.config import get_settings
    settings = get_settings()
"""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REQUIRED_DB_SCHEME = "postgresql+psycopg://"


class Settings(BaseSettings):
    """Typed, validated settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env also holds POSTGRES_* for docker-compose; app ignores them
    )

    # --- App ---
    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- Database ---
    database_url: str  # required, no default

    # --- Claude API ---
    anthropic_api_key: SecretStr  # required, masked when printed
    claude_model: str = "claude-haiku-5-5"
    claude_max_tokens: int = Field(default=1024, gt=0)
    claude_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    claude_timeout_seconds: float = Field(default=30.0, gt=0)

    # --- Local models ---
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = Field(default=384, gt=0)
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # --- Chunking + retrieval ---
    chunk_size_tokens: int = Field(default=350, gt=0)
    chunk_overlap_tokens: int = Field(default=50, ge=0)
    vector_top_k: int = Field(default=20, gt=0)
    keyword_top_k: int = Field(default=20, gt=0)
    rerank_top_k: int = Field(default=5, gt=0)
    refusal_threshold: float = 0.0

    # --- API service ---
    api_key: SecretStr  # required
    rate_limit_per_minute: int = Field(default=30, gt=0)
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:8501"]

    @field_validator("database_url")
    @classmethod
    def _check_db_driver(cls, value: str) -> str:
        if not value.startswith(REQUIRED_DB_SCHEME):
            raise ValueError(
                f"DATABASE_URL must start with '{REQUIRED_DB_SCHEME}' (psycopg 3 driver)"
            )
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Turn 'a,b' from the env into ['a', 'b']."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_chunking(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_SIZE_TOKENS")
        return self


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them (also easy to override in tests)."""
    return Settings()  # type: ignore[call-arg]  # required fields come from env, not args
