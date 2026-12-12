import type { ResponseMeta, StockQuote } from "../types/stock";
import { formatPrice } from "../utils/format";

interface QuoteHeroProps {
  quote: StockQuote | null;
  meta: ResponseMeta | null;
  loading: boolean;
  cnColorMode: boolean;
  onRefresh: () => void;
}

export function QuoteHero({
  quote,
  meta,
  loading,
  cnColorMode,
  onRefresh,
}: QuoteHeroProps) {
  if (!quote && loading) {
    return (
      <section className="quote-hero" aria-busy="true">
        <div>
          <div className="skeleton" style={{ width: 240, height: 28, marginBottom: 14 }} />
          <div className="skeleton" style={{ width: 320, height: 56 }} />
        </div>
      </section>
    );
  }

  if (!quote) return null;

  const isUp = quote.change >= 0;
  const sign = isUp ? "+" : "";
  const upColor = cnColorMode ? "var(--au-red)" : "var(--au-green)";
  const downColor = cnColorMode ? "var(--au-green)" : "var(--au-red)";
  const deltaColor = isUp ? upColor : downColor;

  return (
    <section className="quote-hero">
      <div>
        <div className="hero-id-row">
          <h1 className="hero-name">{quote.name}</h1>
          <span className="hero-badge">
            {quote.symbol} · {quote.exchange}
          </span>
          {meta && (
            <span className={`hero-tag ${meta.is_mock ? "" : "live"}`}>
              {meta.is_mock ? `SIMULATED · ${meta.adapter.toUpperCase()}` : `LIVE · ${meta.adapter.toUpperCase()}`}
              {meta.cached ? " · CACHED" : ""}
            </span>
          )}
        </div>

        <div className="hero-price-row">
          <span className="hero-price">{formatPrice(quote.price)}</span>
          <span className="hero-delta" style={{ color: deltaColor }}>
            {sign}
            {formatPrice(quote.change)} ({sign}
            {quote.change_pct.toFixed(2)}%)
          </span>
        </div>
      </div>

      <div className="hero-right">
        <span className="mono" style={{ fontSize: 12, color: "var(--au-mute)" }}>
          货币单位: {quote.currency} · {quote.market} 市场
        </span>
        <span className="mono" style={{ fontSize: 12, color: "var(--au-gold)" }}>
          更新于 {quote.updated_at.replace("T", " ")}
        </span>
        <button type="button" className="refresh-btn" onClick={onRefresh} disabled={loading}>
          {loading ? "同步中..." : "刷新行情"}
        </button>
      </div>
    </section>
  );
}
