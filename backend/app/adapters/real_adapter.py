from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.adapters.base import DataAdapter
from app.adapters.mock_adapter import MockDataAdapter
from app.normalizer import NormalizedSymbol, normalize_symbol
from app.quant.indicators import attach_indicators
from app.schemas import (
    HistoryPoint,
    MoneyFlowDay,
    RangeLiteral,
    StockHistoryData,
    StockMoneyFlowData,
    StockQuote,
    StockSearchItem,
)

logger = logging.getLogger(__name__)
CN_TZ = timezone(timedelta(hours=8))

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://gu.qq.com/",
}

_DAILY_DISPLAY_COUNTS: dict[str, int] = {
    "1M": 25,
    "3M": 66,
    "1Y": 250,
}
_WARMUP_BARS = 65


def _safe_float(val: str | float | int | None, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_tencent_quote_code(norm: NormalizedSymbol) -> str:
    if norm.symbol.startswith("SH"):
        return f"sh{norm.symbol[2:]}"
    if norm.symbol.startswith("SZ"):
        return f"sz{norm.symbol[2:]}"
    if norm.symbol.startswith("BJ"):
        return f"bj{norm.symbol[2:]}"
    if norm.symbol.startswith("HK"):
        return f"hk{norm.symbol[2:]}"
    return f"us{norm.symbol}"


def _format_tencent_timestamp(raw_ts: str, market: str) -> str:
    s = (raw_ts or "").strip()
    if market == "CN" and len(s) >= 14 and s[:14].isdigit():
        dt = datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(tzinfo=CN_TZ)
        return dt.isoformat(timespec="seconds")
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s[:19], fmt).replace(tzinfo=CN_TZ)
            return dt.isoformat(timespec="seconds")
        except ValueError:
            continue
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _parse_hhmm_to_ts(date_str: str, hhmm: str) -> int:
    """Parse YYYYMMDD + HHMM in China Standard Time (UTC+8) to UNIX epoch seconds."""
    dt = datetime.strptime(f"{date_str}{hhmm}", "%Y%m%d%H%M").replace(tzinfo=CN_TZ)
    return int(dt.timestamp())


def _is_standard_cn_minute(hhmm: str) -> bool:
    return ("0930" <= hhmm <= "1130") or ("1300" <= hhmm <= "1500")


class RealDataAdapter(DataAdapter):
    """
    Live A-share / HK / US market data adapter backed by Tencent Finance public endpoints
    (with optional AkShare fallback for A-share daily bars and graceful MockDataAdapter fallback).
    All returned history payloads are enriched with backend-computed MA/BOLL/MACD/RSI indicators.
    """

    def __init__(
        self,
        fallback: MockDataAdapter | None = None,
        timeout: float = 8.0,
    ) -> None:
        self._fallback = fallback or MockDataAdapter()
        self._timeout = timeout
        self._us_kline_code_cache: dict[str, str] = {}

    def _get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        with httpx.Client(timeout=self._timeout, headers=_HEADERS, follow_redirects=True) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            return resp

    def search(self, query: str, limit: int = 8) -> tuple[list[StockSearchItem], str, bool]:
        q = (query or "").strip()
        if not q:
            return self._fallback.search(q, limit)

        try:
            resp = self._get("https://smartbox.gtimg.cn/s3/", params={"v": "2", "q": q, "t": "all"})
            raw_text = resp.text
            match = re.search(r'v_hint="([^"]*)"', raw_text)
            if not match or not match.group(1) or match.group(1) == "N":
                return self._fallback.search(q, limit)

            items: list[StockSearchItem] = []
            seen: set[str] = set()
            for row in match.group(1).split("^"):
                parts = row.split("~")
                if len(parts) < 5:
                    continue
                mkt_code, code, raw_name, _pinyin, kind = parts[:5]
                if not kind.startswith(("GP", "ZS", "ETF")):
                    continue
                try:
                    name = raw_name.encode("utf-8").decode("unicode_escape")
                except Exception:  # noqa: BLE001
                    name = raw_name

                if mkt_code in ("sh", "sz", "bj") and len(code) == 6 and code.isdigit():
                    candidate = f"{mkt_code.upper()}{code}"
                elif mkt_code == "hk" and code.isdigit():
                    candidate = f"HK{code.zfill(5)}"
                elif mkt_code == "us":
                    candidate = code.split(".")[0].upper()
                else:
                    continue

                try:
                    norm = normalize_symbol(candidate)
                except ValueError:
                    continue

                if norm.symbol in seen:
                    continue
                seen.add(norm.symbol)
                items.append(
                    StockSearchItem(
                        symbol=norm.symbol,
                        name=name,
                        exchange=norm.exchange,
                        market=norm.market,
                        currency=norm.currency,
                    )
                )
                if len(items) >= limit:
                    break

            if items:
                return items, "tencent_live", False
        except Exception as exc:  # noqa: BLE001
            logger.warning("RealDataAdapter.search degraded to mock for %s: %s", q, exc)

        return self._fallback.search(q, limit)

    def _fetch_tencent_quote_parts(self, tencent_code: str) -> list[str]:
        resp = self._get(f"https://qt.gtimg.cn/q={tencent_code}")
        text = resp.content.decode("gbk", errors="replace").strip()
        match = re.search(r'="([^"]*)"', text)
        if not match or not match.group(1):
            raise RuntimeError(f"Empty quote response for {tencent_code}")
        parts = match.group(1).split("~")
        if len(parts) < 46:
            raise RuntimeError(f"Unexpected quote field count ({len(parts)}) for {tencent_code}")
        return parts

    def get_quote(self, norm: NormalizedSymbol) -> tuple[StockQuote, str, bool]:
        try:
            t_code = _to_tencent_quote_code(norm)
            parts = self._fetch_tencent_quote_parts(t_code)

            name = parts[1].strip() or norm.symbol
            raw_code_field = parts[2].strip()
            price = _safe_float(parts[3])
            prev_close = _safe_float(parts[4])
            open_p = _safe_float(parts[5]) or price
            if price <= 0 and prev_close <= 0:
                raise RuntimeError(f"Invalid zero price for {norm.symbol}")
            if price <= 0:
                price = prev_close

            # Cache US exchange suffix (.OQ / .N) for history kline queries
            if norm.market == "US" and "." in raw_code_field:
                self._us_kline_code_cache[norm.symbol] = f"us{raw_code_field}"

            raw_vol = _safe_float(parts[6])
            raw_turnover = _safe_float(parts[37])
            raw_pe = _safe_float(parts[39], default=-1.0)
            raw_mcap = _safe_float(parts[45], default=-1.0)

            if norm.market == "CN":
                # Tencent A-share volume is in lots (100 shares), turnover in 10k CNY, mcap in 100M CNY
                volume = int(round(raw_vol * 100))
                turnover = round(raw_turnover * 10_000.0, 2)
                market_cap = round(raw_mcap * 1e8, 2) if raw_mcap > 0 else None
            else:
                volume = int(round(raw_vol))
                turnover = round(raw_turnover, 2)
                market_cap = round(raw_mcap * 1e8, 2) if raw_mcap > 0 else None

            high = _safe_float(parts[33]) or max(price, open_p)
            low = _safe_float(parts[34]) or min(price, open_p)
            change = round(price - prev_close, 2) if prev_close > 0 else _safe_float(parts[31])
            change_pct = (
                round((change / prev_close) * 100.0, 2)
                if prev_close > 0
                else _safe_float(parts[32])
            )
            pe_ttm = round(raw_pe, 2) if raw_pe > 0 else None
            updated_at = _format_tencent_timestamp(parts[30], norm.market)

            return (
                StockQuote(
                    symbol=norm.symbol,
                    name=name,
                    exchange=norm.exchange,
                    market=norm.market,
                    currency=norm.currency,
                    price=round(price, 2),
                    change=round(change, 2),
                    change_pct=round(change_pct, 2),
                    open=round(open_p, 2),
                    prev_close=round(prev_close, 2),
                    high=round(high, 2),
                    low=round(low, 2),
                    volume=max(0, volume),
                    turnover=max(0.0, turnover),
                    pe_ttm=pe_ttm,
                    market_cap=market_cap,
                    updated_at=updated_at,
                ),
                "tencent_live",
                False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("RealDataAdapter.get_quote degraded to mock for %s: %s", norm.symbol, exc)
            return self._fallback.get_quote(norm)

    def _resolve_kline_code(self, norm: NormalizedSymbol) -> str:
        if norm.market != "US":
            return _to_tencent_quote_code(norm)
        if norm.symbol in self._us_kline_code_cache:
            return self._us_kline_code_cache[norm.symbol]
        try:
            parts = self._fetch_tencent_quote_parts(f"us{norm.symbol}")
            raw_code_field = parts[2].strip()
            if "." in raw_code_field:
                resolved = f"us{raw_code_field}"
                self._us_kline_code_cache[norm.symbol] = resolved
                return resolved
        except Exception:  # noqa: BLE001
            pass
        return f"us{norm.symbol}.OQ"

    def _fetch_tencent_1d(self, norm: NormalizedSymbol) -> list[HistoryPoint]:
        t_code = self._resolve_kline_code(norm)
        resp = self._get(
            "https://web.ifzq.gtimg.cn/appstock/app/minute/query",
            params={"code": t_code},
        )
        payload = resp.json()
        node = (payload.get("data") or {}).get(t_code) or {}
        minute_box = node.get("data") or {}
        date_str = str(minute_box.get("date") or "").strip()
        rows = minute_box.get("data") or []
        if not date_str or not rows:
            raise RuntimeError(f"Empty 1D intraday series for {t_code}")

        points: list[HistoryPoint] = []
        prev_cum_vol = 0.0
        prev_price: float | None = None
        vol_mult = 100 if norm.market == "CN" else 1

        for line in rows:
            parts = str(line).split()
            if len(parts) < 3:
                continue
            hhmm = parts[0]
            if norm.market == "CN" and not _is_standard_cn_minute(hhmm):
                continue
            price = round(_safe_float(parts[1]), 2)
            cum_vol = _safe_float(parts[2])
            if price <= 0:
                continue
            bar_vol = max(0, int(round(max(0.0, cum_vol - prev_cum_vol) * vol_mult)))
            prev_cum_vol = max(prev_cum_vol, cum_vol)
            o = prev_price if prev_price is not None else price
            prev_price = price
            ts = _parse_hhmm_to_ts(date_str, hhmm)
            points.append(
                HistoryPoint(
                    time=ts,
                    open=o,
                    high=max(o, price),
                    low=min(o, price),
                    close=price,
                    volume=bar_vol,
                )
            )
        if not points:
            raise RuntimeError(f"No valid 1D bars parsed for {t_code}")
        return points

    def _fetch_tencent_5d(self, norm: NormalizedSymbol) -> list[HistoryPoint]:
        t_code = self._resolve_kline_code(norm)
        resp = self._get(
            "https://web.ifzq.gtimg.cn/appstock/app/day/query",
            params={"code": t_code},
        )
        payload = resp.json()
        node = (payload.get("data") or {}).get(t_code) or {}
        days = node.get("data") or []
        if not days:
            raise RuntimeError(f"Empty 5D intraday series for {t_code}")

        # Tencent returns newest day first; sort chronologically oldest -> newest
        days_sorted = sorted(days, key=lambda d: str(d.get("date") or ""))
        vol_mult = 100 if norm.market == "CN" else 1
        points: list[HistoryPoint] = []

        for day_obj in days_sorted:
            date_str = str(day_obj.get("date") or "").strip()
            rows = day_obj.get("data") or []
            if not date_str or not rows:
                continue

            # Aggregate 1-minute rows into 5-minute OHLCV candles for clean 5D charting
            bucket: list[tuple[str, float, int]] = []
            prev_cum_vol = 0.0
            for line in rows:
                parts = str(line).split()
                if len(parts) < 3:
                    continue
                hhmm = parts[0]
                if norm.market == "CN" and not _is_standard_cn_minute(hhmm):
                    continue
                price = round(_safe_float(parts[1]), 2)
                cum_vol = _safe_float(parts[2])
                if price <= 0:
                    continue
                bar_vol = max(0, int(round(max(0.0, cum_vol - prev_cum_vol) * vol_mult)))
                prev_cum_vol = max(prev_cum_vol, cum_vol)
                bucket.append((hhmm, price, bar_vol))

            for idx in range(0, len(bucket), 5):
                chunk = bucket[idx : idx + 5]
                if not chunk:
                    continue
                ts = _parse_hhmm_to_ts(date_str, chunk[-1][0])
                prices = [c[1] for c in chunk]
                vol_sum = sum(c[2] for c in chunk)
                points.append(
                    HistoryPoint(
                        time=ts,
                        open=prices[0],
                        high=max(prices),
                        low=min(prices),
                        close=prices[-1],
                        volume=vol_sum,
                    )
                )

        if not points:
            raise RuntimeError(f"No valid 5D bars parsed for {t_code}")
        return points

    def _fetch_tencent_daily(self, norm: NormalizedSymbol, count: int) -> list[HistoryPoint]:
        t_code = self._resolve_kline_code(norm)
        resp = self._get(
            "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
            params={"param": f"{t_code},day,,,{count},qfq"},
        )
        payload = resp.json()
        data_map = payload.get("data") or {}
        node = data_map.get(t_code) or (next(iter(data_map.values())) if isinstance(data_map, dict) and data_map else {})
        rows = (node.get("qfqday") or node.get("day") or []) if isinstance(node, dict) else []
        if not rows:
            raise RuntimeError(f"Empty daily kline series for {t_code}")

        vol_mult = 100 if norm.market == "CN" else 1
        points: list[HistoryPoint] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            d_str = str(row[0]).strip()
            o = round(_safe_float(row[1]), 2)
            c = round(_safe_float(row[2]), 2)
            hi = round(_safe_float(row[3]), 2)
            lo = round(_safe_float(row[4]), 2)
            vol = max(0, int(round(_safe_float(row[5]) * vol_mult)))
            if not d_str or c <= 0:
                continue
            points.append(
                HistoryPoint(
                    time=d_str,
                    open=o,
                    high=max(hi, o, c),
                    low=min(lo, o, c),
                    close=c,
                    volume=vol,
                )
            )
        if not points:
            raise RuntimeError(f"No valid daily bars parsed for {t_code}")
        return points

    def _fetch_akshare_daily(self, norm: NormalizedSymbol, count: int) -> list[HistoryPoint]:
        """Optional AkShare fallback for A-share daily OHLCV when akshare is installed."""
        if norm.market != "CN":
            raise RuntimeError("AkShare fallback only supports CN A-shares")
        import akshare as ak  # type: ignore

        code6 = norm.symbol[2:]
        end_dt = datetime.now(CN_TZ).strftime("%Y%m%d")
        start_dt = (datetime.now(CN_TZ) - timedelta(days=int(count * 1.8) + 30)).strftime("%Y%m%d")
        df = ak.stock_zh_a_hist(
            symbol=code6,
            period="daily",
            start_date=start_dt,
            end_date=end_dt,
            adjust="qfq",
        )
        if df is None or df.empty:
            raise RuntimeError(f"AkShare returned empty daily bars for {code6}")

        points: list[HistoryPoint] = []
        for _, row in df.tail(count).iterrows():
            d_str = str(row["日期"])[:10]
            o = round(float(row["开盘"]), 2)
            c = round(float(row["收盘"]), 2)
            hi = round(float(row["最高"]), 2)
            lo = round(float(row["最低"]), 2)
            vol = max(0, int(round(float(row["成交量"]) * 100)))
            points.append(
                HistoryPoint(
                    time=d_str,
                    open=o,
                    high=max(hi, o, c),
                    low=min(lo, o, c),
                    close=c,
                    volume=vol,
                )
            )
        return points

    def get_history(self, norm: NormalizedSymbol, range_key: RangeLiteral) -> tuple[StockHistoryData, str, bool]:
        try:
            if range_key == "1D":
                raw_points = self._fetch_tencent_1d(norm)
                enriched, summary, markers, kit_features = attach_indicators(
                    raw_points, symbol=norm.symbol, is_daily=False
                )
                return (
                    StockHistoryData(
                        symbol=norm.symbol,
                        range=range_key,
                        interval="1m",
                        points=enriched,
                        indicators=summary,
                        markers=markers,
                        kit_features=kit_features,
                    ),
                    "tencent_live",
                    False,
                )

            if range_key == "5D":
                raw_points = self._fetch_tencent_5d(norm)
                enriched, summary, markers, kit_features = attach_indicators(
                    raw_points, symbol=norm.symbol, is_daily=False
                )
                return (
                    StockHistoryData(
                        symbol=norm.symbol,
                        range=range_key,
                        interval="5m",
                        points=enriched,
                        indicators=summary,
                        markers=markers,
                        kit_features=kit_features,
                    ),
                    "tencent_live",
                    False,
                )

            display_count = _DAILY_DISPLAY_COUNTS[range_key]
            fetch_count = display_count + _WARMUP_BARS
            adapter_name = "tencent_live"
            try:
                raw_points = self._fetch_tencent_daily(norm, count=fetch_count)
            except Exception as tencent_exc:  # noqa: BLE001
                logger.warning(
                    "Tencent daily fetch failed for %s (%s), trying AkShare fallback...",
                    norm.symbol,
                    tencent_exc,
                )
                raw_points = self._fetch_akshare_daily(norm, count=fetch_count)
                adapter_name = "akshare_live"

            enriched, summary, markers, kit_features = attach_indicators(
                raw_points,
                trim_to=display_count,
                symbol=norm.symbol,
                is_daily=True,
            )
            return (
                StockHistoryData(
                    symbol=norm.symbol,
                    range=range_key,
                    interval="1d",
                    points=enriched,
                    indicators=summary,
                    markers=markers,
                    kit_features=kit_features,
                ),
                adapter_name,
                False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "RealDataAdapter.get_history degraded to mock for %s (%s): %s",
                norm.symbol,
                range_key,
                exc,
            )
            return self._fallback.get_history(norm, range_key)

    def get_money_flow(self, norm: NormalizedSymbol, days: int = 10) -> tuple[StockMoneyFlowData, str, bool]:
        """Fetch live A-share individual stock institutional capital flow from Sina Finance."""
        non_equity_indices = {"SH000001", "SH000300", "SH000016", "SH000905", "SZ399001", "SZ399006"}
        if norm.market != "CN" or norm.symbol in non_equity_indices:
            return (
                StockMoneyFlowData(
                    symbol=norm.symbol,
                    supported=False,
                    note="主力资金流向仅适用于 A 股个股（沪深京主板/创业板/科创板），指数及港美股暂不统计。",
                ),
                "sina_moneyflow",
                False,
            )

        t_code = _to_tencent_quote_code(norm)
        try:
            with httpx.Client(
                timeout=self._timeout,
                headers={**_HEADERS, "Referer": "https://finance.sina.com.cn/"},
                follow_redirects=True,
            ) as client:
                resp = client.get(
                    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_lscjfb",
                    params={
                        "page": 1,
                        "num": max(5, min(days, 20)),
                        "sort": "opendate",
                        "asc": 0,
                        "daima": t_code,
                    },
                )
                resp.raise_for_status()
                raw_rows = resp.json()

            if not isinstance(raw_rows, list) or not raw_rows:
                return (
                    StockMoneyFlowData(
                        symbol=norm.symbol,
                        supported=False,
                        note="暂无该标的近期主力资金流向记录。",
                    ),
                    "sina_moneyflow",
                    False,
                )

            parsed: list[MoneyFlowDay] = []
            for row in raw_rows:
                if not isinstance(row, dict):
                    continue
                d_str = str(row.get("opendate") or "").strip()
                if not d_str:
                    continue
                r0_net = round(_safe_float(row.get("r0_net")), 2)
                r1_net = round(_safe_float(row.get("r1_net")), 2)
                r2_net = round(_safe_float(row.get("r2_net")), 2)
                r3_net = round(_safe_float(row.get("r3_net")), 2)
                main_net = round(r0_net + r1_net, 2)
                parsed.append(
                    MoneyFlowDay(
                        date=d_str,
                        close=round(_safe_float(row.get("trade")), 2),
                        change_pct=round(_safe_float(row.get("changeratio")) * 100.0, 2),
                        net_amount=round(_safe_float(row.get("netamount")), 2),
                        net_ratio_pct=round(_safe_float(row.get("ratioamount")) * 100.0, 2),
                        main_net=main_net,
                        super_large_net=r0_net,
                        large_net=r1_net,
                        medium_net=r2_net,
                        small_net=r3_net,
                    )
                )

            parsed.sort(key=lambda d: d.date)
            latest = parsed[-1] if parsed else None
            return (
                StockMoneyFlowData(
                    symbol=norm.symbol,
                    supported=bool(parsed),
                    latest=latest,
                    days=parsed,
                ),
                "sina_moneyflow",
                False,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("RealDataAdapter.get_money_flow failed for %s: %s", norm.symbol, exc)
            return (
                StockMoneyFlowData(
                    symbol=norm.symbol,
                    supported=False,
                    note="资金流向上游接口暂时不可达，请稍后刷新重试。",
                ),
                "sina_moneyflow",
                False,
            )
