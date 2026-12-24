"""FastAPI entrypoint with structured JSON observability middleware."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import approve, brief, health, ingest, intel, live, query
from app.config import get_settings
from app.core.logger import configure_logging, get_logger, init_telemetry, log_event
from app.services import get_services

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    services = get_services()
    log_event(
        logger,
        "platform_startup",
        version=__version__,
        vector_backend=services.retriever.backend_name,
        indexed_chunks=services.retriever.count_chunks(),
        claims_count=services.ledger.count_claims(),
    )
    yield
    log_event(logger, "platform_shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Financial Market Intelligence: Narrative Drift & Contradiction Radar",
        description=(
            "Bi-temporal Hybrid RAG + SQLite Claim Ledger + Adversarial Bull/Bear Brief "
            "+ Divergence-Gated FastMCP Server."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        # Allow Vercel preview & production deployments cleanly
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-Id"],
    )

    @app.middleware("http")
    async def observability_middleware(request: Request, call_next) -> Response:
        incoming_trace = request.headers.get("x-trace-id")
        snap = init_telemetry(trace_id=incoming_trace, endpoint=request.url.path)
        t0 = time.perf_counter()
        response = await call_next(request)
        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        response.headers["X-Trace-Id"] = snap.trace_id
        log_event(
            logger,
            "http_request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            total_latency_ms=total_ms,
            retrieval_latency_ms=snap.retrieval_latency_ms,
            llm_latency_ms=snap.llm_latency_ms,
            prompt_tokens=snap.prompt_tokens,
            completion_tokens=snap.completion_tokens,
            estimated_cost_usd=snap.estimated_cost_usd,
            guardrail_status=snap.guardrail_status,
        )
        return response

    app.include_router(health.router)
    app.include_router(ingest.router)
    app.include_router(query.router)
    app.include_router(brief.router)
    app.include_router(approve.router)
    app.include_router(live.router)
    app.include_router(intel.router)

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_dashboard():
        index_file = static_dir / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file), media_type="text/html")
        return HTMLResponse("<h1>Narrative Drift &amp; Contradiction Radar API</h1>")

    return app


app = create_app()
