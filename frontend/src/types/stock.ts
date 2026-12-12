export type TimeRange = "1D" | "5D" | "1M" | "3M" | "1Y";
export type ChartMode = "area" | "candle";
export type SubIndicatorMode = "MACD" | "RSI" | "NONE";
export type CompareBenchmark = "none" | "SH000300" | "SH000001";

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
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
  ma60?: number | null;
  boll_upper?: number | null;
  boll_mid?: number | null;
  boll_lower?: number | null;
  macd_dif?: number | null;
  macd_dea?: number | null;
  macd_hist?: number | null;
  rsi6?: number | null;
  rsi12?: number | null;
  rsi24?: number | null;
}

export interface IndicatorSummary {
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
  ma60: number | null;
  boll_upper: number | null;
  boll_mid: number | null;
  boll_lower: number | null;
  macd_dif: number | null;
  macd_dea: number | null;
  macd_hist: number | null;
  rsi6: number | null;
  rsi12: number | null;
  rsi24: number | null;
  ma_signal: string;
  macd_signal: string;
  rsi_signal: string;
}

export interface ChartMarker {
  time: number | string;
  kind: "limit_up" | "limit_down" | "vol_spike" | "limit_up_vol" | "limit_down_vol";
  label: string;
  position: "aboveBar" | "belowBar";
  detail: string;
  pct_change?: number | null;
  vol_ratio?: number | null;
}

export interface KitFeatureSnapshot {
  as_of: string;
  r_gap: number;
  r_body: number;
  r_up: number;
  r_dn: number;
  v_rel: number;
  vol_20d_ann_pct: number | null;
  up_ratio_20d_pct: number | null;
  limit_up_count: number;
  limit_down_count: number;
  vol_spike_count: number;
}

export interface BenchmarkPoint {
  time: string;
  stock_pct: number;
  benchmark_pct: number;
}

export interface BenchmarkComparison {
  benchmark_symbol: string;
  benchmark_name: string;
  stock_return_pct: number;
  benchmark_return_pct: number;
  excess_return_pct: number;
  points: BenchmarkPoint[];
}

export interface MoneyFlowDay {
  date: string;
  close: number;
  change_pct: number;
  net_amount: number;
  net_ratio_pct: number;
  main_net: number;
  super_large_net: number;
  large_net: number;
  medium_net: number;
  small_net: number;
}

export interface StockMoneyFlowData {
  symbol: string;
  supported: boolean;
  note?: string | null;
  latest?: MoneyFlowDay | null;
  days: MoneyFlowDay[];
}

export interface StockHistoryData {
  symbol: string;
  range: TimeRange;
  interval: string;
  points: HistoryPoint[];
  indicators?: IndicatorSummary | null;
  markers?: ChartMarker[];
  kit_features?: KitFeatureSnapshot | null;
  benchmark?: BenchmarkComparison | null;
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
