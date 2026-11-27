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
