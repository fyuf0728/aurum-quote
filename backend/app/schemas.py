from typing import Generic, Literal, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")

RangeLiteral = Literal["1D", "5D", "1M", "3M", "1Y"]
CompareBenchmarkLiteral = Literal["none", "SH000300", "SH000001"]


class ResponseMeta(BaseModel):
    adapter: str = Field(..., description="Data adapter identifier, e.g. mock_preset / deterministic_mock / yfinance")
    is_mock: bool = Field(..., description="Whether data is simulated or degraded to mock")
    cached: bool = Field(default=False, description="Whether served from in-memory TTL cache")
    fallback_reason: str | None = Field(default=None, description="Populated if real adapter degraded to mock")


class Envelope(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T
    meta: ResponseMeta


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "aurum-quote-api"
    data_source: str
    version: str = "1.0.0"
    timestamp: str


class StockSearchItem(BaseModel):
    symbol: str
    name: str
    exchange: str
    market: str
    currency: str


class StockSearchData(BaseModel):
    query: str
    items: list[StockSearchItem]


class StockQuote(BaseModel):
    symbol: str
    name: str
    exchange: str
    market: str
    currency: str
    price: float
    change: float
    change_pct: float
    open: float
    prev_close: float
    high: float
    low: float
    volume: int
    turnover: float
    pe_ttm: float | None = None
    market_cap: float | None = None
    updated_at: str


class HistoryPoint(BaseModel):
    time: int | str = Field(..., description="UNIX timestamp (seconds) for intraday, or YYYY-MM-DD for daily")
    open: float
    high: float
    low: float
    close: float
    volume: int
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    boll_upper: float | None = None
    boll_mid: float | None = None
    boll_lower: float | None = None
    macd_dif: float | None = None
    macd_dea: float | None = None
    macd_hist: float | None = None
    rsi6: float | None = None
    rsi12: float | None = None
    rsi24: float | None = None


class IndicatorSummary(BaseModel):
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    boll_upper: float | None = None
    boll_mid: float | None = None
    boll_lower: float | None = None
    macd_dif: float | None = None
    macd_dea: float | None = None
    macd_hist: float | None = None
    rsi6: float | None = None
    rsi12: float | None = None
    rsi24: float | None = None
    ma_signal: str = "数据不足"
    macd_signal: str = "数据不足"
    rsi_signal: str = "数据不足"


class ChartMarker(BaseModel):
    time: int | str
    kind: Literal["limit_up", "limit_down", "vol_spike", "limit_up_vol", "limit_down_vol"]
    label: str
    position: Literal["aboveBar", "belowBar"]
    detail: str
    pct_change: float | None = None
    vol_ratio: float | None = None


class KitFeatureSnapshot(BaseModel):
    as_of: str
    r_gap: float
    r_body: float
    r_up: float
    r_dn: float
    v_rel: float
    vol_20d_ann_pct: float | None = None
    up_ratio_20d_pct: float | None = None
    limit_up_count: int = 0
    limit_down_count: int = 0
    vol_spike_count: int = 0


class BenchmarkPoint(BaseModel):
    time: str
    stock_pct: float
    benchmark_pct: float


class BenchmarkComparison(BaseModel):
    benchmark_symbol: str
    benchmark_name: str
    stock_return_pct: float
    benchmark_return_pct: float
    excess_return_pct: float
    points: list[BenchmarkPoint]


class MoneyFlowDay(BaseModel):
    date: str
    close: float
    change_pct: float
    net_amount: float
    net_ratio_pct: float
    main_net: float
    super_large_net: float
    large_net: float
    medium_net: float
    small_net: float


class StockMoneyFlowData(BaseModel):
    symbol: str
    supported: bool
    note: str | None = None
    latest: MoneyFlowDay | None = None
    days: list[MoneyFlowDay] = Field(default_factory=list)


class StockHistoryData(BaseModel):
    symbol: str
    range: RangeLiteral
    interval: str
    points: list[HistoryPoint]
    indicators: IndicatorSummary | None = None
    markers: list[ChartMarker] = Field(default_factory=list)
    kit_features: KitFeatureSnapshot | None = None
    benchmark: BenchmarkComparison | None = None


IntelSourceRequest = Literal["eastmoney", "cninfo", "all"]
IntelSourceFilter = Literal["all", "eastmoney_news", "cninfo_ann"]
IntelSortLiteral = Literal["time", "hot"]


class IntelFetchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=32, description="A股代码或关键词，如 600519 / 贵州茅台")
    source: IntelSourceRequest = Field(default="eastmoney", description="数据源: eastmoney | cninfo | all")
    limit: int = Field(default=15, ge=1, le=50)


class IntelFetchResponse(BaseModel):
    query: str
    source: str
    fetched: int
    inserted: int
    skipped: int
    skipped_hash: int
    skipped_body_dup: int
    total_stored: int
    sources_used: list[str]
    errors: list[str] = Field(default_factory=list)


class IntelItemOut(BaseModel):
    id: int
    stock_code: str
    source: str
    title: str
    raw_title: str
    raw_content: str
    clean_content: str
    url: str
    media_name: str
    content_hash: str
    hot_score: int = 50
    hot_breakdown: str = ""
    published_at: str
    fetched_at: str


class IntelListResponse(BaseModel):
    query: str
    source: str
    sort: str
    total: int
    items: list[IntelItemOut]


class SchedulerStockSummary(BaseModel):
    stock_code: str
    fetched: int
    inserted: int
    skipped: int
    error: str | None = None


class SchedulerStatusResponse(BaseModel):
    enabled: bool
    interval_minutes: int
    watchlist: list[str]
    running: bool
    run_count: int
    last_run_at: str | None = None
    last_run_hhmm: str | None = None
    next_run_at: str | None = None
    last_summary: list[SchedulerStockSummary] = Field(default_factory=list)


class FusionStatusResponse(BaseModel):
    configured: bool
    model: str
    host: str
    env_hint: str = "backend/.env"
    daily_tokens_used: int = 0
    daily_token_budget: int = 150000


class FusionAnalyzeRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=24, description="股票代码，如 SH600519 / 600519")
    anchor_time: str | None = Field(
        default=None,
        description="决策锚点（YYYY-MM-DD HH:MM），留空默认最新已收盘交易日 15:00",
    )
    lookback_days: int = Field(default=10, ge=1, le=30)
    max_news: int = Field(default=50, ge=1, le=100)
    refresh_news: bool = Field(default=False, description="分析前是否主动抓取一次最新新闻/公告")
    force_refresh: bool = Field(default=False, description="是否忽略缓存强制重新调用大模型生成")


class FusionAuditOut(BaseModel):
    anchor_time: str
    lookback_days: int
    window_start: str
    decay_lambda: float
    total_candidate_news: int
    aligned_news_count: int
    excluded_future_news_count: int
    excluded_too_old_news_count: int
    excluded_future_news_samples: list[str] = Field(default_factory=list)
    total_candidate_bars: int
    aligned_bars_count: int
    excluded_future_bars_count: int
    last_closed_bar_time: str
    assertion_passed: bool


class FusionOnMarketOut(BaseModel):
    anchor_close: float
    last_bar_time: str
    horizon_bars: int
    num_paths: int
    mu_ret: float
    sigma_vol: float
    hist_vol_median: float
    p_up_in: float
    q05_ret: float
    q25_ret: float
    q75_ret: float
    q95_ret: float
    price_q05: float
    price_q25: float
    price_q75: float
    price_q95: float
    tech_bias: float
    tech_summary: str
    ma_signal: str
    macd_signal: str
    rsi_signal: str
    latest_main_flow: float | None = None


class FusionQuantNewsItemOut(BaseModel):
    news_id: str
    published_at: str
    age_hours: float
    decay_weight: float
    session_bucket: str
    source: str
    media_name: str
    title: str
    url: str
    event_type: str
    direction: str
    polarity_score: float
    impact_intensity: float
    confidence: float
    half_life_bars: int
    evidence_span: str
    effective_weight: float
    dedup_factor: float = 1.0


class FusionOffMarketOut(BaseModel):
    s_ext: float
    i_ext: float
    d_ext: float
    avg_confidence: float
    bullish_count: int
    neutral_count: int
    bearish_count: int
    deduplicated_count: int = 0
    items: list[FusionQuantNewsItemOut] = Field(default_factory=list)


class FusionScoreOut(BaseModel):
    z_in: float
    z_ext: float
    vol_gate: float
    z_total: float
    p_fusion: float
    csi: float
    regime: str
    quadrant_code: str
    quadrant_title: str
    quadrant_desc: str
    formula_trace: str


class FusionReportSectionsOut(BaseModel):
    market_state: str = ""
    news_impact: str = ""
    fusion_verdict: str = ""
    risk_watch: str = ""


class FusionLLMUsageOut(BaseModel):
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    elapsed_ms: int = 0


class GraphNewsNodeOut(BaseModel):
    id: str
    title: str
    published_at: str
    event_type: str
    direction: str
    polarity_score: float
    impact_intensity: float
    evidence_span: str


class GraphAnomalyNodeOut(BaseModel):
    id: str
    date: str
    close: float
    pct_change: float
    anomaly_type: str
    detail: str
    severity: float


class GraphEdgeOut(BaseModel):
    source_id: str
    target_id: str
    mechanism: str
    lag_hours: float
    direction: str
    strength: float
    evidence_span: str


class EventGraphOut(BaseModel):
    news_nodes: list[GraphNewsNodeOut] = Field(default_factory=list)
    anomaly_nodes: list[GraphAnomalyNodeOut] = Field(default_factory=list)
    edges: list[GraphEdgeOut] = Field(default_factory=list)
    disclaimer: str = ""


class FusionAnalyzeResponse(BaseModel):
    symbol: str
    stock_name: str
    generated_at: str
    llm_model: str
    llm_host: str
    market_data_source: str = "real"
    cached: bool = False
    llm_usage: FusionLLMUsageOut = Field(default_factory=FusionLLMUsageOut)
    audit: FusionAuditOut
    on_market: FusionOnMarketOut
    off_market: FusionOffMarketOut
    fusion: FusionScoreOut
    report_sections: FusionReportSectionsOut
    markdown_report: str
    event_graph: EventGraphOut | None = None


class FusionDebateRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=24)
    anchor_time: str | None = None
    lookback_days: int = Field(default=10, ge=1, le=30)
    max_news: int = Field(default=50, ge=1, le=100)
    force_refresh: bool = False


class DebateRoleOut(BaseModel):
    role: str
    stance: str
    summary: str
    key_points: list[str] = Field(default_factory=list)
    cited_news: list[str] = Field(default_factory=list)


class JudgeVerdictOut(BaseModel):
    bull_weight_pct: int
    bear_weight_pct: int
    confidence: str
    fact_check_passed: bool
    verdict: str
    invalidation_conditions: list[str] = Field(default_factory=list)


class FusionDebateResponse(BaseModel):
    symbol: str
    stock_name: str
    anchor_time: str
    llm_model: str
    cached: bool = False
    llm_usage: FusionLLMUsageOut = Field(default_factory=FusionLLMUsageOut)
    bull: DebateRoleOut
    bear: DebateRoleOut
    judge: JudgeVerdictOut


class AblationGroupOut(BaseModel):
    name: str
    feature_set: str
    feature_count: int
    accuracy_pct: float
    auc: float
    rank_ic: float
    brier_score: float


class RollingFoldOut(BaseModel):
    fold: int
    train_start: str
    train_end: str
    val_start: str
    val_end: str
    train_size: int
    val_size: int
    fusion_acc_pct: float
    onmarket_acc_pct: float


class FeatureImportanceOut(BaseModel):
    feature: str
    modality: str
    weight: float


class CalibrationSummaryOut(BaseModel):
    eval_samples: int
    val_period: str
    horizon_days: int
    raw_accuracy_pct: float
    raw_auc: float
    raw_brier: float
    raw_ece: float
    cal_accuracy_pct: float
    cal_auc: float
    cal_brier: float
    cal_ece: float
    note: str


class FusionAblationResponse(BaseModel):
    symbol: str
    stock_name: str
    total_samples: int
    news_covered_days: int
    horizon_days: int
    split_protocol: str
    zero_leakage_verified: bool
    groups: list[AblationGroupOut] = Field(default_factory=list)
    folds: list[RollingFoldOut] = Field(default_factory=list)
    top_features: list[FeatureImportanceOut] = Field(default_factory=list)
    calibration: CalibrationSummaryOut | None = None
    conclusion: str = ""
