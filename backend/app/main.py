"""
LegalMind AI – FastAPI Main Application
Entry point: wires together all routers, middleware, lifespan events.
"""

import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.api.v1 import auth, chat, documents, analytics
from app.core.config import settings
from app.core.database import close_db, init_db
from app.core.logging import get_logger, setup_logging
from app.middleware.middleware import (
    PromptInjectionProtectionMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)

# Set up LangSmith tracing
if settings.langsmith_api_key:
    os.environ["LANGCHAIN_TRACING_V2"] = str(settings.langsmith_tracing_v2).lower()
    os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    os.environ["LANGCHAIN_ENDPOINT"] = settings.langchain_endpoint


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """
    Application lifespan handler.
    Runs startup tasks before the app begins accepting requests,
    and cleanup tasks on shutdown.
    """
    # ── Startup ────────────────────────────────────────────
    setup_logging()
    logger = get_logger(__name__)
    logger.info(
        "Starting LegalMind AI",
        version=settings.app_version,
        env=settings.app_env,
    )

    # Initialize database (create tables)
    await init_db()
    logger.info("Database initialized")

    # Pre-compile the agent graph
    from app.agents.graph import get_legal_graph
    get_legal_graph()
    logger.info("LangGraph agent graph compiled")

    # Index seed documents if available
    try:
        from app.rag.indexer import index_seed_documents
        await index_seed_documents()
    except Exception as exc:
        logger.warning("Seed document indexing skipped", error=str(exc))

    logger.info("LegalMind AI ready to serve requests")
    yield

    # ── Shutdown ───────────────────────────────────────────
    logger.info("Shutting down LegalMind AI")
    await close_db()
    logger.info("Shutdown complete")


# ─── Rate Limiter ────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address, default_limits=[f"{settings.rate_limit_per_minute}/minute"])

# ─── FastAPI App ─────────────────────────────────────────────
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="""
## LegalMind AI – Multi-Agent Legal Assistant API

A production-ready AI Legal Assistant API powered by:
- **LangGraph** – Multi-agent orchestration
- **LlamaIndex** – Legal RAG system
- **Groq API** – Ultra-fast LLM inference
- **LangSmith** – Full observability

### Features
- 🤖 7 specialized AI agents (Router, Legal Expert, Research, Document Analysis, Drafting, Citation, Memory)
- 📚 RAG over Indian legal corpus (BNS, IPC, CrPC, Constitution, etc.)
- 📄 Document upload with OCR and analysis
- ⚡ Streaming responses via SSE
- 🔐 JWT authentication with RBAC
    """,
    docs_url="/api/docs" if not settings.is_production else None,
    redoc_url="/api/redoc" if not settings.is_production else None,
    openapi_url="/api/openapi.json" if not settings.is_production else None,
    lifespan=lifespan,
)

# ─── Rate Limiting ───────────────────────────────────────────
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# ─── CORS ────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Response-Time"],
)

# ─── Custom Middleware (order matters: applied in reverse) ────
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(PromptInjectionProtectionMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# ─── API Routers ─────────────────────────────────────────────
API_PREFIX = "/api/v1"

app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(chat.router, prefix=API_PREFIX)
app.include_router(documents.router, prefix=API_PREFIX)
app.include_router(analytics.router, prefix=API_PREFIX)


# ─── Health & Status Endpoints ───────────────────────────────

@app.get("/", tags=["Root"])
async def root() -> dict:
    """Root endpoint – confirms the API is running."""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "operational",
        "docs": "/api/docs",
    }


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    """
    Health check endpoint.
    Used by Docker, Nginx, and load balancers.
    """
    from app.core.database import engine

    db_status = "ok"
    try:
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
    except Exception:
        db_status = "unavailable"

    return {
        "status": "healthy" if db_status == "ok" else "degraded",
        "services": {
            "api": "ok",
            "database": db_status,
        },
        "version": settings.app_version,
        "env": settings.app_env,
    }


@app.get("/api/v1/agents/capabilities", tags=["Agents"])
async def get_agent_capabilities() -> dict:
    """List all available agents and their capabilities."""
    return {
        "agents": [
            {
                "id": "legal_expert",
                "name": "Legal Expert Agent",
                "description": "Answers legal questions, interprets laws, explains judgments",
                "capabilities": ["legal_qa", "law_interpretation", "case_analysis"],
            },
            {
                "id": "research",
                "name": "Research Agent",
                "description": "Searches legal knowledge base using RAG",
                "capabilities": ["case_law_search", "statute_retrieval", "precedent_analysis"],
            },
            {
                "id": "document_analysis",
                "name": "Document Analysis Agent",
                "description": "Analyzes uploaded legal documents",
                "capabilities": ["clause_extraction", "risk_detection", "compliance_check"],
            },
            {
                "id": "drafting",
                "name": "Drafting Agent",
                "description": "Drafts legal documents",
                "capabilities": ["notice_drafting", "contract_drafting", "petition_drafting"],
            },
            {
                "id": "citation",
                "name": "Citation Agent",
                "description": "Generates legal citations",
                "capabilities": ["citation_generation", "source_attribution"],
            },
            {
                "id": "memory",
                "name": "Memory Agent",
                "description": "Manages conversation context",
                "capabilities": ["context_management", "preference_tracking"],
            },
        ]
    }
