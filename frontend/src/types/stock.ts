export type TimeRange = "1D" | "5D" | "1M" | "1Y";
export type ChartMode = "area" | "candle";

export interface ResponseMeta {
  adapter: string;
  is_mock: boolean;
  cached: boolean;
  fallback_reason?: string | null;
}

export interface ApiEnvelope<T> {
  code: number;
  message: string;
  data: T;
  meta: ResponseMeta;
}

export interface StockSearchItem {
  symbol: string;
  name: string;
  exchange: string;
  market: string;
  currency: string;
}

export interface StockSearchData {
  query: string;
  items: StockSearchItem[];
}

export interface StockQuote {
  symbol: string;
  name: string;
  exchange: string;
  market: string;
  currency: string;
  price: number;
  change: number;
  change_pct: number;
  open: number;
  prev_close: number;
  high: number;
  low: number;
  volume: number;
  turnover: number;
  pe_ttm: number | null;
  market_cap: number | null;
  updated_at: string;
}

export interface HistoryPoint {
  time: number | string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface StockHistoryData {
  symbol: string;
  range: TimeRange;
  interval: string;
  points: HistoryPoint[];
}

export type IntelFetchSource = "eastmoney" | "cninfo" | "all";
export type IntelSourceFilter = "all" | "eastmoney_news" | "cninfo_ann";
export type IntelSortMode = "time" | "hot";
export type IntelViewMode = "clean" | "raw" | "compare";

export interface IntelItem {
  id: number;
  stock_code: string;
  source: string;
  title: string;
  raw_title: string;
  raw_content: string;
  clean_content: string;
  url: string;
  media_name: string;
  content_hash: string;
  hot_score: number;
  hot_breakdown: string;
  published_at: string;
  fetched_at: string;
}

export interface IntelFetchResult {
  query: string;
  source: string;
  fetched: number;
  inserted: number;
  skipped: number;
  skipped_hash: number;
  skipped_body_dup: number;
  total_stored: number;
  sources_used: string[];
  errors: string[];
}

export interface IntelListResult {
  query: string;
  source: string;
  sort: string;
  total: number;
  items: IntelItem[];
}

export interface SchedulerStatus {
  enabled: boolean;
  interval_minutes: number;
  watchlist: string[];
  running: boolean;
  run_count: number;
  last_run_at: string | null;
  last_run_hhmm: string | null;
  next_run_at: string | null;
}
