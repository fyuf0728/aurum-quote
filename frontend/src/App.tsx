import { useCallback, useEffect, useRef, useState } from "react";
import { FusionPanel } from "./components/FusionPanel";
import { IntelFeed } from "./components/IntelFeed";
import { IntelPreviewPanel } from "./components/IntelPreviewPanel";
import { LeftSidebar, type NavSectionId } from "./components/LeftSidebar";
import { MetricsGrid } from "./components/MetricsGrid";
import { QuantInsightsSection } from "./components/QuantInsightsSection";
import { QuoteHero } from "./components/QuoteHero";
import { StockChart } from "./components/StockChart";
import { TopNav } from "./components/TopNav";
import { useIntelData } from "./hooks/useIntelData";
import {
  fetchStockHistory,
  fetchStockMoneyFlow,
  fetchStockQuote,
  pingHealth,
} from "./services/api";
import type {
  ApiEnvelope,
  BenchmarkComparison,
  ChartMarker,
  ChartMode,
  CompareBenchmark,
  HistoryPoint,
  IndicatorSummary,
  KitFeatureSnapshot,
  ResponseMeta,
  StockMoneyFlowData,
  StockQuote,
  TimeRange,
} from "./types/stock";

const QUICK_TICKERS = [
  { symbol: "SH600519", label: "贵州茅台" },
  { symbol: "SZ300750", label: "宁德时代" },
  { symbol: "SZ000001", label: "平安银行" },
  { symbol: "SH601318", label: "中国平安" },
  { symbol: "SZ002594", label: "比亚迪" },
  { symbol: "SH600036", label: "招商银行" },
];

const COLOR_STORAGE_KEY = "aurum_cn_color_mode";
const RECENT_STORAGE_KEY = "aurum_recent_symbols";

function loadColorPref(): boolean {
  try {
    const saved = localStorage.getItem(COLOR_STORAGE_KEY);
    return saved === null ? true : saved === "true";
  } catch {
    return true;
  }
}

function loadRecentSymbols(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.slice(0, 6) : [];
  } catch {
    return [];
  }
}

export function App() {
  const [symbol, setSymbol] = useState("SH600519");
  const [range, setRange] = useState<TimeRange>("3M");
  const [chartMode, setChartMode] = useState<ChartMode>("candle");
  const [compare, setCompare] = useState<CompareBenchmark>("none");
  const [cnColorMode, setCnColorMode] = useState<boolean>(loadColorPref);
  const [recentSymbols, setRecentSymbols] = useState<string[]>(loadRecentSymbols);
  const [activeSection, setActiveSection] = useState<NavSectionId>("section-overview");
  const [highlightedIntelId, setHighlightedIntelId] = useState<number | null>(null);

  const [quote, setQuote] = useState<StockQuote | null>(null);
  const [quoteEnvelope, setQuoteEnvelope] = useState<ApiEnvelope<StockQuote> | null>(null);
  const [meta, setMeta] = useState<ResponseMeta | null>(null);
  const [points, setPoints] = useState<HistoryPoint[]>([]);
  const [indicators, setIndicators] = useState<IndicatorSummary | null>(null);
  const [markers, setMarkers] = useState<ChartMarker[]>([]);
  const [kitFeatures, setKitFeatures] = useState<KitFeatureSnapshot | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkComparison | null>(null);
  const [moneyFlow, setMoneyFlow] = useState<StockMoneyFlowData | null>(null);
  const [moneyFlowLoading, setMoneyFlowLoading] = useState(false);

  const [loading, setLoading] = useState(true);
  const [wakingBackend, setWakingBackend] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [validationMsg, setValidationMsg] = useState<string | null>(null);
  const [lastEndpoint, setLastEndpoint] = useState("");
  const [lastElapsedMs, setLastElapsedMs] = useState<number | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const highlightTimerRef = useRef<number | null>(null);

  const intel = useIntelData(symbol);

  useEffect(() => {
    pingHealth();
  }, []);

  // Track active navigation section on scroll
  useEffect(() => {
    const ids: NavSectionId[] = [
      "section-overview",
      "section-metrics",
      "section-quant",
      "section-fusion",
      "section-intel",
    ];
    const onScroll = () => {
      const offset = window.scrollY + 120;
      let current: NavSectionId = "section-overview";
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el && el.offsetTop <= offset) {
          current = id;
        }
      }
      setActiveSection(current);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const scrollToSection = useCallback((id: NavSectionId) => {
    setActiveSection(id);
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, []);

  const handleOpenIntelDetail = useCallback((itemId?: number) => {
    setActiveSection("section-intel");
    const targetEl = itemId
      ? document.getElementById(`intel-item-${itemId}`) || document.getElementById("section-intel")
      : document.getElementById("section-intel");

    if (targetEl) {
      targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    if (itemId) {
      setHighlightedIntelId(itemId);
      if (highlightTimerRef.current) window.clearTimeout(highlightTimerRef.current);
      highlightTimerRef.current = window.setTimeout(() => {
        setHighlightedIntelId(null);
      }, 2800);
    }
  }, []);

  const loadMarketData = useCallback(
    async (targetSymbol: string, targetRange: TimeRange, targetCompare: CompareBenchmark) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setLoading(true);
      setErrorMsg(null);
      setWakingBackend(false);

      const wakeTimer = window.setTimeout(() => {
        setWakingBackend(true);
      }, 2500);

      try {
        const [quoteRes, historyRes] = await Promise.all([
          fetchStockQuote(targetSymbol, controller.signal),
          fetchStockHistory(targetSymbol, targetRange, targetCompare, controller.signal),
        ]);

        if (controller.signal.aborted) return;

        const canonical = quoteRes.payload.data.symbol;
        setQuote(quoteRes.payload.data);
        setQuoteEnvelope(quoteRes.payload);
        setMeta(quoteRes.payload.meta);
        setPoints(historyRes.payload.data.points);
        setIndicators(historyRes.payload.data.indicators ?? null);
        setMarkers(historyRes.payload.data.markers ?? []);
        setKitFeatures(historyRes.payload.data.kit_features ?? null);
        setBenchmark(historyRes.payload.data.benchmark ?? null);
        setLastEndpoint(`/api/v1/stocks/${canonical}/quote`);
        setLastElapsedMs(quoteRes.elapsedMs);

        if (canonical !== targetSymbol) {
          setSymbol(canonical);
        }

        setRecentSymbols((prev) => {
          const next = [canonical, ...prev.filter((s) => s !== canonical)].slice(0, 6);
          try {
            localStorage.setItem(RECENT_STORAGE_KEY, JSON.stringify(next));
          } catch {
            // ignore
          }
          return next;
        });
      } catch (err) {
        if (controller.signal.aborted) return;
        const msg = err instanceof Error ? err.message : "无法连接到行情后端服务";
        setErrorMsg(`后端请求失败：${msg}。请确认 FastAPI 服务已启动或稍后重试。`);
      } finally {
        window.clearTimeout(wakeTimer);
        if (!controller.signal.aborted) {
          setLoading(false);
          setWakingBackend(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    loadMarketData(symbol, range, compare);
  }, [symbol, range, compare, loadMarketData]);

  useEffect(() => {
    const controller = new AbortController();
    setMoneyFlowLoading(true);
    fetchStockMoneyFlow(symbol, 10, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setMoneyFlow(res.payload.data);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setMoneyFlow(null);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setMoneyFlowLoading(false);
        }
      });
    return () => controller.abort();
  }, [symbol]);

  const handleToggleColor = () => {
    setCnColorMode((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(COLOR_STORAGE_KEY, String(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const handleRangeChange = (nextRange: TimeRange) => {
    setRange(nextRange);
    if (nextRange === "1D" || nextRange === "5D") {
      setCompare("none");
    }
    if (nextRange === "1D") {
      setChartMode("area");
    } else if (nextRange === "1M" || nextRange === "3M" || nextRange === "1Y") {
      setChartMode("candle");
    }
  };

  return (
    <>
      <TopNav
        currentSymbol={symbol}
        cnColorMode={cnColorMode}
        onSelectSymbol={(sym) => setSymbol(sym)}
        onToggleColorMode={handleToggleColor}
        onValidationError={setValidationMsg}
      />

      <div className="workspace-layout">
        <LeftSidebar
          activeSection={activeSection}
          activeSymbol={symbol}
          recentSymbols={recentSymbols}
          quickTickers={QUICK_TICKERS}
          intelCount={intel.total}
          onNavigate={scrollToSection}
          onSelectSymbol={(sym) => setSymbol(sym)}
        />

        <main className="main-content">
          {wakingBackend && (
            <div className="status-banner" role="status">
              <span>正在连接行情服务节点，请稍候...</span>
            </div>
          )}

          {validationMsg && (
            <div className="status-banner error" role="alert">
              <span>{validationMsg}</span>
              <button type="button" className="banner-btn" onClick={() => setValidationMsg(null)}>
                关闭
              </button>
            </div>
          )}

          {errorMsg && (
            <div className="status-banner error" role="alert">
              <span>{errorMsg}</span>
              <button
                type="button"
                className="banner-btn"
                onClick={() => loadMarketData(symbol, range, compare)}
              >
                重试连接
              </button>
            </div>
          )}

          {/* First Screen: Primary Market View (Left) + Concise News & Filings Preview (Right) */}
          <div id="section-overview" className="first-screen-grid">
            <div className="market-primary-col">
              <div className="telemetry-bar">
                <span className="mono" style={{ fontSize: 11.5, color: "var(--au-mute)" }}>
                  当前标的 · {symbol}
                </span>
                <div className="telemetry-meta">
                  <span className={`live-dot ${loading ? "loading" : ""}`} />
                  <span>
                    {loading
                      ? "同步中..."
                      : lastElapsedMs !== null
                        ? `API 200 OK · ${lastElapsedMs}ms`
                        : "READY"}
                  </span>
                </div>
              </div>

              <QuoteHero
                quote={quote}
                meta={meta}
                loading={loading}
                cnColorMode={cnColorMode}
                onRefresh={() => loadMarketData(symbol, range, compare)}
              />

              <StockChart
                symbol={symbol}
                stockName={quote?.name}
                points={points}
                indicators={indicators}
                markers={markers}
                benchmark={benchmark}
                compare={compare}
                market={quote?.market ?? "CN"}
                range={range}
                mode={chartMode}
                cnColorMode={cnColorMode}
                loading={loading}
                onRangeChange={handleRangeChange}
                onModeChange={setChartMode}
                onCompareChange={setCompare}
              />

              <MetricsGrid
                quote={quote}
                rawEnvelope={quoteEnvelope}
                lastEndpoint={lastEndpoint}
                lastElapsedMs={lastElapsedMs}
              />
            </div>

            <IntelPreviewPanel
              activeQuery={intel.activeQuery}
              sortMode={intel.sortMode}
              items={intel.items}
              total={intel.total}
              loading={intel.loading}
              fetching={intel.fetching}
              lastAutoUpdate={intel.scheduler?.last_run_hhmm ?? null}
              onSortModeChange={intel.setSortMode}
              onQuickFetch={() => intel.triggerFetch(intel.activeQuery, intel.fetchSource)}
              onOpenDetail={handleOpenIntelDetail}
            />
          </div>

          <QuantInsightsSection
            moneyFlow={moneyFlow}
            moneyFlowLoading={moneyFlowLoading}
            kitFeatures={kitFeatures}
            cnColorMode={cnColorMode}
          />

          <FusionPanel
            symbol={symbol}
            stockName={quote?.name}
            cnColorMode={cnColorMode}
          />

          {/* Below the Fold: Detailed News & Filings Explorer with Raw/Clean Diff */}
          <IntelFeed
            queryInput={intel.queryInput}
            activeQuery={intel.activeQuery}
            fetchSource={intel.fetchSource}
            sourceFilter={intel.sourceFilter}
            sortMode={intel.sortMode}
            items={intel.items}
            total={intel.total}
            loading={intel.loading}
            fetching={intel.fetching}
            fetchStats={intel.fetchStats}
            errorMsg={intel.errorMsg}
            scheduler={intel.scheduler}
            highlightedId={highlightedIntelId}
            onQueryInputChange={intel.setQueryInput}
            onFetchSourceChange={intel.setFetchSource}
            onSourceFilterChange={intel.setSourceFilter}
            onSortModeChange={intel.setSortMode}
            onTriggerFetch={() => intel.triggerFetch()}
            onDismissError={() => intel.setErrorMsg(null)}
          />
        </main>
      </div>

      <footer className="app-footer">
        <span>AURUM QUOTE</span>
        <span className="mono">React 19 + Lightweight Charts + FastAPI</span>
      </footer>
    </>
  );
}

export default App;
