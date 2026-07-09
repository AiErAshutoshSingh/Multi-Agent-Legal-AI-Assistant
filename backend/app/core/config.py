"""
LegalMind AI – Core Application Settings
Uses Pydantic Settings for type-safe, validated configuration.
"""

from functools import lru_cache
from typing import List, Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration for LegalMind AI.
    All values are loaded from environment variables or .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── App ─────────────────────────────────────────────────
    app_name: str = Field(default="LegalMind AI")
    app_env: str = Field(default="development")
    app_version: str = Field(default="1.0.0")
    debug: bool = Field(default=False)
    secret_key: str = Field(default="change-me-in-production-32-chars!!")
    allowed_origins: str = Field(default="http://localhost:5173")

    @property
    def origins_list(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",")]

    # ─── Server ──────────────────────────────────────────────
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    workers: int = Field(default=1)

    # ─── Database ────────────────────────────────────────────
    database_url: str = Field(
        default="postgresql+asyncpg://legalmind:legalmind123@localhost:5432/legalmind_db"
    )
    database_pool_size: int = Field(default=10)
    database_max_overflow: int = Field(default=20)

    # ─── Redis ───────────────────────────────────────────────
    redis_url: str = Field(default="redis://localhost:6379/0")
    cache_ttl: int = Field(default=3600)

    # ─── JWT ─────────────────────────────────────────────────
    jwt_secret_key: str = Field(default="change-this-jwt-secret")
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expire_minutes: int = Field(default=30)
    jwt_refresh_token_expire_days: int = Field(default=7)

    # ─── Groq ────────────────────────────────────────────────
    groq_api_key: str = Field(default="")
    groq_primary_model: str = Field(default="llama-3.3-70b-versatile")
    groq_reasoning_model: str = Field(default="deepseek-r1-distill-llama-70b")
    groq_max_tokens: int = Field(default=8192)
    groq_temperature: float = Field(default=0.1)
    groq_stream: bool = Field(default=True)

    # ─── LangSmith ───────────────────────────────────────────
    langsmith_api_key: str = Field(default="")
    langsmith_project: str = Field(default="legalmind-ai")
    langsmith_tracing_v2: bool = Field(default=True)
    langchain_endpoint: str = Field(default="https://api.smith.langchain.com")

    # ─── ChromaDB ────────────────────────────────────────────
    chroma_host: str = Field(default="localhost")
    chroma_port: int = Field(default=8001)
    chroma_collection_name: str = Field(default="legal_knowledge_base")
    chroma_persist_dir: str = Field(default="./chroma_data")

    # ─── Embeddings ──────────────────────────────────────────
    embedding_model: str = Field(default="BAAI/bge-large-en-v1.5")
    embedding_device: str = Field(default="cpu")
    embedding_batch_size: int = Field(default=32)

    # ─── File Upload ─────────────────────────────────────────
    upload_dir: str = Field(default="./uploads")
    max_file_size_mb: int = Field(default=50)
    allowed_file_types: str = Field(default="pdf,docx,txt,png,jpg,jpeg,tiff")

    @property
    def allowed_extensions(self) -> List[str]:
        return [e.strip() for e in self.allowed_file_types.split(",")]

    # ─── OCR ─────────────────────────────────────────────────
    ocr_engine: str = Field(default="pytesseract")
    tesseract_cmd: str = Field(default="/usr/bin/tesseract")

    # ─── LlamaIndex ──────────────────────────────────────────
    llama_index_chunk_size: int = Field(default=512)
    llama_index_chunk_overlap: int = Field(default=64)
    llama_index_top_k: int = Field(default=5)

    # ─── Rate Limiting ───────────────────────────────────────
    rate_limit_per_minute: int = Field(default=60)
    rate_limit_per_hour: int = Field(default=500)

    # ─── Logging ─────────────────────────────────────────────
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="json")
    log_file: str = Field(default="./logs/legalmind.log")

    @field_validator("app_env")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"development", "staging", "production", "testing"}
        if v not in allowed:
            raise ValueError(f"app_env must be one of {allowed}")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


@lru_cache()
def get_settings() -> Settings:
    """
    Returns a cached Settings instance.
    Use this as a FastAPI dependency: Depends(get_settings)
    """
    return Settings()


# Module-level settings instance for non-DI usage
settings: Settings = get_settings()
