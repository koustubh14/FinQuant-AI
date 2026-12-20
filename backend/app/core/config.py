from pathlib import Path
from tempfile import gettempdir

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = Field(
        default=768, ge=128, le=3072, validation_alias="GEMINI_EMBEDDING_DIMENSIONS"
    )
    data_dir: Path = Field(default=ROOT / "data", validation_alias="FINQUANT_DATA_DIR")
    rag_index_path: Path = Field(
        default=ROOT / "backend" / "app" / "rag" / "data" / "rag_index.json",
        validation_alias="FINQUANT_RAG_INDEX_PATH",
    )
    rag_chroma_dir: Path = Field(
        default=ROOT / "data" / "chroma",
        validation_alias="FINQUANT_RAG_CHROMA_DIR",
    )
    rag_top_k_default: int = 5
    rag_min_score: float = 0.25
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
