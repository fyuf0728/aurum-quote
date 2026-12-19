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

export interface FusionStatus {
  configured: boolean;
  model: string;
  host: string;
  env_hint: string;
  daily_tokens_used?: number;
  daily_token_budget?: number;
}

export interface FusionAudit {
  anchor_time: string;
  lookback_days: number;
  window_start: string;
  decay_lambda: number;
  total_candidate_news: number;
  aligned_news_count: number;
  excluded_future_news_count: number;
  excluded_too_old_news_count: number;
  excluded_future_news_samples: string[];
  total_candidate_bars: number;
  aligned_bars_count: number;
  excluded_future_bars_count: number;
  last_closed_bar_time: string;
  assertion_passed: boolean;
}

export interface FusionOnMarket {
  anchor_close: number;
  last_bar_time: string;
  horizon_bars: number;
  num_paths: number;
  mu_ret: number;
  sigma_vol: number;
  hist_vol_median: number;
  p_up_in: number;
  q05_ret: number;
  q25_ret: number;
  q75_ret: number;
  q95_ret: number;
  price_q05: number;
  price_q25: number;
  price_q75: number;
  price_q95: number;
  tech_bias: number;
  tech_summary: string;
  ma_signal: string;
  macd_signal: string;
  rsi_signal: string;
  latest_main_flow: number | null;
}

export interface FusionQuantNewsItem {
  news_id: string;
  published_at: string;
  age_hours: number;
  decay_weight: number;
  session_bucket: string;
  source: string;
  media_name: string;
  title: string;
  url: string;
  event_type: string;
  direction: "BULLISH" | "NEUTRAL" | "BEARISH";
  polarity_score: number;
  impact_intensity: number;
  confidence: number;
  half_life_bars: number;
  evidence_span: string;
  effective_weight: number;
  dedup_factor?: number;
}

export interface FusionOffMarket {
  s_ext: number;
  i_ext: number;
  d_ext: number;
  avg_confidence: number;
  bullish_count: number;
  neutral_count: number;
  bearish_count: number;
  deduplicated_count?: number;
  items: FusionQuantNewsItem[];
}

export interface FusionScore {
  z_in: number;
  z_ext: number;
  vol_gate: number;
  z_total: number;
  p_fusion: number;
  csi: number;
  regime: string;
  quadrant_code: string;
  quadrant_title: string;
  quadrant_desc: string;
  formula_trace: string;
}

export interface FusionReportSections {
  market_state: string;
  news_impact: string;
  fusion_verdict: string;
  risk_watch: string;
}

export interface FusionLLMUsage {
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  total_tokens: number;
  elapsed_ms: number;
}

export interface GraphNewsNode {
  id: string;
  title: string;
  published_at: string;
  event_type: string;
  direction: "BULLISH" | "NEUTRAL" | "BEARISH";
  polarity_score: number;
  impact_intensity: number;
  evidence_span: string;
}

export interface GraphAnomalyNode {
  id: string;
  date: string;
  close: number;
  pct_change: number;
  anomaly_type: string;
  detail: string;
  severity: number;
}

export interface GraphEdge {
  source_id: string;
  target_id: string;
  mechanism: string;
  lag_hours: number;
  direction: "BULLISH" | "NEUTRAL" | "BEARISH";
  strength: number;
  evidence_span: string;
}

export interface EventGraphData {
  news_nodes: GraphNewsNode[];
  anomaly_nodes: GraphAnomalyNode[];
  edges: GraphEdge[];
  disclaimer: string;
}

export interface FusionAnalyzeResult {
  symbol: string;
  stock_name: string;
  generated_at: string;
  llm_model: string;
  llm_host: string;
  market_data_source?: string;
  cached?: boolean;
  llm_usage?: FusionLLMUsage;
  audit: FusionAudit;
  on_market: FusionOnMarket;
  off_market: FusionOffMarket;
  fusion: FusionScore;
  report_sections: FusionReportSections;
  markdown_report: string;
  event_graph?: EventGraphData | null;
}

export interface DebateRoleData {
  role: string;
  stance: string;
  summary: string;
  key_points: string[];
  cited_news: string[];
}

export interface JudgeVerdictData {
  bull_weight_pct: number;
  bear_weight_pct: number;
  confidence: string;
  fact_check_passed: boolean;
  verdict: string;
  invalidation_conditions: string[];
}

export interface FusionDebateResult {
  symbol: string;
  stock_name: string;
  anchor_time: string;
  llm_model: string;
  cached?: boolean;
  llm_usage?: FusionLLMUsage;
  bull: DebateRoleData;
  bear: DebateRoleData;
  judge: JudgeVerdictData;
}

export interface AblationGroupMetric {
  name: string;
  feature_set: string;
  feature_count: number;
  accuracy_pct: number;
  auc: number;
  rank_ic: number;
  brier_score: number;
}

export interface RollingFoldMetric {
  fold: number;
  train_start: string;
  train_end: string;
  val_start: string;
  val_end: string;
  train_size: number;
  val_size: number;
  fusion_acc_pct: number;
  onmarket_acc_pct: number;
}

export interface FeatureImportanceMetric {
  feature: string;
  modality: string;
  weight: number;
}

export interface CalibrationSummaryMetric {
  eval_samples: number;
  val_period: string;
  horizon_days: number;
  raw_accuracy_pct: number;
  raw_auc: number;
  raw_brier: number;
  raw_ece: number;
  cal_accuracy_pct: number;
  cal_auc: number;
  cal_brier: number;
  cal_ece: number;
  note: string;
}

export interface FusionAblationResult {
  symbol: string;
  stock_name: string;
  total_samples: number;
  news_covered_days: number;
  horizon_days: number;
  split_protocol: string;
  zero_leakage_verified: boolean;
  groups: AblationGroupMetric[];
  folds: RollingFoldMetric[];
  top_features: FeatureImportanceMetric[];
  calibration?: CalibrationSummaryMetric | null;
  conclusion: string;
}
