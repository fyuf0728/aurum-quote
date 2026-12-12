from __future__ import annotations

from contextlib import asynccontextmanager
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters import DataAdapter, MockDataAdapter, RealDataAdapter
from app.intel.adapter import normalize_ashare_query
from app.intel.db import DEFAULT_DB_PATH, IntelRepository
from app.intel.pipeline import run_ingest_with_report
from app.intel.scheduler import IntelScheduler
from app.normalizer import normalize_symbol
from app.quant.indicators import build_benchmark_comparison
from app.schemas import (
    CompareBenchmarkLiteral,
    Envelope,
    HealthResponse,
    IntelFetchRequest,
    IntelFetchResponse,
    IntelItemOut,
    IntelListResponse,
    IntelSortLiteral,
    IntelSourceFilter,
    RangeLiteral,
    ResponseMeta,
    SchedulerStatusResponse,
    StockHistoryData,
    StockMoneyFlowData,
    StockQuote,
    StockSearchData,
)

DATA_SOURCE = os.getenv("DATA_SOURCE", "real").strip().lower()
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "60"))
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "*")

if ALLOWED_ORIGINS_RAW.strip() == "*":
    ALLOWED_ORIGINS = ["*"]
else:
    ALLOWED_ORIGINS = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip()]

_scheduler = IntelScheduler()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _scheduler.start()
    try:
        yield
    finally:
        await _scheduler.stop()


app = FastAPI(
    title="Aurum Quote API",
    description="Decoupled Financial Market Quote API with Symbol Normalization, TTL Cache, and Deterministic Mock Engine.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

_mock_adapter = MockDataAdapter()
_adapter: DataAdapter = RealDataAdapter(_mock_adapter) if DATA_SOURCE == "real" else _mock_adapter

# Lightweight in-memory TTL cache: key -> (expire_monotonic, payload)
_cache: dict[str, tuple[float, Any]] = {}


def _cache_get(key: str) -> Any | None:
    entry = _cache.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if time.monotonic() > expires_at:
        _cache.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: Any) -> None:
    if len(_cache) > 512:
        _cache.clear()
    _cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, value)


_DEFAULT_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
STATIC_DIR = Path(os.getenv("STATIC_DIR", str(_DEFAULT_DIST)))
_HAS_SPA = (STATIC_DIR / "index.html").is_file()


@app.get("/", tags=["System"], response_model=None)
def root() -> Any:
    if _HAS_SPA:
        return FileResponse(STATIC_DIR / "index.html")
    return {
        "service": "aurum-quote-api",
        "docs": "/docs",
        "health": "/api/v1/health",
    }


@app.get("/api/v1/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service="aurum-quote-api",
        data_source=DATA_SOURCE,
        version="1.0.0",
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )


@app.get("/api/v1/stocks/search", response_model=Envelope[StockSearchData], tags=["Stocks"])
def search_stocks(
    q: str = Query(default="", max_length=32, description="Symbol prefix, Chinese name, or pinyin"),
    limit: int = Query(default=8, ge=1, le=20),
) -> Envelope[StockSearchData]:
    items, adapter_name, is_mock = _adapter.search(q, limit=limit)
    return Envelope(
        data=StockSearchData(query=q, items=items),
        meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=False),
    )


@app.get("/api/v1/stocks/{symbol}/quote", response_model=Envelope[StockQuote], tags=["Stocks"])
def get_stock_quote(symbol: str) -> Envelope[StockQuote]:
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache_key = f"quote:{norm.symbol}"
    cached = _cache_get(cache_key)
    if cached is not None:
        quote_data, adapter_name, is_mock = cached
        return Envelope(
            data=quote_data,
            meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=True),
        )

    quote_data, adapter_name, is_mock = _adapter.get_quote(norm)
    _cache_set(cache_key, (quote_data, adapter_name, is_mock))
    return Envelope(
        data=quote_data,
        meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=False),
    )


_BENCHMARK_NAMES: dict[str, str] = {
    "SH000300": "沪深300",
    "SH000001": "上证指数",
}


@app.get("/api/v1/stocks/{symbol}/history", response_model=Envelope[StockHistoryData], tags=["Stocks"])
def get_stock_history(
    symbol: str,
    range: RangeLiteral = Query(default="1D", description="Timeframe: 1D | 5D | 1M | 3M | 1Y"),
    compare: CompareBenchmarkLiteral = Query(
        default="none",
        description="Optional benchmark comparison on daily ranges: none | SH000300 | SH000001",
    ),
) -> Envelope[StockHistoryData]:
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache_key = f"history:{norm.symbol}:{range}:{compare}"
    cached = _cache_get(cache_key)
    if cached is not None:
        history_data, adapter_name, is_mock = cached
        return Envelope(
            data=history_data,
            meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=True),
        )

    history_data, adapter_name, is_mock = _adapter.get_history(norm, range)

    if compare != "none" and range in ("1M", "3M", "1Y"):
        bench_cache_key = f"history:{compare}:{range}:none"
        bench_cached = _cache_get(bench_cache_key)
        if bench_cached is not None:
            bench_history = bench_cached[0]
        else:
            bench_norm = normalize_symbol(compare)
            bench_history, bench_adapter, bench_mock = _adapter.get_history(bench_norm, range)
            _cache_set(bench_cache_key, (bench_history, bench_adapter, bench_mock))

        comparison = build_benchmark_comparison(
            stock_points=history_data.points,
            benchmark_points=bench_history.points,
            benchmark_symbol=compare,
            benchmark_name=_BENCHMARK_NAMES.get(compare, compare),
        )
        history_data = history_data.model_copy(update={"benchmark": comparison})

    _cache_set(cache_key, (history_data, adapter_name, is_mock))
    return Envelope(
        data=history_data,
        meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=False),
    )


@app.get("/api/v1/stocks/{symbol}/moneyflow", response_model=Envelope[StockMoneyFlowData], tags=["Stocks"])
def get_stock_moneyflow(
    symbol: str,
    days: int = Query(default=10, ge=5, le=20),
) -> Envelope[StockMoneyFlowData]:
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache_key = f"moneyflow:{norm.symbol}:{days}"
    cached = _cache_get(cache_key)
    if cached is not None:
        flow_data, adapter_name, is_mock = cached
        return Envelope(
            data=flow_data,
            meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=True),
        )

    if isinstance(_adapter, RealDataAdapter):
        flow_data, adapter_name, is_mock = _adapter.get_money_flow(norm, days=days)
    else:
        flow_data = StockMoneyFlowData(
            symbol=norm.symbol,
            supported=False,
            note="当前处于本地模拟模式，切换为真实行情源后可查看实时主力资金流向。",
        )
        adapter_name, is_mock = "mock_preset", True

    _cache_set(cache_key, (flow_data, adapter_name, is_mock))
    return Envelope(
        data=flow_data,
        meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=False),
    )


def _get_intel_db_path() -> Path:
    return Path(os.getenv("INTEL_DB_PATH", str(DEFAULT_DB_PATH)))


@app.post("/api/intel/fetch", response_model=IntelFetchResponse, tags=["Intel"])
def fetch_stock_intel(body: IntelFetchRequest) -> IntelFetchResponse:
    try:
        query_norm = normalize_ashare_query(body.query)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    from_sample = os.getenv("INTEL_USE_SAMPLE", "0") == "1"
    report, _ = run_ingest_with_report(
        query=query_norm,
        source=body.source,
        limit=body.limit,
        from_sample=from_sample,
        db_path=_get_intel_db_path(),
    )

    if report.stats.fetched == 0 and report.errors:
        raise HTTPException(
            status_code=502,
            detail=f"上游场外数据源请求失败: {'; '.join(report.errors)}",
        )

    return IntelFetchResponse(
        query=report.stats.query,
        source=report.stats.source,
        fetched=report.stats.fetched,
        inserted=report.stats.inserted,
        skipped=report.stats.skipped,
        skipped_hash=report.stats.skipped_hash,
        skipped_body_dup=report.stats.skipped_body_dup,
        total_stored=report.total_stored,
        sources_used=report.sources_used,
        errors=report.errors,
    )


@app.get("/api/intel", response_model=IntelListResponse, tags=["Intel"])
def list_stock_intel(
    query: str = Query(default="", max_length=32, description="A股代码或关键词，留空返回最新全部"),
    source: IntelSourceFilter = Query(default="all", description="来源过滤: all | eastmoney_news | cninfo_ann"),
    sort: IntelSortLiteral = Query(default="time", description="排序: time | hot"),
    limit: int = Query(default=50, ge=1, le=200),
) -> IntelListResponse:
    query_norm = ""
    if query.strip():
        try:
            query_norm = normalize_ashare_query(query)
        except ValueError:
            query_norm = query.strip()

    repo = IntelRepository(db_path=_get_intel_db_path())
    rows = repo.list_items(
        query=query_norm or None,
        source=source,
        sort=sort,
        limit=limit,
    )
    items = [IntelItemOut(**r) for r in rows]
    return IntelListResponse(
        query=query_norm,
        source=source,
        sort=sort,
        total=len(items),
        items=items,
    )


@app.get("/api/intel/scheduler", response_model=SchedulerStatusResponse, tags=["Intel"])
def get_scheduler_status() -> SchedulerStatusResponse:
    s = _scheduler.state
    return SchedulerStatusResponse(
        enabled=s.enabled,
        interval_minutes=s.interval_minutes,
        watchlist=s.watchlist,
        running=s.running,
        run_count=s.run_count,
        last_run_at=s.last_run_at,
        last_run_hhmm=s.last_run_hhmm,
        next_run_at=s.next_run_at,
        last_summary=s.last_summary,
    )


@app.post("/api/intel/scheduler/run", response_model=SchedulerStatusResponse, tags=["Intel"])
def trigger_scheduler_now() -> SchedulerStatusResponse:
    s = _scheduler.run_once_sync(db_path=_get_intel_db_path())
    return SchedulerStatusResponse(
        enabled=s.enabled,
        interval_minutes=s.interval_minutes,
        watchlist=s.watchlist,
        running=s.running,
        run_count=s.run_count,
        last_run_at=s.last_run_at,
        last_run_hhmm=s.last_run_hhmm,
        next_run_at=s.next_run_at,
        last_summary=s.last_summary,
    )


if _HAS_SPA and (STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

