import type {
  ApiEnvelope,
  CompareBenchmark,
  IntelFetchResult,
  IntelFetchSource,
  IntelListResult,
  IntelSortMode,
  IntelSourceFilter,
  SchedulerStatus,
  StockHistoryData,
  StockMoneyFlowData,
  StockQuote,
  StockSearchData,
  TimeRange,
} from "../types/stock";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

function buildUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function requestJson<T>(
  path: string,
  signal?: AbortSignal,
  timeoutMs = 60_000
): Promise<{ payload: T; elapsedMs: number; url: string }> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  signal?.addEventListener("abort", onExternalAbort);

  const url = buildUrl(path);
  const start = performance.now();

  try {
    const res = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });

    const elapsedMs = Math.max(1, Math.round(performance.now() - start));
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson?.detail) detail = String(errJson.detail);
      } catch {
        // ignore JSON parse error on non-JSON responses
      }
      throw new Error(detail);
    }

    const payload = (await res.json()) as T;
    return { payload, elapsedMs, url };
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener("abort", onExternalAbort);
  }
}

export function pingHealth(): Promise<void> {
  return fetch(buildUrl("/api/v1/health"))
    .then(() => undefined)
    .catch(() => undefined);
}

export function fetchStockSearch(query: string, signal?: AbortSignal) {
  const qs = encodeURIComponent(query.trim());
  return requestJson<ApiEnvelope<StockSearchData>>(
    `/api/v1/stocks/search?q=${qs}&limit=8`,
    signal,
    15_000
  );
}

export function fetchStockQuote(symbol: string, signal?: AbortSignal) {
  const encoded = encodeURIComponent(symbol.trim());
  return requestJson<ApiEnvelope<StockQuote>>(
    `/api/v1/stocks/${encoded}/quote`,
    signal
  );
}

export function fetchStockHistory(
  symbol: string,
  range: TimeRange,
  compare: CompareBenchmark = "none",
  signal?: AbortSignal
) {
  const encoded = encodeURIComponent(symbol.trim());
  const params = new URLSearchParams({ range });
  if (compare !== "none") {
    params.set("compare", compare);
  }
  return requestJson<ApiEnvelope<StockHistoryData>>(
    `/api/v1/stocks/${encoded}/history?${params.toString()}`,
    signal
  );
}

export function fetchStockMoneyFlow(
  symbol: string,
  days = 10,
  signal?: AbortSignal
) {
  const encoded = encodeURIComponent(symbol.trim());
  return requestJson<ApiEnvelope<StockMoneyFlowData>>(
    `/api/v1/stocks/${encoded}/moneyflow?days=${days}`,
    signal,
    15_000
  );
}

export async function triggerIntelFetch(
  query: string,
  source: IntelFetchSource = "eastmoney",
  limit = 15
): Promise<IntelFetchResult> {
  const url = buildUrl("/api/intel/fetch");
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ query: query.trim(), source, limit }),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = String(errJson.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as IntelFetchResult;
}

export function listIntelItems(
  query: string,
  source: IntelSourceFilter = "all",
  sort: IntelSortMode = "time",
  signal?: AbortSignal
) {
  const params = new URLSearchParams({
    query: query.trim(),
    source,
    sort,
    limit: "50",
  });
  return requestJson<IntelListResult>(`/api/intel?${params.toString()}`, signal, 20_000);
}

export function fetchSchedulerStatus(signal?: AbortSignal) {
  return requestJson<SchedulerStatus>("/api/intel/scheduler", signal, 10_000);
}
