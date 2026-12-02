import { useCallback, useEffect, useRef, useState } from "react";
import { IntelFeed } from "./components/IntelFeed";
import { MetricsGrid } from "./components/MetricsGrid";
import { QuoteHero } from "./components/QuoteHero";
import { StockChart } from "./components/StockChart";
import { TopNav } from "./components/TopNav";
import { fetchStockHistory, fetchStockQuote, pingHealth } from "./services/api";
import type {
  ApiEnvelope,
  ChartMode,
  HistoryPoint,
  ResponseMeta,
  StockQuote,
  TimeRange,
} from "./types/stock";

const QUICK_TICKERS = [
  { symbol: "SH600519", label: "SH600519 茅台" },
  { symbol: "SZ399001", label: "SZ399001 深成指" },
  { symbol: "AAPL", label: "AAPL 苹果" },
  { symbol: "NVDA", label: "NVDA 英伟达" },
  { symbol: "HK00700", label: "HK00700 腾讯" },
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
  const [range, setRange] = useState<TimeRange>("1D");
  const [chartMode, setChartMode] = useState<ChartMode>("area");
  const [cnColorMode, setCnColorMode] = useState<boolean>(loadColorPref);
  const [recentSymbols, setRecentSymbols] = useState<string[]>(loadRecentSymbols);

  const [quote, setQuote] = useState<StockQuote | null>(null);
  const [quoteEnvelope, setQuoteEnvelope] = useState<ApiEnvelope<StockQuote> | null>(null);
  const [meta, setMeta] = useState<ResponseMeta | null>(null);
  const [points, setPoints] = useState<HistoryPoint[]>([]);

  const [loading, setLoading] = useState(true);
  const [wakingBackend, setWakingBackend] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [validationMsg, setValidationMsg] = useState<string | null>(null);
  const [lastEndpoint, setLastEndpoint] = useState("");
  const [lastElapsedMs, setLastElapsedMs] = useState<number | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  // Silent backend wake-up ping on initial mount (helps Render free tier)
  useEffect(() => {
    pingHealth();
  }, []);

  const loadMarketData = useCallback(async (targetSymbol: string, targetRange: TimeRange) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setErrorMsg(null);
    setWakingBackend(false);

    // Show graceful Render cold-start notice if request takes > 2.5s
    const wakeTimer = window.setTimeout(() => {
      setWakingBackend(true);
    }, 2500);

    try {
      const [quoteRes, historyRes] = await Promise.all([
        fetchStockQuote(targetSymbol, controller.signal),
        fetchStockHistory(targetSymbol, targetRange, controller.signal),
      ]);

      if (controller.signal.aborted) return;

      const canonical = quoteRes.payload.data.symbol;
      setQuote(quoteRes.payload.data);
      setQuoteEnvelope(quoteRes.payload);
      setMeta(quoteRes.payload.meta);
      setPoints(historyRes.payload.data.points);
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
          // ignore storage quota errors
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
  }, []);

  useEffect(() => {
    loadMarketData(symbol, range);
  }, [symbol, range, loadMarketData]);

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

  return (
    <>
      <TopNav
        currentSymbol={symbol}
        cnColorMode={cnColorMode}
        onSelectSymbol={(sym) => setSymbol(sym)}
        onToggleColorMode={handleToggleColor}
        onValidationError={setValidationMsg}
      />

      <main className="main-shell">
        {wakingBackend && (
          <div className="status-banner" role="status">
            <span>正在唤醒云端行情服务节点（免费托管冷启动约需 15–40 秒），请稍候...</span>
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
              onClick={() => loadMarketData(symbol, range)}
            >
              重试连接
            </button>
          </div>
        )}

        <div className="ticker-strip">
          <div className="pill-row">
            <span className="strip-label">快捷标的:</span>
            {QUICK_TICKERS.map((t) => (
              <button
                key={t.symbol}
                type="button"
                className={`sym-pill ${symbol === t.symbol ? "active" : ""}`}
                onClick={() => setSymbol(t.symbol)}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="telemetry-meta">
            <span className={`live-dot ${loading ? "loading" : ""}`} />
            <span>
              {loading
                ? "FETCHING..."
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
          onRefresh={() => loadMarketData(symbol, range)}
        />

        <StockChart
          points={points}
          range={range}
          mode={chartMode}
          cnColorMode={cnColorMode}
          loading={loading}
          onRangeChange={setRange}
          onModeChange={setChartMode}
        />

        <MetricsGrid
          quote={quote}
          rawEnvelope={quoteEnvelope}
          lastEndpoint={lastEndpoint}
          lastElapsedMs={lastElapsedMs}
        />

        <IntelFeed activeSymbol={symbol} />

        {recentSymbols.length > 0 && (
          <div className="pill-row" style={{ marginTop: 28 }}>
            <span className="strip-label">最近查询:</span>
            {recentSymbols.map((s) => (
              <button
                key={s}
                type="button"
                className={`sym-pill ${symbol === s ? "active" : ""}`}
                onClick={() => setSymbol(s)}
              >
                {s}
              </button>
            ))}
          </div>
        )}
      </main>

      <footer className="app-footer">
        <span>AURUM QUOTE · Obsidian &amp; Brushed Gold Financial Terminal</span>
        <span className="mono">React 19 + Lightweight Charts + FastAPI</span>
      </footer>
    </>
  );
}

export default App;
