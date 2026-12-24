"""Provider-agnostic async LLM client (mock | openai | gemini | anthropic)."""

from __future__ import annotations

import re
import time

import httpx

from app.core.cost_tracker import UsageRecord, estimate_cost_usd, estimate_tokens
from app.core.logger import get_logger, get_telemetry

logger = get_logger(__name__)


def _clean_snippet(text: str, max_len: int = 240) -> str:
    """Truncate cleanly at a sentence or word boundary without cutting words mid-token."""
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_len:
        return clean
    clipped = clean[:max_len]
    last_dot = clipped.rfind(". ")
    if last_dot >= int(max_len * 0.55):
        return clipped[: last_dot + 1].strip()
    last_space = clipped.rfind(" ")
    return (clipped[:last_space].rstrip(" ,;:-") + "…") if last_space > 40 else clipped + "…"


class LLMClient:
    """Thin, observable async LLM wrapper with zero-key deterministic mock mode."""

    def __init__(
        self,
        provider: str = "mock",
        model: str = "gpt-4o-mini",
        openai_api_key: str = "",
        gemini_api_key: str = "",
        anthropic_api_key: str = "",
        temperature: float = 0.1,
        max_tokens: int = 1200,
    ) -> None:
        self.provider = provider.lower().strip()
        self.model = model
        self.openai_api_key = openai_api_key
        self.gemini_api_key = gemini_api_key
        self.anthropic_api_key = anthropic_api_key
        self.temperature = temperature
        self.max_tokens = max_tokens

    def _effective_provider(self) -> str:
        if self.provider == "openai" and self.openai_api_key:
            return "openai"
        if self.provider == "gemini" and self.gemini_api_key:
            return "gemini"
        if self.provider == "anthropic" and self.anthropic_api_key:
            return "anthropic"
        if self.provider != "mock":
            logger.warning("LLM provider '%s' missing API key; using offline mock synthesizer", self.provider)
        return "mock"

    def _record_usage(self, usage: UsageRecord) -> None:
        snap = get_telemetry()
        snap.prompt_tokens += usage.prompt_tokens
        snap.completion_tokens += usage.completion_tokens
        snap.estimated_cost_usd = round(snap.estimated_cost_usd + usage.estimated_cost_usd, 6)
        snap.llm_latency_ms = round(snap.llm_latency_ms + usage.latency_ms, 2)

    async def generate(self, system_prompt: str, user_prompt: str) -> tuple[str, UsageRecord]:
        """Generate text from configured provider and update request telemetry."""
        start = time.perf_counter()
        provider = self._effective_provider()

        if provider == "mock":
            text = self._mock_generate(system_prompt, user_prompt)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            p_tok = estimate_tokens(system_prompt + user_prompt)
            c_tok = estimate_tokens(text)
            usage = UsageRecord(
                provider="mock",
                model="mock-deterministic-v1",
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                estimated_cost_usd=0.0,
                latency_ms=round(elapsed_ms, 2),
            )
            self._record_usage(usage)
            return text, usage

        try:
            if provider == "openai":
                text, p_tok, c_tok = await self._call_openai(system_prompt, user_prompt)
            elif provider == "gemini":
                text, p_tok, c_tok = await self._call_gemini(system_prompt, user_prompt)
            else:
                text, p_tok, c_tok = await self._call_anthropic(system_prompt, user_prompt)
        except Exception as exc:
            logger.warning("Live LLM call (%s) failed: %s; falling back to mock synthesizer", provider, exc)
            text = self._mock_generate(system_prompt, user_prompt)
            p_tok = estimate_tokens(system_prompt + user_prompt)
            c_tok = estimate_tokens(text)
            provider = "mock"

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        cost = estimate_cost_usd(provider, self.model, p_tok, c_tok)
        usage = UsageRecord(
            provider=provider,
            model=self.model,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=cost,
            latency_ms=round(elapsed_ms, 2),
        )
        self._record_usage(usage)
        return text, usage

    async def _call_openai(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        headers = {"Authorization": f"Bearer {self.openai_api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return text, int(usage.get("prompt_tokens", estimate_tokens(system_prompt + user_prompt))), int(usage.get("completion_tokens", estimate_tokens(text)))

    async def _call_gemini(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.gemini_api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens},
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        meta = data.get("usageMetadata", {})
        return (
            text,
            int(meta.get("promptTokenCount", estimate_tokens(system_prompt + user_prompt))),
            int(meta.get("candidatesTokenCount", estimate_tokens(text))),
        )

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> tuple[str, int, int]:
        headers = {
            "x-api-key": self.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        text = data["content"][0]["text"]
        usage = data.get("usage", {})
        return (
            text,
            int(usage.get("input_tokens", estimate_tokens(system_prompt + user_prompt))),
            int(usage.get("output_tokens", estimate_tokens(text))),
        )

    def _mock_generate(self, system_prompt: str, user_prompt: str) -> str:
        """Deterministic evidence-grounded synthesizer for offline CI and demos."""
        # Extract evidence items formatted as:
        # [source | ticker | YYYY-MM-DD] :: <text>
        items = re.findall(r"(\[[^\[\]|]+?\s*\|\s*[^\[\]|]+?\s*\|\s*\d{4}-\d{2}-\d{2}\])\s*::\s*(.+)", user_prompt)
        if not items:
            return "Insufficient recent market context to answer reliably"

        if "BULL-CASE" in system_prompt:
            bull_cues = ("exceed", "reaffirmed", "beat", "sold out", "accelerates", "stabilize", "above", "expansion", "raised", "solid", "steady", "resilient", "rally", "surge", "record", "upgrade", "growth", "profit", "outperform", "bull")
            bear_blockers = ("bottleneck", "cut ", "cuts ", "delay", "defect", "lawsuit", "litigation", "subpoena", "antitrust", "hedged", "cautioned", "soften", "throttling", "tariff", "warning", "warns", "deferred", "slip", "paused", "trims ", "trimmed", "lowered", "crash", "slump", "downgrade", "miss ", "plunge")
            strict_bull = [
                it for it in items
                if any(w in it[1].lower() for w in bull_cues)
                and not any(b in it[1].lower() for b in bear_blockers)
            ]
            chosen = strict_bull if strict_bull else [
                it for it in items if not any(b in it[1].lower() for b in bear_blockers)
            ]
            if not chosen:
                return ""
            return "\n".join(f"- {_clean_snippet(snippet, 230)} {cite}" for cite, snippet in chosen[:4])

        if "BEAR / RED-TEAM" in system_prompt:
            bear_cues = ("bottleneck", "cut ", "cuts ", "delay", "defect", "lawsuit", "litigation", "subpoena", "antitrust", "hedged", "cautioned", "soften", "throttling", "tariff", "warning", "warns", "deferred", "slip", "paused", "uncertainty", "trims ", "trimmed", "lowered", "crash", "slump", "downgrade", "miss ", "plunge", "risk", "fall", "drop")
            chosen = [it for it in items if any(w in it[1].lower() for w in bear_cues)]
            if not chosen:
                return ""
            return "\n".join(f"- {_clean_snippet(snippet, 230)} {cite}" for cite, snippet in chosen[:4])

        # Standard RAG synthesis: combine top evidence lines preserving exact inline citations
        lines = []
        for cite, snippet in items[:4]:
            lines.append(f"- {_clean_snippet(snippet, 220)} {cite}")

        drift_match = re.search(r"DRIFT_CONTEXT:\s*(.+)", user_prompt)
        summary = "Based on verified point-in-time market sources:\n" + "\n".join(lines)
        if drift_match and drift_match.group(1).strip() != "None":
            summary += f"\n\nNarrative Drift Signal: {drift_match.group(1).strip()}"
        return summary
