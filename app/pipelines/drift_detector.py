"""Narrative drift, thesis contradiction, and second-order supply-chain ripple detector."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.schemas import (
    ClaimDirection,
    ClaimTriple,
    DriftReport,
    SupplyChainRipple,
    ThesisContradiction,
)
from app.pipelines.claim_extractor import ClaimLedger

CRITICALITY_WEIGHT: dict[str, float] = {
    "critical": 1.0,
    "high": 0.78,
    "medium": 0.55,
    "low": 0.35,
}


class DriftDetector:
    """Compares latest vs. baseline claims and propagates upstream supply-chain shocks."""

    def __init__(
        self,
        ledger: ClaimLedger,
        supply_chain_path: Path | str,
        hedging_alert_threshold: float = 0.35,
    ) -> None:
        self.ledger = ledger
        self.supply_chain_path = Path(supply_chain_path)
        self.hedging_alert_threshold = hedging_alert_threshold
        self.graph_data: dict[str, Any] = self._load_graph()
        self.edges: list[dict[str, Any]] = self.graph_data.get("edges", [])
        self.watchlist: list[dict[str, Any]] = self.graph_data.get("watchlist", [])
        self._downstream_by_supplier: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for edge in self.edges:
            self._downstream_by_supplier[edge["supplier"].upper()].append(edge)

    def _load_graph(self) -> dict[str, Any]:
        if not self.supply_chain_path.exists():
            return {"edges": [], "watchlist": []}
        return json.loads(self.supply_chain_path.read_text(encoding="utf-8"))

    def get_watchlist(self) -> list[dict[str, Any]]:
        """Return configured watchlist tickers and risk thresholds."""
        return list(self.watchlist)

    def get_watchlist_tickers(self) -> list[str]:
        """Return ordered watchlist ticker symbols."""
        return [item["ticker"].upper() for item in self.watchlist]

    def get_downstream_exposures(self, supplier_ticker: str) -> list[dict[str, Any]]:
        return list(self._downstream_by_supplier.get(supplier_ticker.upper(), []))

    def detect_contradictions(
        self,
        ticker: str,
        as_of_date: datetime | None = None,
    ) -> list[ThesisContradiction]:
        """Detect directional reversals and material hedging spikes for a ticker."""
        claims = self.ledger.get_claims(entity=ticker.upper(), as_of_date=as_of_date)
        if len(claims) < 2:
            return []

        by_type: dict[str, list[ClaimTriple]] = defaultdict(list)
        for c in claims:
            by_type[c.claim_type].append(c)

        contradictions: list[ThesisContradiction] = []
        for ctype, group in by_type.items():
            # Deduplicate by source_hash while preserving chronological order
            unique_by_hash: list[ClaimTriple] = []
            seen_hashes: set[str] = set()
            for item in group:
                if item.source_hash not in seen_hashes:
                    unique_by_hash.append(item)
                    seen_hashes.add(item.source_hash)
            if len(unique_by_hash) < 2:
                continue

            baseline = unique_by_hash[0]
            latest = unique_by_hash[-1]
            hedging_delta = round(latest.hedging_score - baseline.hedging_score, 3)

            direction_flip = (
                (baseline.direction == "bullish" and latest.direction in ("bearish", "hedged"))
                or (baseline.direction == "bearish" and latest.direction == "bullish")
            )
            hedging_spike = hedging_delta >= self.hedging_alert_threshold

            if direction_flip or hedging_spike:
                base_sev = 0.50 if direction_flip else 0.30
                if baseline.direction == "bullish" and latest.direction == "bearish":
                    base_sev = 0.72
                severity = min(1.0, round(base_sev + max(0.0, hedging_delta) * 0.45, 3))
                explanation = (
                    f"{ticker.upper()} {ctype} narrative shifted from "
                    f"{baseline.direction} (hedging={baseline.hedging_score:.2f} on "
                    f"{baseline.event_time.strftime('%Y-%m-%d')}) to "
                    f"{latest.direction} (hedging={latest.hedging_score:.2f} on "
                    f"{latest.event_time.strftime('%Y-%m-%d')}); "
                    f"hedging_delta={hedging_delta:+.2f}."
                )
                contradictions.append(
                    ThesisContradiction(
                        entity=ticker.upper(),
                        claim_type=latest.claim_type,
                        baseline_claim_id=baseline.claim_id,
                        baseline_direction=baseline.direction,
                        baseline_hedging_score=baseline.hedging_score,
                        baseline_event_time=baseline.event_time,
                        baseline_summary=baseline.summary,
                        latest_claim_id=latest.claim_id,
                        latest_direction=latest.direction,
                        latest_hedging_score=latest.hedging_score,
                        latest_event_time=latest.event_time,
                        latest_summary=latest.summary,
                        hedging_delta=hedging_delta,
                        severity=severity,
                        explanation=explanation,
                    )
                )

        # Fallback cross-type check: e.g., earlier bullish guidance contradicted by later bearish litigation/supply_chain
        if not contradictions:
            unique_all: list[ClaimTriple] = []
            seen_hashes = set()
            for item in claims:
                if item.source_hash not in seen_hashes:
                    unique_all.append(item)
                    seen_hashes.add(item.source_hash)
            if len(unique_all) >= 2:
                earliest = unique_all[0]
                latest = unique_all[-1]
                hedging_delta = round(latest.hedging_score - earliest.hedging_score, 3)
                if (
                    earliest.direction == "bullish" and latest.direction in ("bearish", "hedged")
                ) or hedging_delta >= self.hedging_alert_threshold:
                    severity = min(1.0, round(0.62 + max(0.0, hedging_delta) * 0.4, 3))
                    contradictions.append(
                        ThesisContradiction(
                            entity=ticker.upper(),
                            claim_type=latest.claim_type,
                            baseline_claim_id=earliest.claim_id,
                            baseline_direction=earliest.direction,
                            baseline_hedging_score=earliest.hedging_score,
                            baseline_event_time=earliest.event_time,
                            baseline_summary=earliest.summary,
                            latest_claim_id=latest.claim_id,
                            latest_direction=latest.direction,
                            latest_hedging_score=latest.hedging_score,
                            latest_event_time=latest.event_time,
                            latest_summary=latest.summary,
                            hedging_delta=hedging_delta,
                            severity=severity,
                            explanation=(
                                f"{ticker.upper()} cross-theme drift: baseline {earliest.claim_type} "
                                f"({earliest.direction}, hedging={earliest.hedging_score:.2f}) vs. "
                                f"latest {latest.claim_type} ({latest.direction}, "
                                f"hedging={latest.hedging_score:.2f}); delta={hedging_delta:+.2f}."
                            ),
                        )
                    )

        return sorted(contradictions, key=lambda x: x.severity, reverse=True)

    def detect_ripple_alerts(
        self,
        downstream_ticker: str | None = None,
        as_of_date: datetime | None = None,
    ) -> list[SupplyChainRipple]:
        """Trigger second-order ripple alerts from negative/hedged upstream supplier claims."""
        alerts: list[SupplyChainRipple] = []
        target_filter = downstream_ticker.upper() if downstream_ticker else None

        for supplier, edges in self._downstream_by_supplier.items():
            supplier_claims = self.ledger.get_claims(entity=supplier, as_of_date=as_of_date)
            if not supplier_claims:
                continue

            # Look at the latest claim per source_hash for the supplier
            latest_by_hash: dict[str, ClaimTriple] = {}
            for c in supplier_claims:
                latest_by_hash[c.source_hash] = c
            sorted_latest = sorted(latest_by_hash.values(), key=lambda c: c.event_time)
            trigger = sorted_latest[-1]

            if trigger.direction not in ("bearish", "hedged"):
                continue

            dir_multiplier = 1.0 if trigger.direction == "bearish" else 0.72
            for edge in edges:
                customer = edge["customer"].upper()
                if target_filter and customer != target_filter:
                    continue
                crit = edge.get("criticality", "medium")
                exposure = float(edge.get("revenue_exposure_pct", 0.25))
                severity = min(
                    1.0,
                    round(
                        CRITICALITY_WEIGHT.get(crit, 0.5)
                        * (0.55 + exposure * 0.45)
                        * dir_multiplier,
                        3,
                    ),
                )
                alerts.append(
                    SupplyChainRipple(
                        supplier=supplier,
                        downstream_ticker=customer,
                        relationship=edge["relationship"],
                        revenue_exposure_pct=exposure,
                        criticality=crit,
                        lag_days=int(edge.get("lag_days", 45)),
                        trigger_claim_id=trigger.claim_id,
                        trigger_direction=trigger.direction,
                        trigger_summary=trigger.summary,
                        trigger_event_time=trigger.event_time,
                        severity=severity,
                    )
                )

        return sorted(alerts, key=lambda r: r.severity, reverse=True)

    def analyze_ticker(
        self,
        ticker: str,
        as_of_date: datetime | None = None,
    ) -> DriftReport:
        """Compute full narrative drift, contradictions, and supply-chain ripples for a ticker."""
        norm_ticker = ticker.upper()
        claims = self.ledger.get_claims(entity=norm_ticker, as_of_date=as_of_date)

        # Deduplicate per source hash for average hedging calculation
        by_hash: list[ClaimTriple] = []
        seen: set[str] = set()
        for c in claims:
            if c.source_hash not in seen:
                by_hash.append(c)
                seen.add(c.source_hash)

        if not by_hash:
            return DriftReport(
                ticker=norm_ticker,
                as_of_date=as_of_date,
                baseline_hedging_avg=0.0,
                latest_hedging_avg=0.0,
                hedging_delta=0.0,
                dominant_direction="hedged",
                claim_count=0,
                contradictions=[],
                ripple_alerts=self.detect_ripple_alerts(norm_ticker, as_of_date=as_of_date),
            )

        if len(by_hash) == 1:
            baseline_avg = by_hash[0].hedging_score
            latest_avg = by_hash[0].hedging_score
        else:
            split_idx = max(1, len(by_hash) - 1)
            baseline_avg = sum(c.hedging_score for c in by_hash[:split_idx]) / split_idx
            latest_avg = by_hash[-1].hedging_score

        delta = round(latest_avg - baseline_avg, 3)
        latest_dir: ClaimDirection = by_hash[-1].direction
        if not latest_dir:
            counts = Counter(c.direction for c in by_hash)
            latest_dir = counts.most_common(1)[0][0]

        contradictions = self.detect_contradictions(norm_ticker, as_of_date=as_of_date)
        ripples = self.detect_ripple_alerts(downstream_ticker=norm_ticker, as_of_date=as_of_date)

        return DriftReport(
            ticker=norm_ticker,
            as_of_date=as_of_date,
            baseline_hedging_avg=round(baseline_avg, 3),
            latest_hedging_avg=round(latest_avg, 3),
            hedging_delta=delta,
            dominant_direction=latest_dir,
            claim_count=len(claims),
            contradictions=contradictions,
            ripple_alerts=ripples,
        )

    def analyze_watchlist(self, as_of_date: datetime | None = None) -> tuple[list[ThesisContradiction], list[SupplyChainRipple]]:
        """Run contradiction & ripple scan across all tracked tickers."""
        entities = set(self.get_watchlist_tickers()) | set(self.ledger.list_entities())
        all_contradictions: list[ThesisContradiction] = []
        for t in sorted(entities):
            if t == "MKT":
                continue
            all_contradictions.extend(self.detect_contradictions(t, as_of_date=as_of_date))
        all_contradictions.sort(key=lambda c: c.severity, reverse=True)
        all_ripples = self.detect_ripple_alerts(as_of_date=as_of_date)
        return all_contradictions, all_ripples
