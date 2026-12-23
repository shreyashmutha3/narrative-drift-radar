import type {
  ApprovalDecisionRequest,
  ApprovalDecisionResponse,
  ApprovalRecord,
  DailyMarketBrief,
  HealthResponse,
  QueryRequest,
  QueryResponse,
  ResearchRequest,
  ResearchResponse,
  TickerAnalysisResponse,
  TrendingAnalysisResponse,
} from '../types/api';

export interface ApiMeta<T> {
  data: T;
  traceId: string;
  latencyMs: number;
}

// Empty locally so Vite dev proxy handles requests; set VITE_API_BASE_URL on Vercel
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');

async function requestJson<T>(url: string, init?: RequestInit): Promise<ApiMeta<T>> {
  const start = performance.now();
  const res = await fetch(`${API_BASE}${url}`, init);
  const latencyMs = Math.round((performance.now() - start) * 10) / 10;
  const traceId = res.headers.get('X-Trace-Id') ?? '';

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as {
        detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
      };
      if (typeof errBody?.detail === 'string') {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail) && errBody.detail.length > 0) {
        detail = errBody.detail
          .map((item) => {
            const loc = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : '';
            return loc ? `${loc}: ${item.msg ?? 'invalid'}` : (item.msg ?? 'invalid');
          })
          .join('; ');
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }
  const data = (await res.json()) as T;
  return { data, traceId, latencyMs };
}

export const api = {
  getHealth: () => requestJson<HealthResponse>('/health'),

  getTrending: (topic = 'markets', limit = 8, region?: string) => {
    const params = new URLSearchParams({ topic, limit: String(limit) });
    if (region) params.set('region', region);
    return requestJson<TrendingAnalysisResponse>(`/trending?${params.toString()}`);
  },

  analyzeTicker: (ticker: string) =>
    requestJson<TickerAnalysisResponse>(`/analyze/${encodeURIComponent(ticker.trim().toUpperCase())}`),

  getBriefLatest: (refresh = false, asOfDate?: string | null) => {
    const params = new URLSearchParams({ refresh: String(refresh) });
    if (asOfDate) params.set('as_of_date', asOfDate);
    return requestJson<DailyMarketBrief>(`/brief/latest?${params.toString()}`);
  },

  researchClaim: (payload: ResearchRequest) =>
    requestJson<ResearchResponse>('/research', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  queryRag: (payload: QueryRequest) =>
    requestJson<QueryResponse>('/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listApprovals: (status?: string) => {
    const q = status ? `?status=${encodeURIComponent(status)}` : '';
    return requestJson<ApprovalRecord[]>(`/approvals${q}`);
  },

  decideApproval: (approvalId: string, payload: ApprovalDecisionRequest) =>
    requestJson<ApprovalDecisionResponse>(`/approve/${encodeURIComponent(approvalId)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
