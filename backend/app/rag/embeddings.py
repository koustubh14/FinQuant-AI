"""Gemini Embeddings REST client with strict error handling and no synthetic fallbacks."""

import time
from typing import Literal

import httpx

from app.core.config import Settings

TaskType = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]


class EmbeddingError(RuntimeError):
    """Raised when embedding generation cannot complete safely."""

    def __init__(self, message: str, code: str = "embedding_error", status: int = 502):
        super().__init__(message)
        self.code = code
        self.status = status


class GeminiEmbedder:
    """Calls Gemini Developer API `embedContent` using `x-goog-api-key` header only."""

    def __init__(
        self,
        config: Settings,
        *,
        timeout: float = 20.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.5,
    ):
        self.api_key = config.gemini_api_key
        self.model = config.gemini_embedding_model
        self.dimensions = config.gemini_embedding_dimensions
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def _endpoint(self) -> str:
        return f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent"

    def embed_text(
        self,
        text: str,
        *,
        task_type: TaskType,
        title: str | None = None,
    ) -> list[float]:
        """Generate a dense embedding vector for a single text input."""
        if not self.configured:
            raise EmbeddingError(
                "GEMINI_API_KEY is not configured for embeddings.",
                code="unconfigured",
                status=503,
            )
        cleaned = text.strip()
        if not cleaned:
            raise EmbeddingError("Cannot embed empty text.", code="invalid_input", status=422)

        payload: dict = {
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": cleaned}]},
            "taskType": task_type,
            "outputDimensionality": self.dimensions,
        }
        if title and task_type == "RETRIEVAL_DOCUMENT":
            payload["title"] = title[:200]

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = httpx.post(
                    self._endpoint(),
                    headers={
                        "x-goog-api-key": self.api_key,
                        "Content-Type": "application/json",
                    },
                    timeout=self.timeout,
                    json=payload,
                )
                if response.status_code == 429:
                    if attempt < self.max_retries:
                        time.sleep(self.backoff_seconds * (2**attempt))
                        continue
                    raise EmbeddingError(
                        "Embedding API rate limit exceeded. Retry shortly.",
                        code="rate_limited",
                        status=429,
                    )
                if response.status_code in {500, 502, 503, 504} and attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2**attempt))
                    continue
                response.raise_for_status()
                body = response.json()
                values = body.get("embedding", {}).get("values")
                if not isinstance(values, list) or not values:
                    raise EmbeddingError(
                        "Embedding API returned an empty or malformed vector.",
                        code="malformed_response",
                    )
                return [float(v) for v in values]
            except EmbeddingError:
                raise
            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2**attempt))
                    continue
                raise EmbeddingError(
                    "Embedding API request timed out.",
                    code="timeout",
                    status=504,
                ) from exc
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                raise EmbeddingError(
                    f"Embedding API returned HTTP {status}.",
                    code="upstream_error",
                    status=502,
                ) from exc
            except Exception as exc:
                last_error = exc
                raise EmbeddingError(
                    "Embedding provider unavailable.",
                    code="unavailable",
                    status=503,
                ) from exc

        raise EmbeddingError(
            "Embedding provider unavailable.",
            code="unavailable",
            status=503,
        ) from last_error

    def embed_documents(
        self,
        texts: list[str],
        *,
        titles: list[str] | None = None,
    ) -> list[list[float]]:
        """Embed a batch of document chunks sequentially with RETRIEVAL_DOCUMENT task type."""
        vectors: list[list[float]] = []
        for idx, text in enumerate(texts):
            title = titles[idx] if titles and idx < len(titles) else None
            vectors.append(self.embed_text(text, task_type="RETRIEVAL_DOCUMENT", title=title))
        return vectors

    def embed_query(self, question: str) -> list[float]:
        """Embed a user question with RETRIEVAL_QUERY task type."""
        return self.embed_text(question, task_type="RETRIEVAL_QUERY")
