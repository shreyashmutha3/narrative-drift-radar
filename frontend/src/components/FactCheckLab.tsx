import React, { useState } from 'react';
import { Clock, ExternalLink, FlaskConical, SearchCheck, ShieldCheck } from 'lucide-react';
import { api } from '../lib/api';
import type { QueryResponse, ResearchResponse } from '../types/api';

interface FactCheckLabProps {
  globalAsOfDate: string;
}

export const FactCheckLab: React.FC<FactCheckLabProps> = ({ globalAsOfDate }) => {
  const [tab, setTab] = useState<'research' | 'query'>('research');

  // Tab 1: POST /research
  const [claim, setClaim] = useState('TSMC cut Q1 CoWoS-L wafer output outlook by 6%');
  const [claimTicker, setClaimTicker] = useState('');
  const [resLoading, setResLoading] = useState(false);
  const [resErr, setResErr] = useState<string | null>(null);
  const [researchData, setResearchData] = useState<ResearchResponse | null>(null);

  // Tab 2: POST /query
  const [queryText, setQueryText] = useState(
    'Are there any MI350 thermal throttling disclosures for AMD?',
  );
  const [queryTicker, setQueryTicker] = useState('');
  const [qLoading, setQLoading] = useState(false);
  const [qErr, setQErr] = useState<string | null>(null);
  const [queryData, setQueryData] = useState<QueryResponse | null>(null);
  const [queryTrace, setQueryTrace] = useState('');

  const runResearch = async () => {
    setResLoading(true);
    setResErr(null);
    try {
      const { data } = await api.researchClaim({
        claim: claim.trim(),
        ticker: claimTicker.trim() || null,
      });
      setResearchData(data);
    } catch (e) {
      setResErr(e instanceof Error ? e.message : 'Research request failed');
    } finally {
      setResLoading(false);
    }
  };

  const runQuery = async () => {
    setQLoading(true);
    setQErr(null);
    try {
      const { data, traceId } = await api.queryRag({
        query: queryText.trim(),
        ticker: queryTicker.trim() || null,
        as_of_date: globalAsOfDate || null,
      });
      setQueryData(data);
      setQueryTrace(traceId);
    } catch (e) {
      setQErr(e instanceof Error ? e.message : 'Query request failed');
    } finally {
      setQLoading(false);
    }
  };

  return (
    <section className="panel-card flex h-full flex-col gap-3 p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex items-center gap-2">
          <FlaskConical className="h-4 w-4 text-cyan-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Fact-Check &amp; Bi-Temporal RAG Lab
          </h2>
        </div>
        <div className="flex overflow-hidden rounded border border-[#1e293b] bg-[#060911] font-mono text-[10px]">
          <button
            type="button"
            onClick={() => setTab('research')}
            className={`px-2.5 py-1 transition-colors ${
              tab === 'research' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Fact-Check (/research)
          </button>
          <button
            type="button"
            onClick={() => setTab('query')}
            className={`px-2.5 py-1 transition-colors ${
              tab === 'query' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Bi-Temporal (/query)
          </button>
        </div>
      </div>

      {tab === 'research' ? (
        <div className="flex flex-1 flex-col gap-2.5">
          <textarea
            rows={2}
            value={claim}
            onChange={(e) => setClaim(e.target.value)}
            placeholder="Enter a rumor or market claim to cross-verify…"
            className="terminal-input w-full"
          />
          <div className="flex gap-2">
            <input
              value={claimTicker}
              onChange={(e) => setClaimTicker(e.target.value.toUpperCase())}
              placeholder="Optional ticker"
              className="terminal-input w-28 font-mono uppercase"
            />
            <button
              type="button"
              onClick={runResearch}
              disabled={resLoading || claim.trim().length < 5}
              className="btn-primary flex-1 justify-center"
            >
              <SearchCheck className="h-3.5 w-3.5" />
              {resLoading ? 'Verifying…' : 'Verify via Web + Hybrid RAG'}
            </button>
          </div>
          {resErr && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
              {resErr}
            </div>
          )}
          {researchData && (
            <div className="flex flex-col gap-2 rounded border border-[#1e293b] bg-[#060911] p-2.5 text-[11px]">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono">
                <span className="font-bold text-slate-100">
                  {researchData.ticker} · {researchData.impact_verdict}
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                    researchData.primary_source_verified
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  <ShieldCheck className="h-3 w-3" />
                  {researchData.primary_source_verified ? 'PRIMARY VERIFIED' : 'UNVERIFIED'} ·{' '}
                  {researchData.signal_vs_noise_score}/100
                </span>
              </div>
              <div className="whitespace-pre-line text-slate-200">{researchData.rag_answer}</div>
              <div className="text-[10px] text-slate-400">
                {researchData.plain_english_explanation}
              </div>
              {researchData.data_sources_used.length === 0 && (
                <div className="rounded border border-slate-700 bg-slate-900/70 px-2 py-1 font-mono text-[9px] text-slate-400">
                  Note: Live web search is disabled (LIVE_DATA_ENABLED=false). Only local indexed
                  filings/news were searched.
                </div>
              )}
              {researchData.web_evidence.length > 0 && (
                <div className="space-y-1 border-t border-[#1e293b] pt-1.5">
                  <div className="font-mono text-[9px] uppercase tracking-wider text-slate-400">
                    Live Web / News Evidence ({researchData.web_evidence.length})
                  </div>
                  {researchData.web_evidence.slice(0, 5).map((w, idx) => (
                    <a
                      key={idx}
                      href={w.url}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-start justify-between gap-2 rounded border border-[#1e293b] bg-[#0d1321] px-2 py-1.5 text-[10px] hover:border-blue-500/50"
                    >
                      <div>
                        <span className="font-semibold text-slate-200">{w.title}</span>
                        <span className="ml-1.5 font-mono text-[9px] text-slate-400">
                          [{w.publisher}
                          {w.is_primary_source ? ' · PRIMARY' : ''}]
                        </span>
                      </div>
                      <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 text-blue-400" />
                    </a>
                  ))}
                </div>
              )}
              {researchData.supporting_urls.length > 0 && researchData.web_evidence.length === 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {researchData.supporting_urls.slice(0, 4).map((url, idx) => (
                    <a
                      key={idx}
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded border border-blue-500/30 bg-blue-500/10 px-1.5 py-0.5 font-mono text-[9px] text-blue-300 hover:bg-blue-500/20"
                    >
                      Source #{idx + 1} <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ))}
                </div>
              )}
              <div className="font-mono text-[9px] text-slate-500">
                sources={researchData.data_sources_used.join(', ') || 'local_rag'} · conf{' '}
                {(researchData.confidence * 100).toFixed(0)}%
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="flex flex-1 flex-col gap-2.5">
          <div className="flex items-center justify-between rounded border border-[#1e293b] bg-[#060911] px-2.5 py-1.5 font-mono text-[10px]">
            <span className="inline-flex items-center gap-1.5 text-slate-400">
              <Clock className="h-3 w-3 text-amber-400" />
              Active Point-in-Time Filter:
            </span>
            <strong className={globalAsOfDate ? 'text-amber-300' : 'text-emerald-400'}>
              {globalAsOfDate ? `as_of_date = ${globalAsOfDate} (PIT LOCKED)` : 'LIVE (unrestricted)'}
            </strong>
          </div>
          <textarea
            rows={2}
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Ask a point-in-time question…"
            className="terminal-input w-full"
          />
          <div className="flex gap-2">
            <input
              value={queryTicker}
              onChange={(e) => setQueryTicker(e.target.value.toUpperCase())}
              placeholder="Optional ticker"
              className="terminal-input w-28 font-mono uppercase"
            />
            <button
              type="button"
              onClick={runQuery}
              disabled={qLoading || !queryText.trim()}
              className="btn-primary flex-1 justify-center"
            >
              {qLoading ? 'Retrieving…' : 'Execute Guarded RAG Query'}
            </button>
          </div>
          {qErr && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
              {qErr}
            </div>
          )}
          {queryData && (
            <div className="flex flex-col gap-2 rounded border border-[#1e293b] bg-[#060911] p-2.5 text-[11px]">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
                <span
                  className={`rounded px-1.5 py-0.5 font-bold uppercase ${
                    queryData.guardrail_status === 'passed'
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-amber-500/15 text-amber-300'
                  }`}
                >
                  {queryData.guardrail_status}
                </span>
                <span className="tabular-nums text-slate-400">
                  conf {(queryData.confidence * 100).toFixed(0)}% · ret{' '}
                  {queryData.retrieval_latency_ms}ms · tok {queryData.prompt_tokens}/
                  {queryData.completion_tokens} · ${queryData.estimated_cost_usd.toFixed(6)}
                </span>
              </div>
              <div className="whitespace-pre-line text-slate-200">{queryData.answer}</div>
              {queryData.citations.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {queryData.citations.map((c, idx) => (
                    <span
                      key={idx}
                      className="rounded border border-blue-500/25 bg-blue-500/10 px-1.5 py-0.5 font-mono text-[9px] text-blue-300"
                    >
                      {c.formatted}
                    </span>
                  ))}
                </div>
              )}
              <div className="font-mono text-[9px] text-slate-500">
                window={queryData.time_window_used} · trace={queryTrace || queryData.trace_id}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
};
