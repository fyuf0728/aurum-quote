from typing import Generic, Literal, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")

RangeLiteral = Literal["1D", "5D", "1M", "1Y"]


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


class StockHistoryData(BaseModel):
    symbol: str
    range: RangeLiteral
    interval: str
    points: list[HistoryPoint]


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
