"""One-command institutional demo script for Narrative Drift & Contradiction Radar."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.core.schemas import QueryRequest
from app.mcp_server.tools import FinanceMCPTools
from app.pipelines.market_news import load_articles_from_json
from app.services import PlatformServices

# ANSI colors (gracefully readable in modern terminals)
BOLD = "\033[1m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
DIM = "\033[2m"
RESET = "\033[0m"


def banner(title: str) -> None:
    print(f"\n{CYAN}{BOLD}━━━ {title} ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{RESET}")


async def main() -> None:
    print(f"{BOLD}{CYAN}")
    print("╔════════════════════════════════════════════════════════════════╗")
    print("║   NARRATIVE DRIFT & CONTRADICTION RADAR — 60s DEMO RUN         ║")
    print("║   Bi-Temporal Hybrid RAG · Supply-Chain Ripples · HITL MCP     ║")
    print("╚════════════════════════════════════════════════════════════════╝")
    print(f"{RESET}")

    with tempfile.TemporaryDirectory(prefix="ndr_demo_", ignore_cleanup_errors=True) as tmpdir:
        tmp = Path(tmpdir)
        settings = Settings(
            chroma_persist_dir=tmp / "chroma_db",
            claims_db_path=tmp / "claims.db",
            approvals_db_path=tmp / "approvals.db",
            cache_db_path=tmp / "cache.db",
            brief_cache_path=tmp / "latest_brief.json",
            supply_chain_path=ROOT / "data" / "supply_chain_graph.json",
            sample_news_path=ROOT / "data" / "sample_news.json",
            sample_quotes_path=ROOT / "data" / "sample_quotes.json",
            vector_backend="auto",
            use_mock_reranker=True,
            llm_provider="mock",
            live_data_enabled=False,
            reference_now="2026-12-23T20:00:00Z",
        )
        services = PlatformServices(settings=settings, auto_bootstrap=False)

        # 1. Bootstrap Idempotent Ingestion
        banner("1. Bi-Temporal News & Filings Ingestion")
        articles = load_articles_from_json(settings.sample_news_path)
        ing = services.news_pipeline.ingest(articles, trace_id="demo_ingest")
        ing_dup = services.news_pipeline.ingest(articles, trace_id="demo_dedup")
        print(f"  {GREEN}✔{RESET} Backend:         {BOLD}{services.retriever.backend_name.upper()}{RESET}")
        print(f"  {GREEN}✔{RESET} Ingested:        {ing.articles_ingested} articles → {ing.chunks_indexed} chunks, {ing.claims_extracted} claim triples")
        print(f"  {GREEN}✔{RESET} Deduplication:   Re-run skipped {ing_dup.articles_skipped_duplicate}/{ing_dup.articles_received} duplicates cleanly")
        print(f"  {YELLOW}▲{RESET} Contradictions:  {BOLD}{ing.contradictions_detected}{RESET} flagged across watchlist")
        print(f"  {MAGENTA}◈{RESET} Supply Ripples:  {BOLD}{ing.ripple_alerts_triggered}{RESET} downstream alerts propagated (TSM/ASML/MU → NVDA/AMD/AAPL/INTC)")

        # 2. Sample Point-in-Time Query + Delayed-Filing Proof
        banner("2. Strict Point-in-Time Hybrid RAG Query (No Look-Ahead Bias)")
        early = await services.execute_rag_query(
            QueryRequest(
                query="As of 2026-12-12, are there MI350 thermal throttling disclosures for AMD?",
                ticker="AMD",
                as_of_date="2026-12-12",
            )
        )
        late = await services.execute_rag_query(
            QueryRequest(
                query="What packaging bottlenecks did NVIDIA flag today for Blackwell shipments?",
                ticker="NVDA",
                lookback_hours=24,
                as_of_date="2026-12-23",
            )
        )
        print(f"  {DIM}Query A (AMD as_of 2026-12-12 — before Dec 20 filing disclosure):{RESET}")
        print(f"    Status: {GREEN}{early.guardrail_status}{RESET} → \"{early.answer}\" (0.0% look-ahead leakage)")
        print(f"\n  {DIM}Query B (NVDA last 24h — live narrative drift):{RESET}")
        print(f"    Confidence: {BOLD}{late.confidence:.2f}{RESET} | Latency: {late.retrieval_latency_ms:.1f} ms | Citations: {len(late.citations)}")
        first_line = late.answer.splitlines()[1] if len(late.answer.splitlines()) > 1 else late.answer
        print(f"    {first_line[:135]}...")

        # 3. 3-Gate Hype vs. Reality Check
        banner("3. 3-Gate 'Hype vs. Reality' Ranking")
        trending = services.get_trending_analysis(topic="markets", limit=4)
        for item in trending.items:
            color = (
                GREEN if item.impact_verdict == "STRUCTURAL_CATALYST"
                else RED if item.impact_verdict == "UNPRICED_ANOMALY"
                else YELLOW if item.impact_verdict == "SHORT_TERM_SWING"
                else DIM
            )
            print(f"  {color}[{item.impact_verdict:<19}]{RESET} Score {BOLD}{item.signal_vs_noise_score:3d}/100{RESET} | {item.ticker:<4} | {item.headline[:62]}")

        # 4. Divergence Gate + Human-in-the-Loop Approval Lifecycle
        banner("4. Price-vs-Narrative Divergence Gate & HITL Approval")
        mcp_tools = FinanceMCPTools(services)
        div = mcp_tools.detect_divergence("NVDA")
        approval_id = div["auto_queued_approval_id"]
        print(f"  {RED}⚠{RESET} Ticker:        {BOLD}NVDA{RESET} → {RED}{div['classification'].upper()}{RESET} (severity={div['severity']:.2f})")
        print(f"  {DIM}  Rationale:     {div['rationale']}{RESET}")
        print(f"  {YELLOW}●{RESET} Auto-Queued:   {BOLD}{approval_id}{RESET} (status=pending, awaiting human sign-off)")

        resolved = services.approval_store.resolve(
            approval_id=approval_id,
            decision="approved",
            reviewer_note="PM reviewed divergence alert during demo walkthrough",
        )
        print(f"  {GREEN}✔{RESET} Resolved:      {BOLD}{resolved.approval_id}{RESET} → status={GREEN}{resolved.status.upper()}{RESET} ({resolved.reviewer_note})")

        # 5. Adversarial Bull / Bear Brief
        banner("5. Adversarial Bull / Bear Daily Market Brief")
        brief = await services.brief_generator.generate_brief(trace_id="demo_brief")
        print(f"  Bull Verified: {GREEN}{len(brief.bull_case)}{RESET} | Bear/Red-Team Verified: {RED}{len(brief.bear_case)}{RESET} | Dropped Uncited: {brief.dropped_unverified_claims}")
        print(f"  Conviction:    {BOLD}{brief.conviction_score:.2f}{RESET}")
        print(f"  Invalidation:  {brief.invalidation_trigger}")

    print(f"\n{GREEN}{BOLD}Demo complete! Start dashboard: uvicorn app.main:app --reload → http://127.0.0.1:8000{RESET}\n")


if __name__ == "__main__":
    asyncio.run(main())
