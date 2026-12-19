from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import asdict
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters import DataAdapter, MockDataAdapter, RealDataAdapter
from app.fusion import (
    AlignedDataset,
    FusionAnalysisResult,
    LLMCallError,
    LLMNotConfiguredError,
    OpenAICompatibleLLMClient,
    QuantifiedNewsItem,
    build_aligned_dataset,
    build_event_anomaly_graph,
    compute_fusion_score,
    compute_onmarket_signal,
    get_llm_config,
    quantify_aligned_news_with_llm,
    run_fusion_pipeline,
    run_multi_agent_debate,
    run_rolling_ablation,
)
from app.fusion.ablation import _lexicon_polarity
from app.intel.adapter import normalize_ashare_query
from app.intel.db import DEFAULT_DB_PATH, IntelRepository
from app.intel.pipeline import run_ingest_with_report
from app.intel.scheduler import IntelScheduler
from app.normalizer import normalize_symbol
from app.quant.indicators import build_benchmark_comparison
from app.schemas import (
    AblationGroupOut,
    CalibrationSummaryOut,
    CompareBenchmarkLiteral,
    DebateRoleOut,
    Envelope,
    EventGraphOut,
    FeatureImportanceOut,
    FusionAblationResponse,
    FusionAnalyzeRequest,
    FusionAnalyzeResponse,
    FusionAuditOut,
    FusionDebateRequest,
    FusionDebateResponse,
    FusionLLMUsageOut,
    FusionOffMarketOut,
    FusionOnMarketOut,
    FusionQuantNewsItemOut,
    FusionReportSectionsOut,
    FusionScoreOut,
    FusionStatusResponse,
    GraphAnomalyNodeOut,
    GraphEdgeOut,
    GraphNewsNodeOut,
    HealthResponse,
    IntelFetchRequest,
    IntelFetchResponse,
    IntelItemOut,
    IntelListResponse,
    IntelSortLiteral,
    IntelSourceFilter,
    JudgeVerdictOut,
    RangeLiteral,
    ResponseMeta,
    RollingFoldOut,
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
FUSION_CACHE_TTL_SECONDS = int(os.getenv("FUSION_CACHE_TTL_SECONDS", "1800"))
_fusion_cache: dict[str, tuple[float, FusionAnalyzeResponse]] = {}
_fusion_raw_cache: dict[str, tuple[float, tuple[AlignedDataset, FusionAnalysisResult]]] = {}
_debate_cache: dict[str, tuple[float, FusionDebateResponse]] = {}
_ablation_cache: dict[str, tuple[float, FusionAblationResponse]] = {}
_inflight_guard = threading.Lock()
_inflight_locks: dict[str, threading.Lock] = {}

# Daily LLM token budget guard (resets each Beijing calendar day) to prevent runaway quota drain
FUSION_DAILY_TOKEN_BUDGET = int(os.getenv("FUSION_DAILY_TOKEN_BUDGET", "150000"))
_budget_lock = threading.Lock()
_budget_state: dict[str, Any] = {"day": "", "used": 0}


def _cn_today_str() -> str:
    return datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")


def _get_daily_tokens_used() -> int:
    today = _cn_today_str()
    with _budget_lock:
        if _budget_state["day"] != today:
            _budget_state["day"] = today
            _budget_state["used"] = 0
        return int(_budget_state["used"])


def _check_daily_token_budget() -> None:
    if FUSION_DAILY_TOKEN_BUDGET <= 0:
        return
    used = _get_daily_tokens_used()
    if used >= FUSION_DAILY_TOKEN_BUDGET:
        raise HTTPException(
            status_code=429,
            detail=f"今日大模型 Token 消耗已达预算上限（{used:,} / {FUSION_DAILY_TOKEN_BUDGET:,}），已自动熔断保护额度。",
        )


def _record_daily_tokens(tokens: int) -> None:
    if tokens <= 0:
        return
    today = _cn_today_str()
    with _budget_lock:
        if _budget_state["day"] != today:
            _budget_state["day"] = today
            _budget_state["used"] = 0
        _budget_state["used"] = int(_budget_state["used"]) + int(tokens)


def _guard_real_market_history(hist_source: str, hist_fallback: bool) -> None:
    if DATA_SOURCE == "real" and (hist_fallback or str(hist_source).startswith("mock")):
        raise HTTPException(
            status_code=503,
            detail="真实历史行情源暂时不可达，已阻止模拟行情进入正式融合分析，请稍后重试。",
        )


def _latest_fetched_at(news_rows: list[dict[str, Any]]) -> str:
    vals = [str(r.get("fetched_at") or "").strip() for r in news_rows if r.get("fetched_at")]
    return max(vals) if vals else ""


def _get_inflight_lock(key: str) -> threading.Lock:
    with _inflight_guard:
        if len(_inflight_locks) > 128:
            _inflight_locks.clear()
        lock = _inflight_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _inflight_locks[key] = lock
        return lock


def _ttl_get(store: dict[str, tuple[float, Any]], key: str) -> Any | None:
    entry = store.get(key)
    if not entry:
        return None
    expires_at, val = entry
    if time.monotonic() > expires_at:
        store.pop(key, None)
        return None
    return val


def _ttl_set(store: dict[str, tuple[float, Any]], key: str, val: Any) -> None:
    if len(store) > 64:
        store.clear()
    store[key] = (time.monotonic() + FUSION_CACHE_TTL_SECONDS, val)


def _fusion_cache_get(key: str) -> FusionAnalyzeResponse | None:
    return _ttl_get(_fusion_cache, key)


def _fusion_cache_set(key: str, val: FusionAnalyzeResponse) -> None:
    _ttl_set(_fusion_cache, key, val)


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


@app.get("/api/fusion/status", response_model=FusionStatusResponse, tags=["Fusion"])
def get_fusion_status() -> FusionStatusResponse:
    cfg = get_llm_config()
    return FusionStatusResponse(
        configured=cfg.configured,
        model=cfg.model,
        host=cfg.host_display,
        daily_tokens_used=_get_daily_tokens_used(),
        daily_token_budget=FUSION_DAILY_TOKEN_BUDGET,
    )


@app.post("/api/fusion/analyze", response_model=FusionAnalyzeResponse, tags=["Fusion"])
def analyze_stock_fusion(body: FusionAnalyzeRequest) -> FusionAnalyzeResponse:
    try:
        norm = normalize_symbol(body.symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    anchor_key = (body.anchor_time or "latest").strip()
    fusion_key = f"fusion:{norm.symbol}:{anchor_key}:{body.lookback_days}:{body.max_news}"
    if not body.force_refresh and not body.refresh_news:
        cached_resp = _fusion_cache_get(fusion_key)
        if cached_resp is not None:
            return cached_resp.model_copy(update={"cached": True})

    # Coalesce concurrent identical requests so two tabs never double-bill LLM tokens
    req_lock = _get_inflight_lock(fusion_key)
    with req_lock:
        if not body.force_refresh and not body.refresh_news:
            cached_resp = _fusion_cache_get(fusion_key)
            if cached_resp is not None:
                return cached_resp.model_copy(update={"cached": True})

        code6 = norm.symbol[2:] if norm.market == "CN" and len(norm.symbol) == 8 else norm.symbol
        db_path = _get_intel_db_path()

        # 1. Gather on-market daily OHLCV (full 1Y history) & capital flow
        quote_data, _, _ = _adapter.get_quote(norm)
        history_data, hist_source, hist_fallback = _adapter.get_history(norm, "1Y")
        _guard_real_market_history(hist_source, hist_fallback)
        _check_daily_token_budget()

        moneyflow_days = []
        if isinstance(_adapter, RealDataAdapter):
            flow_data, _, _ = _adapter.get_money_flow(norm, days=15)
            if flow_data.supported:
                moneyflow_days = flow_data.days

        # 2. Gather off-market news & filings from Step-2 SQLite store (optionally refresh first)
        repo = IntelRepository(db_path=db_path)
        news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)
        if (body.refresh_news or not news_rows) and norm.market == "CN":
            try:
                run_ingest_with_report(
                    query=code6,
                    source="all",
                    limit=15,
                    from_sample=os.getenv("INTEL_USE_SAMPLE", "0") == "1",
                    db_path=db_path,
                )
                news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)
            except Exception:  # noqa: BLE001
                pass

        # 3. Strictly align both modalities <= T_anchor (hard assertions inside)
        try:
            aligned = build_aligned_dataset(
                symbol=norm.symbol,
                raw_bars=history_data.points,
                raw_news_rows=news_rows,
                raw_moneyflow_days=moneyflow_days,
                anchor_time=body.anchor_time,
                lookback_days=body.lookback_days,
                max_news=body.max_news,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # 4. Run LLM quantification + explicit fusion formula + evidence-constrained report
        try:
            result = run_fusion_pipeline(
                symbol=norm.symbol,
                stock_name=quote_data.name,
                aligned=aligned,
                market_data_source=str(hist_source),
                latest_news_fetched_at=_latest_fetched_at(news_rows),
            )
            _record_daily_tokens(int(result.llm_usage.get("total_tokens", 0)))
        except LLMNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except LLMCallError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        eg_out = None
        if result.event_graph is not None:
            eg_out = EventGraphOut(
                news_nodes=[GraphNewsNodeOut(**asdict(n)) for n in result.event_graph.news_nodes],
                anomaly_nodes=[GraphAnomalyNodeOut(**asdict(a)) for a in result.event_graph.anomaly_nodes],
                edges=[GraphEdgeOut(**asdict(e)) for e in result.event_graph.edges],
                disclaimer=result.event_graph.disclaimer,
            )

        response = FusionAnalyzeResponse(
            symbol=result.symbol,
            stock_name=result.stock_name,
            generated_at=result.generated_at,
            llm_model=result.llm_model,
            llm_host=result.llm_host,
            market_data_source=str(hist_source),
            cached=False,
            llm_usage=FusionLLMUsageOut(**result.llm_usage),
            audit=FusionAuditOut(**result.audit),
            on_market=FusionOnMarketOut(**asdict(result.on_market)),
            off_market=FusionOffMarketOut(
                s_ext=result.off_market.s_ext,
                i_ext=result.off_market.i_ext,
                d_ext=result.off_market.d_ext,
                avg_confidence=result.off_market.avg_confidence,
                bullish_count=result.off_market.bullish_count,
                neutral_count=result.off_market.neutral_count,
                bearish_count=result.off_market.bearish_count,
                deduplicated_count=result.off_market.deduplicated_count,
                items=[FusionQuantNewsItemOut(**asdict(it)) for it in result.off_market.items],
            ),
            fusion=FusionScoreOut(**asdict(result.fusion)),
            report_sections=FusionReportSectionsOut(**result.report_sections),
            markdown_report=result.markdown_report,
            event_graph=eg_out,
        )
        _fusion_cache_set(fusion_key, response)
        _ttl_set(_fusion_raw_cache, fusion_key, (aligned, result))
        return response


@app.post("/api/fusion/debate", response_model=FusionDebateResponse, tags=["Fusion"])
def debate_stock_fusion(body: FusionDebateRequest) -> FusionDebateResponse:
    try:
        norm = normalize_symbol(body.symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    anchor_key = (body.anchor_time or "latest").strip()
    fusion_key = f"fusion:{norm.symbol}:{anchor_key}:{body.lookback_days}:{body.max_news}"
    debate_key = f"debate:{norm.symbol}:{anchor_key}:{body.lookback_days}"

    if not body.force_refresh:
        cached_debate = _ttl_get(_debate_cache, debate_key)
        if cached_debate is not None:
            return cached_debate.model_copy(update={"cached": True})

    raw_entry = _ttl_get(_fusion_raw_cache, fusion_key)
    client = OpenAICompatibleLLMClient()
    try:
        client.ensure_configured()
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    _check_daily_token_budget()

    if raw_entry is not None:
        aligned, cached_res = raw_entry
        stock_name = cached_res.stock_name
        on_market = cached_res.on_market
        off_market = cached_res.off_market
        fusion = cached_res.fusion
    else:
        code6 = norm.symbol[2:] if norm.market == "CN" and len(norm.symbol) == 8 else norm.symbol
        db_path = _get_intel_db_path()
        quote_data, _, _ = _adapter.get_quote(norm)
        stock_name = quote_data.name
        history_data, hist_source, hist_fallback = _adapter.get_history(norm, "1Y")
        _guard_real_market_history(hist_source, hist_fallback)
        moneyflow_days = []
        if isinstance(_adapter, RealDataAdapter):
            flow_data, _, _ = _adapter.get_money_flow(norm, days=15)
            if flow_data.supported:
                moneyflow_days = flow_data.days
        repo = IntelRepository(db_path=db_path)
        news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)
        try:
            aligned = build_aligned_dataset(
                symbol=norm.symbol,
                raw_bars=history_data.points,
                raw_news_rows=news_rows,
                raw_moneyflow_days=moneyflow_days,
                anchor_time=body.anchor_time,
                lookback_days=body.lookback_days,
                max_news=body.max_news,
            )
            on_market = compute_onmarket_signal(aligned)
            off_market = quantify_aligned_news_with_llm(
                symbol=norm.symbol,
                stock_name=stock_name,
                anchor_time=aligned.audit.anchor_time,
                aligned_news=aligned.news,
                llm_client=client,
            )
            fusion = compute_fusion_score(on_market=on_market, off_market=off_market)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except LLMCallError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    try:
        debate = run_multi_agent_debate(
            symbol=norm.symbol,
            stock_name=stock_name,
            aligned=aligned,
            on_market=on_market,
            off_market=off_market,
            fusion=fusion,
            llm_client=client,
        )
        _record_daily_tokens(int(debate.llm_usage.get("total_tokens", 0)))
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    resp = FusionDebateResponse(
        symbol=debate.symbol,
        stock_name=debate.stock_name,
        anchor_time=debate.anchor_time,
        llm_model=debate.llm_model,
        cached=False,
        llm_usage=FusionLLMUsageOut(**debate.llm_usage),
        bull=DebateRoleOut(**asdict(debate.bull)),
        bear=DebateRoleOut(**asdict(debate.bear)),
        judge=JudgeVerdictOut(**asdict(debate.judge)),
    )
    _ttl_set(_debate_cache, debate_key, resp)
    return resp


@app.get("/api/fusion/ablation", response_model=FusionAblationResponse, tags=["Fusion"])
def get_fusion_ablation(
    symbol: str = Query(..., min_length=1, max_length=24),
    horizon_days: int = Query(default=3, ge=1, le=10),
    lookback_days: int = Query(default=7, ge=1, le=20),
) -> FusionAblationResponse:
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ablation_key = f"ablation:{norm.symbol}:{horizon_days}:{lookback_days}"
    cached = _ttl_get(_ablation_cache, ablation_key)
    if cached is not None:
        return cached

    code6 = norm.symbol[2:] if norm.market == "CN" and len(norm.symbol) == 8 else norm.symbol
    quote_data, _, _ = _adapter.get_quote(norm)
    history_data, hist_source, hist_fallback = _adapter.get_history(norm, "1Y")
    _guard_real_market_history(hist_source, hist_fallback)
    repo = IntelRepository(db_path=_get_intel_db_path())
    news_rows = repo.list_items(query=code6, source="all", sort="time", limit=300)

    try:
        res = run_rolling_ablation(
            symbol=norm.symbol,
            raw_bars=history_data.points,
            raw_news_rows=news_rows,
            horizon_days=horizon_days,
            lookback_days=lookback_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    resp = FusionAblationResponse(
        symbol=res.symbol,
        stock_name=quote_data.name,
        total_samples=res.total_samples,
        news_covered_days=res.news_covered_days,
        horizon_days=res.horizon_days,
        split_protocol=res.split_protocol,
        zero_leakage_verified=res.zero_leakage_verified,
        groups=[AblationGroupOut(**asdict(g)) for g in res.groups],
        folds=[RollingFoldOut(**asdict(f)) for f in res.folds],
        top_features=[FeatureImportanceOut(**asdict(fi)) for fi in res.top_features],
        calibration=CalibrationSummaryOut(**asdict(res.calibration)) if res.calibration else None,
        conclusion=res.conclusion,
    )
    _ttl_set(_ablation_cache, ablation_key, resp)
    return resp


@app.get("/api/fusion/event-graph", response_model=EventGraphOut, tags=["Fusion"])
def get_fusion_event_graph_preview(
    symbol: str = Query(..., min_length=1, max_length=24),
    anchor_time: str | None = Query(default=None),
    lookback_days: int = Query(default=10, ge=1, le=30),
) -> EventGraphOut:
    """Instant event->anomaly conduction graph so Tab 1 is usable even before LLM report completes."""
    try:
        norm = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    anchor_key = (anchor_time or "latest").strip()
    fusion_key = f"fusion:{norm.symbol}:{anchor_key}:{lookback_days}:50"
    cached_fusion = _fusion_cache_get(fusion_key)
    if cached_fusion is not None and cached_fusion.event_graph is not None:
        return cached_fusion.event_graph

    code6 = norm.symbol[2:] if norm.market == "CN" and len(norm.symbol) == 8 else norm.symbol
    history_data, hist_source, hist_fallback = _adapter.get_history(norm, "1Y")
    _guard_real_market_history(hist_source, hist_fallback)
    repo = IntelRepository(db_path=_get_intel_db_path())
    news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)

    try:
        aligned = build_aligned_dataset(
            symbol=norm.symbol,
            raw_bars=history_data.points,
            raw_news_rows=news_rows,
            anchor_time=anchor_time,
            lookback_days=lookback_days,
            max_news=50,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _infer_event_type(title: str) -> str:
        if any(k in title for k in ("分红", "派现", "除权")):
            return "分红派现"
        if any(k in title for k in ("业绩", "营收", "净利", "预增")):
            return "业绩变动"
        if any(k in title for k in ("主力", "融资", "资金", "北向")):
            return "主力资金"
        if any(k in title for k in ("大宗交易",)):
            return "大宗交易"
        if any(k in title for k in ("回购", "增持")):
            return "回购增持"
        if any(k in title for k in ("减持", "风险", "警示")):
            return "减持风险"
        return "公司公告"

    preview_items: list[QuantifiedNewsItem] = []
    for n in aligned.news:
        pol = _lexicon_polarity(n.title, n.clean_content)
        direction = "BULLISH" if pol > 0.08 else ("BEARISH" if pol < -0.08 else "NEUTRAL")
        intensity = round(min(0.9, max(0.35, 0.45 + abs(pol) * 0.5)), 2)
        preview_items.append(
            QuantifiedNewsItem(
                news_id=n.news_id,
                published_at=n.published_at,
                age_hours=n.age_hours,
                decay_weight=n.decay_weight,
                session_bucket=n.session_bucket,
                source=n.source,
                media_name=n.media_name,
                title=n.title,
                url=n.url,
                event_type=_infer_event_type(n.title),
                direction=direction,
                polarity_score=round(pol, 2),
                impact_intensity=intensity,
                confidence=0.72,
                half_life_bars=5,
                evidence_span=n.title[:48],
                effective_weight=round(n.decay_weight * intensity, 4),
            )
        )

    graph = build_event_anomaly_graph(aligned=aligned, quantified_news=preview_items)
    return EventGraphOut(
        news_nodes=[GraphNewsNodeOut(**asdict(n)) for n in graph.news_nodes],
        anomaly_nodes=[GraphAnomalyNodeOut(**asdict(a)) for a in graph.anomaly_nodes],
        edges=[GraphEdgeOut(**asdict(e)) for e in graph.edges],
        disclaimer=graph.disclaimer,
    )


if _HAS_SPA and (STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

