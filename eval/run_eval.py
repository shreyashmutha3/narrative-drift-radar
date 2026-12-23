"""CLI runner executing eval/golden_dataset.jsonl and printing a Markdown scorecard."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.core.schemas import QueryRequest
from app.pipelines.market_news import load_articles_from_json
from app.retrieval.time_parser import parse_as_of_datetime, parse_query_filters
from app.services import PlatformServices
from eval.metrics import (
    citation_precision,
    faithfulness_score,
    hit_rate_at_k,
    mean_reciprocal_rank,
    percentile,
)


async def run_evaluation(dataset_path: Path | None = None) -> dict[str, float]:
    ds_path = dataset_path or (ROOT / "eval" / "golden_dataset.jsonl")
    records = [json.loads(line) for line in ds_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    with tempfile.TemporaryDirectory(prefix="ndr_eval_", ignore_cleanup_errors=True) as tmpdir:
        tmp = Path(tmpdir)
        settings = Settings(
            chroma_persist_dir=tmp / "chroma",
            claims_db_path=tmp / "claims.db",
            approvals_db_path=tmp / "approvals.db",
            brief_cache_path=tmp / "brief.json",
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
        articles = load_articles_from_json(settings.sample_news_path)
        services.news_pipeline.ingest(articles, trace_id="eval_bootstrap")
        from app.pipelines.market_news import compute_content_hash
        hash_by_article_id = {
            a.article_id: compute_content_hash(a.headline, a.body)
            for a in articles
            if a.article_id
        }

        hr5_scores: list[float] = []
        mrr_scores: list[float] = []
        faith_scores: list[float] = []
        cite_prec_scores: list[float] = []
        contradiction_hits: list[float] = []
        leakage_violations = 0
        pit_cases = 0
        latencies_ms: list[float] = []
        costs_usd: list[float] = []
        refusal_correct = 0
        refusal_total = 0

        details: list[str] = []

        for row in records:
            req = QueryRequest(
                query=row["query"],
                ticker=row.get("ticker"),
                lookback_hours=row.get("lookback_hours"),
                as_of_date=row.get("as_of_date"),
                top_k=5,
            )
            now = settings.get_now()
            parsed = parse_query_filters(
                query=req.query,
                now=now,
                explicit_ticker=req.ticker,
                explicit_lookback_hours=req.lookback_hours,
                explicit_as_of_date=req.as_of_date,
            )
            retrieved = services.retriever.retrieve(parsed=parsed, reference_now=now, top_k_final=5)
            retrieved_ids = list(dict.fromkeys(r.chunk.article_id for r in retrieved))

            t0 = time.perf_counter()
            resp = await services.execute_rag_query(req, trace_id=f"eval_{row['id']}")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)
            costs_usd.append(resp.estimated_cost_usd)

            # Leakage check for any case with forbidden_article_ids (both retrieval & citations)
            forbidden = set(row.get("forbidden_article_ids", []))
            if forbidden:
                pit_cases += 1
                forbidden_hashes = {hash_by_article_id[fid] for fid in forbidden if fid in hash_by_article_id}
                leaked_in_retrieval = bool(forbidden & set(retrieved_ids))
                leaked_in_citations = any(c.source_hash in forbidden_hashes for c in resp.citations)
                if leaked_in_retrieval or leaked_in_citations:
                    leakage_violations += 1

            if row["expect_refusal"]:
                refusal_total += 1
                passed_ref = resp.guardrail_status == "low_confidence_refusal"
                if passed_ref:
                    refusal_correct += 1
                status_icon = "PASS" if passed_ref else "FAIL"
                details.append(f"| {row['id']} | {row['category']} | {status_icon} | Refusal={resp.guardrail_status} | {elapsed_ms:.1f} ms |")
                continue

            # Retrieval metrics
            hr5 = hit_rate_at_k(retrieved_ids, row["expected_article_ids"], k=5)
            mrr = mean_reciprocal_rank(retrieved_ids, row["expected_article_ids"])
            hr5_scores.append(hr5)
            mrr_scores.append(mrr)

            # Faithfulness & citation precision
            valid_tags = {c.formatted for c in resp.citations}
            cprec = citation_precision(resp.answer, valid_tags)
            ev_texts = [r.chunk.text for r in retrieved]
            faith = faithfulness_score(resp.answer, ev_texts, row.get("expected_terms", []))
            cite_prec_scores.append(cprec)
            faith_scores.append(faith)

            # Contradiction detection recall
            if row.get("expect_contradiction"):
                as_of_dt = parse_as_of_datetime(row.get("as_of_date"))
                detected = services.drift_detector.detect_contradictions(row["ticker"], as_of_date=as_of_dt)
                contradiction_hits.append(1.0 if detected else 0.0)

            status_icon = "PASS" if (hr5 == 1.0 and cprec >= 0.99 and not (forbidden & set(retrieved_ids))) else "WARN"
            details.append(
                f"| {row['id']} | {row['category']} | {status_icon} | HR@5={hr5:.2f}, MRR={mrr:.2f}, Cite={cprec:.2f} | {elapsed_ms:.1f} ms |"
            )

    summary = {
        "hit_rate_at_5": round(sum(hr5_scores) / max(1, len(hr5_scores)), 4),
        "mrr": round(sum(mrr_scores) / max(1, len(mrr_scores)), 4),
        "faithfulness": round(sum(faith_scores) / max(1, len(faith_scores)), 4),
        "citation_precision": round(sum(cite_prec_scores) / max(1, len(cite_prec_scores)), 4),
        "contradiction_recall": round(sum(contradiction_hits) / max(1, len(contradiction_hits)), 4),
        "pit_leakage_rate": round(leakage_violations / max(1, pit_cases), 4),
        "refusal_accuracy": round(refusal_correct / max(1, refusal_total), 4),
        "p50_latency_ms": percentile(latencies_ms, 50),
        "p95_latency_ms": percentile(latencies_ms, 95),
        "avg_cost_usd": round(sum(costs_usd) / max(1, len(costs_usd)), 6),
    }

    print("\n## Narrative Drift & Contradiction Radar — Evaluation Scorecard\n")
    print("| Metric | Score | Target |")
    print("| :--- | :---: | :---: |")
    print(f"| Hit Rate@5 | {summary['hit_rate_at_5']*100:.1f}% | >= 90% |")
    print(f"| MRR | {summary['mrr']:.3f} | >= 0.85 |")
    print(f"| Faithfulness | {summary['faithfulness']*100:.1f}% | >= 80% |")
    print(f"| Citation Precision | {summary['citation_precision']*100:.1f}% | 100% |")
    print(f"| Contradiction Detection Recall | {summary['contradiction_recall']*100:.1f}% | >= 90% |")
    print(f"| Point-in-Time Leakage Rate | {summary['pit_leakage_rate']*100:.1f}% | 0.0% |")
    print(f"| Unanswerable Refusal Accuracy | {summary['refusal_accuracy']*100:.1f}% | 100% |")
    print(f"| P50 Latency | {summary['p50_latency_ms']:.2f} ms | < 200 ms |")
    print(f"| P95 Latency | {summary['p95_latency_ms']:.2f} ms | < 500 ms |")
    print(f"| Est. Cost / Query | ${summary['avg_cost_usd']:.6f} | $0 (mock) |")

    print("\n### Per-Query Breakdown\n")
    print("| Case ID | Category | Status | Details | Latency |")
    print("| :--- | :--- | :---: | :--- | ---: |")
    for line in details:
        print(line)

    return summary


if __name__ == "__main__":
    result = asyncio.run(run_evaluation())
    if result.get("pit_leakage_rate", 0.0) > 0.0:
        print("\nERROR: Point-in-Time Leakage Rate exceeded 0.0% gate!", file=sys.stderr)
        sys.exit(1)
