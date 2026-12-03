import { useState } from "react";
import type { ApiEnvelope, StockQuote } from "../types/stock";
import { formatAmount, formatPe, formatPrice, formatVolume } from "../utils/format";

interface MetricsGridProps {
  quote: StockQuote | null;
  rawEnvelope: ApiEnvelope<StockQuote> | null;
  lastEndpoint: string;
  lastElapsedMs: number | null;
}

export function MetricsGrid({
  quote,
  rawEnvelope,
  lastEndpoint,
  lastElapsedMs,
}: MetricsGridProps) {
  const [showJson, setShowJson] = useState(false);

  if (!quote) return null;

  const cells = [
    { label: "今开 (Open)", value: formatPrice(quote.open) },
    { label: "昨收 (Prev Close)", value: formatPrice(quote.prev_close) },
    { label: "最高 (Day High)", value: formatPrice(quote.high) },
    { label: "最低 (Day Low)", value: formatPrice(quote.low) },
    { label: "成交量 (Volume)", value: formatVolume(quote.volume, quote.market) },
    { label: "成交额 (Turnover)", value: formatAmount(quote.turnover, quote.currency) },
    { label: "市盈率 PE (TTM)", value: formatPe(quote.pe_ttm) },
    { label: "总市值 (Market Cap)", value: formatAmount(quote.market_cap, quote.currency) },
  ];

  return (
    <section id="section-metrics" className="metrics-section">
      <div className="metrics-grid">
        {cells.map((c) => (
          <div className="metric-cell" key={c.label}>
            <span className="metric-k">{c.label}</span>
            <span className="metric-v">{c.value}</span>
          </div>
        ))}
      </div>

      <div className="inspector-bar">
        <span className="mono" style={{ fontSize: 12, color: "var(--au-mute)" }}>
          REST 链路验证：{lastEndpoint || "/api/v1/stocks/{symbol}/quote"}
          {lastElapsedMs !== null ? ` · 200 OK · ${lastElapsedMs}ms` : ""}
        </span>
        <button
          type="button"
          className="refresh-btn"
          onClick={() => setShowJson((v) => !v)}
        >
          {showJson ? "收起后端原始 JSON" : "查看后端原始 JSON"}
        </button>
      </div>

      {showJson && rawEnvelope && (
        <pre className="inspector-pre">{JSON.stringify(rawEnvelope, null, 2)}</pre>
      )}
    </section>
  );
}
