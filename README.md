# Financial Market Intelligence Platform: Narrative Drift & Contradiction Radar

![CI & Bi-Temporal Eval Gate](https://github.com/shreyashmutha3/narrative-drift-radar/actions/workflows/ci.yml/badge.svg)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-FastMCP-1f2937)
![PIT Leakage](https://img.shields.io/badge/PIT%20Leakage-0.0%25-10b981)

A production-grade **Bi-Temporal Hybrid RAG + Claim Ledger + 3-Gate Hype-vs-Reality Analyzer + Divergence-Gated FastMCP Server** built from scratch—no LangChain wrappers, no paid API keys required to run CI or demos.

---

## Verified Evaluation Scorecard

Measured automatically by `python eval/run_eval.py` against [golden_dataset.jsonl](eval/golden_dataset.jsonl) (14 cases covering breaking news, historical `as_of_date`, late-disclosed bi-temporal filings, exact financial acronyms, contradictions, and unanswerable refusals):

| Metric | Score | CI Target | Status |
| :--- | :---: | :---: | :---: |
| **Hit Rate@5** | **100.0%** | ≥ 90% | PASS |
| **MRR** | **1.000** | ≥ 0.85 | PASS |
| **Faithfulness** | **95.9%** | ≥ 80% | PASS |
| **Citation Precision** | **100.0%** | 100% | PASS |
| **Contradiction Detection Recall** | **100.0%** | ≥ 90% | PASS |
| **Point-in-Time Leakage Rate** | **0.0%** | **0.0% (Hard Gate)** | PASS |
| **Unanswerable Refusal Accuracy** | **100.0%** | 100% | PASS |
| **P50 / P95 Latency** | **10.61 ms / 12.69 ms** | < 200 / 500 ms | PASS |
| **Est. Cost / Query (mock CI)** | **\$0.000000** | \$0 | PASS |

---

## Why This Beats a Basic RAG Wrapper

| Capability | Generic ChatGPT / LangChain Wrapper | Narrative Drift & Contradiction Radar |
| :--- | :--- | :--- |
| **Point-in-Time Correctness** | Relies on LLM prompt instructions (suffers look-ahead leakage) | **Hard bi-temporal SQLite ledger** enforcing `event_time <= as_of_date AND ingested_time <= as_of_date` |
| **Exact Financial Acronyms** | Pure vector search misses `P/E`, `EBITDA`, `HBM3e`, `CoWoS-L` | **Hybrid Dense (ChromaDB) + Sparse (BM25)** fused via Reciprocal Rank Fusion + recency decay + Cross-Encoder reranking |
| **Narrative Drift Detection** | Stateless Q&A | Quantifies `hedging_delta`, flags **thesis contradictions**, and propagates **second-order supply-chain ripples** |
| **Fact-Checking & Price Reality** | Trusts whatever headline is pasted | **3-Gate Reality Analyzer** verifies primary sources, checks price % vs. 20-day volume ratio, and separates catalysts from hype |
| **Hallucination Control** | Outputs ungrounded prose | Strict **confidence cutoff refusal** + parallel **Bull / Bear adversarial verifier** dropping uncited claims |
| **Agent Safety (MCP)** | Unrestricted tool execution | **Divergence Gate + HITL Approval Store** (`POST /approve/{approval_id}`) queues high-severity alerts for PM sign-off |

---

## System Architecture

```mermaid
flowchart TD
    subgraph Ingestion ["1. Bi-Temporal & Live Ingestion"]
        RSS["Google News RSS (feedparser)"]
        FIX["JSON / Markdown / PDF Filings"]
        DEDUP["SHA-256 Deduplicator & Chunker"]
        CLM["Claim Extractor (hedging_score)"]
        DB[("SQLite Claim Ledger\ndata/claims.db")]
        VEC[("ChromaDB + BM25 Index")]
        RSS --> DEDUP
        FIX --> DEDUP
        DEDUP --> CLM --> DB
        DEDUP --> VEC
    end

    subgraph Intel ["2. Drift, Ripple & 3-Gate Reality Analyzer"]
        GRAPH[("Supply Chain Graph\nTSM → NVDA/AMD/AAPL")]
        DRIFT["Narrative Drift & Contradiction Detector"]
        MKT["Market Data Chain\nFinnhub → TwelveData → yfinance → Fixture"]
        WEB["Web Fact-Checker\nDuckDuckGo (ddgs)"]
        REAL["3-Gate Hype-vs-Reality Analyzer"]
        DB --> DRIFT
        GRAPH --> DRIFT
        MKT --> REAL
        WEB --> REAL
        VEC --> REAL
    end

    subgraph Serve ["3. Guarded API, Dashboard & FastMCP"]
        GUARD["Prompt-Injection & Confidence Guardrails"]
        BRIEF["Parallel Bull / Bear Brief + Citation Verifier"]
        HITL["HITL Approval Store (data/approvals.db)"]
        UI["Analyst Dashboard (GET /)\napp/static/index.html"]
        MCP["FastMCP Server\nTools · Resources · Prompts"]
        VEC --> GUARD --> BRIEF
        DRIFT --> HITL
        REAL --> UI
        BRIEF --> UI
        HITL --> UI
        REAL --> MCP
    end
```

---

## Quickstart (60-Second Demo)

### 1. Install & Run the One-Command Demo
```bash
python -m pip install -r requirements.txt
cp .env.example .env
python scripts/demo.py
```

### 2. Launch Backend + Principal Quant Terminal (2-Command Setup)
```bash
# Terminal 1 — FastAPI backend (+ lightweight fallback dashboard at http://127.0.0.1:8000)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — React + Vite + TypeScript Quant Research Terminal (http://localhost:5173)
cd frontend && npm run dev
```
The React terminal (`frontend/`) proxies all API routes (`/health`, `/trending`, `/analyze`, `/research`, `/brief`, `/approve`, `/approvals`, `/query`, `/ingest`) directly to `http://127.0.0.1:8000` and includes:
- **Global `as_of_date` Time-Machine** (`PIT LOCKED` vs. `LIVE CLOCK`)
- **Desk KPI Overview Strip** (Signal/Noise Avg, Catalysts vs. Noise, Contradictions, Supply-Chain Ripples, `0.0%` PIT Leakage Gate)
- **Price vs. Narrative Divergence Quadrant** (interactive `recharts` 2×2 scatter plot)
- **3-Gate Hype vs. Reality Table & Card Toggle** (sortable by score, verdict, and ticker)
- **Single-Name Quant Teardown** with collapsible *Raw Payload / Trace Inspector* (`X-Trace-Id` & latency)
- **Adversarial Bull / Red-Team Bear Brief** with contradiction & supply-chain ripple panels
- **Fact-Check & Bi-Temporal RAG Lab** (`POST /research` + `POST /query`)
- **Human-in-the-Loop Governance Gate** (`POST /approve/{approval_id}` + session audit trail)

### 3. Enable Free Live Market Data (Zero-Cost Mode)
Flip `LIVE_DATA_ENABLED=true` in `.env` to enable live feeds with SQLite TTL caching (`data/cache.db`) and automatic fallback to `data/*.json` fixtures on missing keys or HTTP `429` rate limits:
1. **Google News RSS (`feedparser`)** — Zero API key required.
2. **DuckDuckGo Web RAG (`duckduckgo-search`)** — Zero API key required.
3. **Finnhub (Optional Free Tier)** — 60 calls/min US quotes (`FINNHUB_API_KEY` from https://finnhub.io).
4. **Twelve Data (Optional Free Tier)** — 800 calls/day OHLCV & technicals (`TWELVEDATA_API_KEY` from https://twelvedata.com).
5. **`yfinance` Fallback** — Zero API key required (handles `.NS`/`.BO` and 20-day volume history).

### 4. FastMCP Server
```bash
python -m app.mcp_server.server
```
- **Tools:** `get_market_quote`, `get_technical_indicators`, `search_financial_news`, `detect_divergence`, `create_research_alert`, `get_trending_news_analysis`, `deep_research_claim`
- **Resources:** `market://daily-brief/latest`, `market://portfolio/watchlist`
- **Prompts:** `daily_analyst_brief(ticker)`

### 5. Run Tests, Eval Gate & Docker
```bash
pytest -v
python eval/run_eval.py          # exits non-zero if Point-in-Time Leakage > 0%
docker compose up --build api
```

---

## Project Structure

```text
frontend/                    # React + Vite + TypeScript + Tailwind Quant Terminal (localhost:5173)
├── src/components/          # TopBar, QuantOverviewStrip, DivergenceQuadrant, TrendingRadar, TickerDeepDive, AdversarialBrief, FactCheckLab, ApprovalQueue
├── src/lib/api.ts           # Typed fetch wrapper with X-Trace-Id & latency capture
└── src/types/api.ts         # Exact mirrors of app/core/schemas.py Pydantic models
app/
├── main.py                  # FastAPI app, CORSMiddleware, dashboard route (GET /), JSON observability
├── static/index.html        # Dark-mode institutional single-page analyst dashboard
├── config.py                # Pydantic Settings (.env)
├── services.py              # Shared DI container wiring pipelines, connectors, RAG, brief, HITL
├── api/                     # ingest.py, query.py, brief.py, approve.py, health.py, live.py
├── connectors/              # news_rss.py, market_data.py, web_rag.py
├── pipelines/               # market_news.py, claim_extractor.py, drift_detector.py, reality_analyzer.py
├── retrieval/               # time_parser.py, hybrid.py, rrf.py, reranker.py
├── guardrails/              # validator.py
├── generation/              # llm_client.py, prompts.py, adversarial_brief.py
├── mcp_server/              # server.py (FastMCP), tools.py, approval_store.py
└── core/                    # schemas.py, logger.py, cost_tracker.py, cache.py
eval/                        # golden_dataset.jsonl, metrics.py, run_eval.py
scripts/demo.py              # One-command colorized terminal demo
.github/workflows/ci.yml     # CI workflow running pytest + eval 0% leakage gate
data/                        # sample_news.json, supply_chain_graph.json, sample_quotes.json
tests/                       # 24 unit & integration tests (mocked LLM, reranker, and live APIs)
```

---

## Disclaimer
Informational market intelligence software only. Not investment, legal, or tax advice. Sample fixtures are synthetic institutional scenarios created for demonstration and automated testing.
