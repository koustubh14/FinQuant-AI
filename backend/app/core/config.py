import os
from pathlib import Path
from tempfile import gettempdir
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # Optional hosted LLM (STRICT ZERO-COST: disabled by default; never called unless verified free)
    siliconflow_api_key: str = Field(default="", validation_alias="SILICONFLOW_API_KEY")
    siliconflow_base_url: str = Field(
        default="https://api.siliconflow.com/v1",
        validation_alias="SILICONFLOW_BASE_URL",
    )
    siliconflow_model: str = Field(
        default="Qwen/Qwen3-8B",
        validation_alias="SILICONFLOW_MODEL",
    )
    siliconflow_verified_free: bool = Field(
        default=False,
        validation_alias="FINQUANT_SILICONFLOW_VERIFIED_FREE",
    )
    siliconflow_timeout_seconds: float = Field(
        default=25.0, ge=1.0, le=120.0, validation_alias="SILICONFLOW_TIMEOUT_SECONDS"
    )
    siliconflow_max_retries: int = Field(
        default=2, ge=0, le=5, validation_alias="SILICONFLOW_MAX_RETRIES"
    )
    data_dir: Path = Field(default=ROOT / "data", validation_alias="FINQUANT_DATA_DIR")
    rag_index_path: Path = Field(
        default=ROOT / "backend" / "app" / "rag" / "data" / "rag_index.json",
        validation_alias="FINQUANT_RAG_INDEX_PATH",
    )
    rag_faiss_dir: Path = Field(
        default=ROOT / "data" / "faiss_index",
        validation_alias="FINQUANT_RAG_FAISS_DIR",
    )
    rag_dense_model: str = Field(
        default="BAAI/bge-small-en-v1.5",
        validation_alias="FINQUANT_RAG_DENSE_MODEL",
    )
    rag_reranker_model: str = Field(
        default="cross-encoder/ms-marco-MiniLM-L-6-v2",
        validation_alias="FINQUANT_RAG_RERANKER_MODEL",
    )
    rag_enable_neural_reranker: bool = Field(
        default=True,
        validation_alias="FINQUANT_RAG_ENABLE_NEURAL_RERANKER",
    )
    rag_retrieval_strategy: Literal[
        "bm25", "tfidf", "dense", "hybrid", "rrf", "rrf_mmr", "rrf_reranked"
    ] = Field(
        default="rrf_reranked",
        validation_alias="FINQUANT_RAG_STRATEGY",
    )
    rag_mmr_lambda: float = Field(
        default=0.7, ge=0.0, le=1.0, validation_alias="FINQUANT_RAG_MMR_LAMBDA"
    )
    rag_candidate_k: int = Field(default=20, ge=5, le=50)
    rag_top_k_default: int = 5
    rag_min_score: float = 0.08
    rag_enable_llm: bool = Field(default=False, validation_alias="FINQUANT_RAG_ENABLE_LLM")
    vercel: bool = False
    persistence_enabled: bool = Field(default=True, validation_alias="FINQUANT_PERSISTENCE_ENABLED")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="FINQUANT_CORS_ORIGINS",
    )

    @model_validator(mode="after")
    def serverless_storage(self):
        if self.vercel:
            # Vercel's deployment filesystem is read-only; /tmp is ephemeral.
            self.data_dir = Path(gettempdir()) / "finquant-ai"
            self.persistence_enabled = False
        return self


settings = Settings()


def is_vercel_runtime() -> bool:
    """Single source of truth for detecting Vercel serverless execution."""
    return bool(settings.vercel or os.getenv("VERCEL"))
