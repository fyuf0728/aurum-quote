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
