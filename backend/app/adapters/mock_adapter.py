from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from app.adapters.base import DataAdapter
from app.normalizer import NormalizedSymbol, normalize_symbol
from app.quant.indicators import attach_indicators
from app.schemas import (
    HistoryPoint,
    RangeLiteral,
    StockHistoryData,
    StockQuote,
    StockSearchItem,
)

CN_TZ = timezone(timedelta(hours=8))

# Curated realistic preset equities & indices across CN / HK / US markets
PRESET_STOCKS: dict[str, dict[str, Any]] = {
    "SH600519": {
        "name": "贵州茅台",
        "pinyin": "guizhoumaotai gzmt maotai",
        "exchange": "SSE",
        "market": "CN",
        "currency": "CNY",
        "price": 1548.20,
        "prev_close": 1521.80,
        "open": 1525.00,
        "high": 1556.00,
        "low": 1519.50,
        "volume": 3421800,
        "turnover": 5284120000.0,
        "pe_ttm": 22.64,
        "market_cap": 1944800000000.0,
    },
    "SZ399001": {
        "name": "深证成指",
        "pinyin": "shenzhengchengzhi szcz",
        "exchange": "SZSE",
        "market": "CN",
        "currency": "CNY",
        "price": 10842.65,
        "prev_close": 10918.40,
        "open": 10905.10,
        "high": 10940.20,
        "low": 10802.30,
        "volume": 58420000000,
        "turnover": 741230000000.0,
        "pe_ttm": 24.18,
        "market_cap": 34600000000000.0,
    },
    "SH000001": {
        "name": "上证指数",
        "pinyin": "shangzhengzhishu szzs",
        "exchange": "SSE",
        "market": "CN",
        "currency": "CNY",
        "price": 3386.42,
        "prev_close": 3359.18,
        "open": 3364.50,
        "high": 3395.80,
        "low": 3358.10,
        "volume": 41250000000,
        "turnover": 562800000000.0,
        "pe_ttm": 14.32,
        "market_cap": 51200000000000.0,
    },
    "SZ300750": {
        "name": "宁德时代",
        "pinyin": "ningdeshidai ndsd catl",
        "exchange": "SZSE",
        "market": "CN",
        "currency": "CNY",
        "price": 268.90,
        "prev_close": 261.40,
        "open": 263.10,
        "high": 271.50,
        "low": 262.00,
        "volume": 28640000,
        "turnover": 7682000000.0,
        "pe_ttm": 23.45,
        "market_cap": 1184000000000.0,
    },
    "AAPL": {
        "name": "Apple Inc.",
        "pinyin": "apple pingguo aapl",
        "exchange": "NASDAQ",
        "market": "US",
        "currency": "USD",
        "price": 238.45,
        "prev_close": 234.10,
        "open": 235.20,
        "high": 239.80,
        "low": 234.05,
        "volume": 46820000,
        "turnover": 11140000000.0,
        "pe_ttm": 34.12,
        "market_cap": 3620000000000.0,
    },
    "NVDA": {
        "name": "NVIDIA Corp.",
        "pinyin": "nvidia yingweida nvda",
        "exchange": "NASDAQ",
        "market": "US",
        "currency": "USD",
        "price": 146.90,
        "prev_close": 141.65,
        "open": 142.80,
        "high": 148.20,
        "low": 141.90,
        "volume": 218400000,
        "turnover": 31950000000.0,
        "pe_ttm": 54.80,
        "market_cap": 3590000000000.0,
    },
    "TSLA": {
        "name": "Tesla Inc.",
        "pinyin": "tesla tesila tsla",
        "exchange": "NASDAQ",
        "market": "US",
        "currency": "USD",
        "price": 342.15,
        "prev_close": 349.80,
        "open": 348.20,
        "high": 351.40,
        "low": 338.90,
        "volume": 92400000,
        "turnover": 31680000000.0,
        "pe_ttm": 88.20,
        "market_cap": 1096000000000.0,
    },
    "HK00700": {
        "name": "腾讯控股",
        "pinyin": "tengxunkonggu txkg tencent",
        "exchange": "HKEX",
        "market": "HK",
        "currency": "HKD",
        "price": 416.80,
        "prev_close": 421.40,
        "open": 420.00,
        "high": 423.60,
        "low": 414.20,
        "volume": 18420000,
        "turnover": 7692000000.0,
        "pe_ttm": 19.85,
        "market_cap": 3870000000000.0,
    },
    "HK09988": {
        "name": "阿里巴巴-W",
        "pinyin": "alibaba albb baba",
        "exchange": "HKEX",
        "market": "HK",
        "currency": "HKD",
        "price": 94.65,
        "prev_close": 92.30,
        "open": 92.90,
        "high": 95.40,
        "low": 92.10,
        "volume": 56100000,
        "turnover": 5286000000.0,
        "pe_ttm": 16.40,
        "market_cap": 1810000000000.0,
    },
}


def _seed_from(key: str) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


class MockDataAdapter(DataAdapter):
    """
    Zero-dependency, zero-rate-limit financial data engine.
    - Serves curated realistic presets for popular CN/HK/US tickers.
    - Uses SHA-256 deterministic seeding for ANY arbitrary user-entered ticker
      so the frontend never encounters 404/500 crashes during demos.
    """

    def search(self, query: str, limit: int = 8) -> tuple[list[StockSearchItem], str, bool]:
        q = (query or "").strip().lower()
        results: list[StockSearchItem] = []

        for sym, info in PRESET_STOCKS.items():
            haystack = f"{sym} {info['name']} {info['pinyin']} {info['exchange']}".lower()
            if not q or q in haystack:
                results.append(
                    StockSearchItem(
                        symbol=sym,
                        name=info["name"],
                        exchange=info["exchange"],
                        market=info["market"],
                        currency=info["currency"],
                    )
                )
            if len(results) >= limit:
                break

        # If user typed a custom symbol not in presets, offer a direct normalized candidate
        if q and not results:
            try:
                norm = normalize_symbol(query)
                results.append(
                    StockSearchItem(
                        symbol=norm.symbol,
                        name=f"{norm.symbol} (模拟标的)",
                        exchange=norm.exchange,
                        market=norm.market,
                        currency=norm.currency,
                    )
                )
            except ValueError:
                pass

        return results, "mock_preset", True

    def get_quote(self, norm: NormalizedSymbol) -> tuple[StockQuote, str, bool]:
        now_iso = datetime.now(CN_TZ).isoformat(timespec="seconds")

        if norm.symbol in PRESET_STOCKS:
            p = PRESET_STOCKS[norm.symbol]
            change = round(p["price"] - p["prev_close"], 2)
            change_pct = round((change / p["prev_close"]) * 100, 2)
            return (
                StockQuote(
                    symbol=norm.symbol,
                    name=p["name"],
                    exchange=p["exchange"],
                    market=p["market"],
                    currency=p["currency"],
                    price=p["price"],
                    change=change,
                    change_pct=change_pct,
                    open=p["open"],
                    prev_close=p["prev_close"],
                    high=p["high"],
                    low=p["low"],
                    volume=p["volume"],
                    turnover=p["turnover"],
                    pe_ttm=p["pe_ttm"],
                    market_cap=p["market_cap"],
                    updated_at=now_iso,
                ),
                "mock_preset",
                True,
            )

        # Deterministic synthetic quote for any unknown symbol
        rng = random.Random(_seed_from(f"quote:{norm.symbol}"))
        price = round(rng.uniform(14.0, 420.0), 2)
        pct = rng.uniform(-0.045, 0.052)
        prev_close = round(price / (1.0 + pct), 2)
        open_p = round(prev_close * (1.0 + rng.uniform(-0.012, 0.012)), 2)
        high = round(max(price, open_p, prev_close) * (1.0 + rng.uniform(0.003, 0.022)), 2)
        low = round(min(price, open_p, prev_close) * (1.0 - rng.uniform(0.003, 0.022)), 2)
        volume = rng.randint(1_200_000, 68_000_000)
        turnover = round(volume * price, 2)
        pe_ttm = round(rng.uniform(10.5, 48.0), 2)
        market_cap = round(price * rng.uniform(1.2e8, 2.8e9), 2)
        change = round(price - prev_close, 2)
        change_pct = round((change / prev_close) * 100, 2)

        display_name = (
            f"模拟标的 {norm.symbol[2:]}"
            if norm.market == "CN"
            else f"{norm.symbol} Holdings"
        )

        return (
            StockQuote(
                symbol=norm.symbol,
                name=display_name,
                exchange=norm.exchange,
                market=norm.market,
                currency=norm.currency,
                price=price,
                change=change,
                change_pct=change_pct,
                open=open_p,
                prev_close=prev_close,
                high=high,
                low=low,
                volume=volume,
                turnover=turnover,
                pe_ttm=pe_ttm,
                market_cap=market_cap,
                updated_at=now_iso,
            ),
            "deterministic_mock",
            True,
        )

    def get_history(self, norm: NormalizedSymbol, range_key: RangeLiteral) -> tuple[StockHistoryData, str, bool]:
        quote, adapter_name, _ = self.get_quote(norm)
        rng = random.Random(_seed_from(f"history:{norm.symbol}:{range_key}"))

        spec = {
            "1D": {"count": 48, "warmup": 0, "interval": "5m", "vol": 0.0042, "span_mult": 1.0},
            "5D": {"count": 60, "warmup": 0, "interval": "30m", "vol": 0.0085, "span_mult": 2.2},
            "1M": {"count": 25, "warmup": 65, "interval": "1d", "vol": 0.0155, "span_mult": 4.0},
            "3M": {"count": 66, "warmup": 65, "interval": "1d", "vol": 0.0185, "span_mult": 6.0},
            "1Y": {"count": 250, "warmup": 65, "interval": "1d", "vol": 0.0210, "span_mult": 8.5},
        }[range_key]

        display_n = spec["count"]
        n = display_n + spec["warmup"]
        vol = spec["vol"]
        trend = (quote.price - quote.prev_close) / max(quote.prev_close, 0.01)

        # Anchor start price & interpolate backwards so final close equals quote.price
        if range_key == "1D":
            start_price = quote.open
        else:
            start_price = max(1.0, quote.price / (1.0 + max(-0.45, min(0.85, trend * spec["span_mult"]))))

        closes: list[float] = [0.0] * n
        closes[n - 1] = quote.price
        for i in range(n - 2, -1, -1):
            progress = i / max(1, n - 1)
            anchor = start_price + (quote.price - start_price) * progress
            noise = rng.uniform(-1.0, 1.0) * vol * quote.price
            closes[i] = max(0.5, round(anchor + noise, 2))

        now_dt = datetime.now(CN_TZ).replace(second=0, microsecond=0)
        points: list[HistoryPoint] = []

        if range_key in ("1D", "5D"):
            step_minutes = 5 if range_key == "1D" else 30
            start_dt = now_dt - timedelta(minutes=step_minutes * (n - 1))
            for i in range(n):
                ts = int((start_dt + timedelta(minutes=step_minutes * i)).timestamp())
                c = closes[i]
                prev_c = closes[i - 1] if i > 0 else quote.open
                o = round(prev_c + rng.uniform(-0.3, 0.3) * vol * quote.price, 2) if i > 0 else quote.open
                hi = round(max(o, c) + rng.uniform(0.05, 0.55) * vol * quote.price, 2)
                lo = max(0.2, round(min(o, c) - rng.uniform(0.05, 0.55) * vol * quote.price, 2))
                v = max(1000, int((quote.volume / n) * rng.uniform(0.55, 1.65)))
                points.append(HistoryPoint(time=ts, open=o, high=hi, low=lo, close=c, volume=v))
        else:
            # Trading days going backward (skip weekends for clean daily chart)
            dates: list[str] = []
            cursor = now_dt.date()
            while len(dates) < n:
                if cursor.weekday() < 5:
                    dates.append(cursor.isoformat())
                cursor -= timedelta(days=1)
            dates.reverse()

            for i, d_str in enumerate(dates):
                c = closes[i]
                prev_c = closes[i - 1] if i > 0 else start_price
                o = round(prev_c * (1.0 + rng.uniform(-0.006, 0.006)), 2)
                hi = round(max(o, c) * (1.0 + rng.uniform(0.002, vol)), 2)
                lo = max(0.2, round(min(o, c) * (1.0 - rng.uniform(0.002, vol)), 2))
                v = max(5000, int(quote.volume * rng.uniform(0.6, 1.5)))
                points.append(HistoryPoint(time=d_str, open=o, high=hi, low=lo, close=c, volume=v))

        enriched, summary, markers, kit_features = attach_indicators(
            points,
            trim_to=display_n,
            symbol=norm.symbol,
            is_daily=range_key not in ("1D", "5D"),
        )

        return (
            StockHistoryData(
                symbol=norm.symbol,
                range=range_key,
                interval=spec["interval"],
                points=enriched,
                indicators=summary,
                markers=markers,
                kit_features=kit_features,
            ),
            adapter_name,
            True,
        )
