import json
import logging
import threading
import time
from functools import lru_cache
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.commercial.api import router as commercial_router
from app.core.config import settings
from app.core.exceptions import AnalysisError
from app.data.market_data import YahooProvider
from app.financial.api import router as financial_router
from app.forecast_integrity.api import router as forecast_router
from app.forecasting.models import MODELS
from app.markets.api import router as markets_router
from app.platform.api import router as platform_router
from app.rag.schemas import RAGAskRequest, RAGAskResponse
from app.rag.service import FinancialRAGService
from app.research.api import router as research_router
from app.risk_intelligence.api import router as risk_router
from app.schemas.analysis import AnalysisResult, AnalyzeRequest
from app.securities.api import router as securities_router
from app.services.analysis import analyze
from app.services.storage import AnalysisStore

logger = logging.getLogger("finquant")
logging.basicConfig(level=logging.INFO, format="%(message)s")
app = FastAPI(
    title="FinQuant AI",
    version=__version__,
    description="Quantitative research with optional AI interpretation.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(research_router)
app.include_router(financial_router)
app.include_router(forecast_router)
app.include_router(risk_router)
app.include_router(platform_router)
app.include_router(markets_router)
app.include_router(securities_router)
app.include_router(commercial_router)
capacity = threading.BoundedSemaphore(4)


@lru_cache
def provider():
    return YahooProvider()


@lru_cache
def store():
    if not settings.persistence_enabled:
        return None
    return AnalysisStore(settings.data_dir / "analyses.sqlite3")


@lru_cache
def rag_service():
    return FinancialRAGService(settings)


@app.middleware("http")
async def request_log(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "seconds": round(time.perf_counter() - start, 4),
            }
        )
    )
    return response


@app.exception_handler(AnalysisError)
async def analysis_error(request: Request, exc: AnalysisError):
    return JSONResponse(
        status_code=exc.status, content={"error": {"code": exc.code, "message": str(exc)}}
    )


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    logger.error(json.dumps({"event": "unexpected_error", "type": type(exc).__name__}))
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Analysis failed unexpectedly. Check server logs; no partial result was saved.",
            }
        },
    )


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "FinQuant AI",
        "version": __version__,
        "ai_configured": bool(settings.gemini_api_key),
        "persistence_enabled": settings.persistence_enabled,
    }


@app.get("/api/ready")
def ready():
    from app.platform.report_engine import get_runtime_capabilities
    from app.securities.store import DEFAULT_SECURITY_MASTER_PATH

    caps = get_runtime_capabilities()
    facts_ok = bool(caps["artifacts_present"].get("facts_snapshot_json"))
    artifacts = dict(caps["artifacts_present"])
    artifacts["security_master_json"] = DEFAULT_SECURITY_MASTER_PATH.exists()
    return {
        "ready": facts_ok,
        "status": "ready" if facts_ok else "degraded",
        "runtime_environment": caps["runtime_environment"],
        "persistence_enabled": caps["persistence_enabled"],
        "review_auth_mode": caps["review_auth_mode"],
        "artifacts_present": artifacts,
    }


@app.get("/api/models")
def models():
    return MODELS


@app.get("/api/methodology")
def methodology():
    return {
        "annualization": 252,
        "price_basis": "Adjusted close; raw OHLCV retained separately",
        "risk": "Daily 95% historical loss VaR and tail-mean ES; sample volatility; geometric annual return",
        "forecast": "Full-horizon expanding folds; earlier validation selects; separate holdout reports",
        "recommendation": "Equal-weight deterministic votes; score ≥0.4 BUY, ≤-0.4 SELL, otherwise HOLD",
        "confidence": "Signal agreement, not a probability",
        "ai": "Optional narrative; cannot modify numeric fields",
    }


@app.post("/api/analyze", response_model=AnalysisResult)
def run_analysis(request: AnalyzeRequest, market=Depends(provider), database=Depends(store)):
    if not capacity.acquire(blocking=False):
        raise AnalysisError("Analysis capacity reached. Retry shortly.", "busy", 429)
    try:
        result = analyze(request, market, settings)
        json.dumps(result.model_dump(mode="json"), allow_nan=False)
        if database is None:
            result.warnings.append(
                "Saved analyses are disabled on this deployment. Download the run JSON to keep it; "
                "reloading this page will not restore the result."
            )
        else:
            try:
                result.snapshot_saved = True
                database.save(result)
            except Exception:
                result.snapshot_saved = False
                result.warnings.append(
                    "Persistence unavailable. Download this result now; retrieval by ID is unavailable."
                )
        return result
    except (ValueError, ArithmeticError) as exc:
        raise AnalysisError(
            "Numerical analysis is undefined for this history. Review the data quality and requested horizon.",
            "numerical_error",
        ) from exc
    finally:
        capacity.release()


@app.get("/api/analysis/{analysis_id}", response_model=AnalysisResult)
def saved_analysis(analysis_id: UUID, database=Depends(store)):
    if database is None:
        raise AnalysisError(
            "Saved analyses are disabled on this deployment. Run a new analysis or use your downloaded JSON.",
            "persistence_disabled",
            503,
        )
    result = database.get(str(analysis_id))
    if result is None:
        raise AnalysisError("Analysis ID not found.", "not_found", 404)
    return result


@app.get("/api/rag/status")
def rag_status(rag=Depends(rag_service)):
    return {
        "ready": rag.store.ready,
        "zero_cost_compliant": True,
        "mode": "siliconflow_llm" if rag.hosted_llm_allowed else "extractive",
        "hosted_llm_enabled": rag.hosted_llm_allowed,
        "siliconflow_verified_free": settings.siliconflow_verified_free,
        "llm_provider": "siliconflow",
        "llm_configured": rag.llm.configured,
        "llm_model": settings.siliconflow_model,
        "requires_api_key_for_llm": True,
        "dense_index_ready": rag.dense_store.load(),
        "dense_model": rag.dense_store.model_name,
        "reranker_model": settings.rag_reranker_model,
        "neural_reranker_enabled": settings.rag_enable_neural_reranker,
        "default_strategy": settings.rag_retrieval_strategy,
        "available_strategies": [
            "bm25",
            "tfidf",
            "dense",
            "hybrid",
            "rrf",
            "rrf_mmr",
            "rrf_reranked",
        ],
        "available_tickers": rag.store.available_tickers(),
        "index_version": rag.store.index_version,
        "backend": rag.store.backend_name,
        "chunk_count": len(rag.store.chunks),
    }


@app.post("/api/rag/ask", response_model=RAGAskResponse)
def ask_rag(request: RAGAskRequest, rag=Depends(rag_service)):
    return rag.ask(request)
