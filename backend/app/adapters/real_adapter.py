from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app.adapters.base import DataAdapter
from app.adapters.mock_adapter import MockDataAdapter
from app.normalizer import NormalizedSymbol
from app.schemas import (
    HistoryPoint,
    RangeLiteral,
    StockHistoryData,
    StockQuote,
    StockSearchItem,
)

logger = logging.getLogger(__name__)
CN_TZ = timezone(timedelta(hours=8))


def _to_yahoo_symbol(norm: NormalizedSymbol) -> str:
    if norm.symbol.startswith("SH"):
        return f"{norm.symbol[2:]}.SS"
    if norm.symbol.startswith("SZ"):
        return f"{norm.symbol[2:]}.SZ"
    if norm.symbol.startswith("HK"):
        return f"{norm.symbol[2:].lstrip('0').zfill(4)}.HK"
    return norm.symbol


class RealDataAdapter(DataAdapter):
    """
    Optional live market data adapter using yfinance when installed.
    Automatically degrades to MockDataAdapter on any network/rate-limit error
    so the user experience never breaks.
    """

    def __init__(self, fallback: MockDataAdapter | None = None) -> None:
        self._fallback = fallback or MockDataAdapter()

    def search(self, query: str, limit: int = 8) -> tuple[list[StockSearchItem], str, bool]:
        return self._fallback.search(query, limit)

    def get_quote(self, norm: NormalizedSymbol) -> tuple[StockQuote, str, bool]:
        try:
            import yfinance as yf  # type: ignore

            ticker = yf.Ticker(_to_yahoo_symbol(norm))
            fast = ticker.fast_info
            price = float(fast["last_price"])
            prev_close = float(fast["previous_close"])
            change = round(price - prev_close, 2)
            change_pct = round((change / prev_close) * 100, 2) if prev_close else 0.0
            info = ticker.info or {}

            return (
                StockQuote(
                    symbol=norm.symbol,
                    name=str(info.get("shortName") or norm.symbol),
                    exchange=norm.exchange,
                    market=norm.market,
                    currency=str(fast.get("currency") or norm.currency),
                    price=round(price, 2),
                    change=change,
                    change_pct=change_pct,
                    open=round(float(fast.get("open") or price), 2),
                    prev_close=round(prev_close, 2),
                    high=round(float(fast.get("day_high") or price), 2),
                    low=round(float(fast.get("day_low") or price), 2),
                    volume=int(fast.get("last_volume") or 0),
                    turnover=round(price * int(fast.get("last_volume") or 0), 2),
                    pe_ttm=round(float(info["trailingPE"]), 2) if info.get("trailingPE") else None,
                    market_cap=float(fast.get("market_cap")) if fast.get("market_cap") else None,
                    updated_at=datetime.now(CN_TZ).isoformat(timespec="seconds"),
                ),
                "yfinance",
                False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("RealDataAdapter.get_quote degraded to mock for %s: %s", norm.symbol, exc)
            return self._fallback.get_quote(norm)

    def get_history(self, norm: NormalizedSymbol, range_key: RangeLiteral) -> tuple[StockHistoryData, str, bool]:
        try:
            import yfinance as yf  # type: ignore

            period_map = {
                "1D": ("1d", "5m"),
                "5D": ("5d", "30m"),
                "1M": ("1mo", "1d"),
                "1Y": ("1y", "1d"),
            }
            period, interval = period_map[range_key]
            df = yf.Ticker(_to_yahoo_symbol(norm)).history(period=period, interval=interval)
            if df is None or df.empty:
                raise RuntimeError("Empty dataframe returned from yfinance")

            points: list[HistoryPoint] = []
            for idx, row in df.iterrows():
                t_val: int | str = int(idx.timestamp()) if range_key in ("1D", "5D") else idx.strftime("%Y-%m-%d")
                points.append(
                    HistoryPoint(
                        time=t_val,
                        open=round(float(row["Open"]), 2),
                        high=round(float(row["High"]), 2),
                        low=round(float(row["Low"]), 2),
                        close=round(float(row["Close"]), 2),
                        volume=int(row["Volume"]),
                    )
                )

            return (
                StockHistoryData(
                    symbol=norm.symbol,
                    range=range_key,
                    interval=interval,
                    points=points,
                ),
                "yfinance",
                False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("RealDataAdapter.get_history degraded to mock for %s: %s", norm.symbol, exc)
            return self._fallback.get_history(norm, range_key)
