from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters import DataAdapter, MockDataAdapter, RealDataAdapter
from app.normalizer import normalize_symbol
from app.schemas import (
    Envelope,
    HealthResponse,
    RangeLiteral,
    ResponseMeta,
    StockHistoryData,
    StockQuote,
    StockSearchData,
)

DATA_SOURCE = os.getenv("DATA_SOURCE", "mock").strip().lower()
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "60"))
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "*")

if ALLOWED_ORIGINS_RAW.strip() == "*":
    ALLOWED_ORIGINS = ["*"]
else:
    ALLOWED_ORIGINS = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip()]

app = FastAPI(
    title="Aurum Quote API",
    description="Decoupled Financial Market Quote API with Symbol Normalization, TTL Cache, and Deterministic Mock Engine.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],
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


@app.get("/api/v1/stocks/{symbol}/history", response_model=Envelope[StockHistoryData], tags=["Stocks"])
def get_stock_history(
    symbol: str,
    range: RangeLiteral = Query(default="1D", description="Timeframe: 1D | 5D | 1M | 1Y"),
) -> Envelope[StockHistoryData]:
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache_key = f"history:{norm.symbol}:{range}"
    cached = _cache_get(cache_key)
    if cached is not None:
        history_data, adapter_name, is_mock = cached
        return Envelope(
            data=history_data,
            meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=True),
        )

    history_data, adapter_name, is_mock = _adapter.get_history(norm, range)
    _cache_set(cache_key, (history_data, adapter_name, is_mock))
    return Envelope(
        data=history_data,
        meta=ResponseMeta(adapter=adapter_name, is_mock=is_mock, cached=False),
    )


if _HAS_SPA and (STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

