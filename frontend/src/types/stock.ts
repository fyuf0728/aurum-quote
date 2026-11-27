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
