import type {
  ApprovalDecisionRequest,
  ApprovalDecisionResponse,
  ApprovalRecord,
  ChartAnalysisResponse,
  ChartRange,
  DailyMarketBrief,
  HealthResponse,
  QuantIntelResponse,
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
export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
export const IS_REMOTE_API = Boolean(API_BASE);

async function fetchWithRetry(url: string, init?: RequestInit): Promise<Response> {
  const method = (init?.method ?? 'GET').toUpperCase();
  const canRetry = method === 'GET';
  const attempts = canRetry ? 2 : 1;
  let lastError: unknown;

  for (let i = 0; i < attempts; i++) {
    try {
      return await fetch(url, init);
    } catch (err) {
      lastError = err;
      if (i + 1 < attempts) {
        // Brief pause for mobile network blips or Render free-tier wake-up
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    }
  }
  throw lastError instanceof Error ? lastError : new Error('Network request failed');
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<ApiMeta<T>> {
  const start = performance.now();
  const res = await fetchWithRetry(`${API_BASE}${url}`, init);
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

  getSectorBrief: (
    country: string,
    sector: string,
    refresh = true,
    asOfDate?: string | null,
  ) => {
    const params = new URLSearchParams({ country, sector, refresh: String(refresh) });
    if (asOfDate) params.set('as_of_date', asOfDate);
    return requestJson<DailyMarketBrief>(`/brief/sector?${params.toString()}`);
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

  getQuantIntel: (ticker: string, asOfDate?: string | null) => {
    const params = new URLSearchParams();
    if (asOfDate) params.set('as_of_date', asOfDate);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return requestJson<QuantIntelResponse>(`/intel/${encodeURIComponent(ticker.trim().toUpperCase())}${qs}`);
  },

  getChartAnalysis: (ticker: string, range: ChartRange = '3mo', asOfDate?: string | null) => {
    const params = new URLSearchParams({ range });
    if (asOfDate) params.set('as_of_date', asOfDate);
    return requestJson<ChartAnalysisResponse>(
      `/chart/${encodeURIComponent(ticker.trim().toUpperCase())}?${params.toString()}`,
    );
  },
};
