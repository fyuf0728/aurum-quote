from __future__ import annotations

import math
from typing import Sequence

from app.schemas import (
    BenchmarkComparison,
    BenchmarkPoint,
    ChartMarker,
    HistoryPoint,
    IndicatorSummary,
    KitFeatureSnapshot,
)

_CN_INDICES = {"SH000001", "SH000300", "SH000016", "SH000905", "SZ399001", "SZ399006"}


def _round_or_none(val: float | None, digits: int = 2) -> float | None:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(val, digits)


def _sma(values: Sequence[float], period: int) -> list[float | None]:
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = window_sum / period
    for i in range(period, n):
        window_sum += values[i] - values[i - period]
        out[i] = window_sum / period
    return out


def _ema(values: Sequence[float], period: int) -> list[float]:
    n = len(values)
    if n == 0:
        return []
    alpha = 2.0 / (period + 1.0)
    out = [0.0] * n
    out[0] = values[0]
    for i in range(1, n):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def _boll(
    values: Sequence[float], period: int = 20, num_std: float = 2.0
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(values)
    mid = _sma(values, period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        if m is None:
            continue
        window = values[i - period + 1 : i + 1]
        var = sum((x - m) ** 2 for x in window) / period
        std = math.sqrt(var)
        upper[i] = m + num_std * std
        lower[i] = m - num_std * std
    return upper, mid, lower


def _macd(
    values: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(values)
    if n == 0:
        return [], [], []
    ema_fast = _ema(values, fast)
    ema_slow = _ema(values, slow)
    dif_raw = [f - s for f, s in zip(ema_fast, ema_slow)]
    dea_raw = _ema(dif_raw, signal)
    hist_raw = [2.0 * (d - e) for d, e in zip(dif_raw, dea_raw)]

    dif: list[float | None] = [d for d in dif_raw]
    dea: list[float | None] = [e for e in dea_raw]
    hist: list[float | None] = [h for h in hist_raw]
    return dif, dea, hist


def _rsi(values: Sequence[float], period: int) -> list[float | None]:
    """Wilder's smoothed RSI (standard financial definition)."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period <= 0 or n <= period:
        return out

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _calc(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0.0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _calc(avg_gain, avg_loss)
    for i in range(period + 1, n):
        delta = values[i] - values[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = ((period - 1) * avg_gain + gain) / period
        avg_loss = ((period - 1) * avg_loss + loss) / period
        out[i] = _calc(avg_gain, avg_loss)
    return out


def compute_indicators(points: Sequence[HistoryPoint]) -> list[HistoryPoint]:
    """
    Compute MA(5,10,20,60), BOLL(20,2), MACD(12,26,9), and RSI(6,12,24)
    from OHLCV points and return enriched HistoryPoint objects.
    """
    if not points:
        return []

    closes = [float(p.close) for p in points]

    ma5 = _sma(closes, 5)
    ma10 = _sma(closes, 10)
    ma20 = _sma(closes, 20)
    ma60 = _sma(closes, 60)

    boll_upper, boll_mid, boll_lower = _boll(closes, period=20, num_std=2.0)
    macd_dif, macd_dea, macd_hist = _macd(closes, fast=12, slow=26, signal=9)

    rsi6 = _rsi(closes, 6)
    rsi12 = _rsi(closes, 12)
    rsi24 = _rsi(closes, 24)

    enriched: list[HistoryPoint] = []
    for idx, p in enumerate(points):
        enriched.append(
            p.model_copy(
                update={
                    "ma5": _round_or_none(ma5[idx], 2),
                    "ma10": _round_or_none(ma10[idx], 2),
                    "ma20": _round_or_none(ma20[idx], 2),
                    "ma60": _round_or_none(ma60[idx], 2),
                    "boll_upper": _round_or_none(boll_upper[idx], 2),
                    "boll_mid": _round_or_none(boll_mid[idx], 2),
                    "boll_lower": _round_or_none(boll_lower[idx], 2),
                    "macd_dif": _round_or_none(macd_dif[idx], 3),
                    "macd_dea": _round_or_none(macd_dea[idx], 3),
                    "macd_hist": _round_or_none(macd_hist[idx], 3),
                    "rsi6": _round_or_none(rsi6[idx], 2),
                    "rsi12": _round_or_none(rsi12[idx], 2),
                    "rsi24": _round_or_none(rsi24[idx], 2),
                }
            )
        )
    return enriched


def build_indicator_summary(points: Sequence[HistoryPoint]) -> IndicatorSummary | None:
    if not points:
        return None
    last = points[-1]

    # Moving average trend signal
    ma_signal = "数据不足"
    if last.ma5 is not None and last.ma10 is not None and last.ma20 is not None:
        if last.ma5 > last.ma10 > last.ma20:
            ma_signal = "多头排列"
        elif last.ma5 < last.ma10 < last.ma20:
            ma_signal = "空头排列"
        else:
            ma_signal = "均线交织"
    elif last.ma5 is not None and last.ma10 is not None:
        ma_signal = "短线偏多" if last.ma5 >= last.ma10 else "短线偏空"

    # MACD momentum signal
    macd_signal = "数据不足"
    if last.macd_dif is not None and last.macd_dea is not None and last.macd_hist is not None:
        prev = points[-2] if len(points) >= 2 else None
        prev_hist = prev.macd_hist if prev else None
        if prev_hist is not None and prev_hist <= 0 and last.macd_hist > 0:
            macd_signal = "金叉转强"
        elif prev_hist is not None and prev_hist >= 0 and last.macd_hist < 0:
            macd_signal = "死叉转弱"
        elif last.macd_hist >= 0:
            macd_signal = "红柱多头"
        else:
            macd_signal = "绿柱空头"

    # RSI overbought/oversold signal (use RSI12 as balanced benchmark, fallback RSI6)
    rsi_ref = last.rsi12 if last.rsi12 is not None else last.rsi6
    rsi_signal = "数据不足"
    if rsi_ref is not None:
        if rsi_ref >= 70:
            rsi_signal = "超买区间"
        elif rsi_ref <= 30:
            rsi_signal = "超卖区间"
        else:
            rsi_signal = "中性区间"

    return IndicatorSummary(
        ma5=last.ma5,
        ma10=last.ma10,
        ma20=last.ma20,
        ma60=last.ma60,
        boll_upper=last.boll_upper,
        boll_mid=last.boll_mid,
        boll_lower=last.boll_lower,
        macd_dif=last.macd_dif,
        macd_dea=last.macd_dea,
        macd_hist=last.macd_hist,
        rsi6=last.rsi6,
        rsi12=last.rsi12,
        rsi24=last.rsi24,
        ma_signal=ma_signal,
        macd_signal=macd_signal,
        rsi_signal=rsi_signal,
    )


def _limit_threshold_pct(symbol: str) -> float | None:
    """Return A-share daily price-limit threshold (%) for stocks; None for indices or non-CN."""
    sym = (symbol or "").upper()
    if sym in _CN_INDICES:
        return None
    if sym.startswith("BJ"):
        return 29.5
    if sym.startswith(("SH688", "SZ300", "SZ301")):
        return 19.5
    if sym.startswith(("SH60", "SZ00")):
        return 9.8
    return None


def detect_anomalies(
    points: Sequence[HistoryPoint],
    symbol: str,
    start_index: int = 0,
    is_daily: bool = True,
) -> list[ChartMarker]:
    """
    Detect daily limit-up / limit-down events (A-share board rules) and abnormal volume spikes
    (volume >= 2.0 * VOL_MA20) over the warmed-up series, emitting markers for indices >= start_index.
    """
    n = len(points)
    if n < 2:
        return []

    volumes = [float(max(0, p.volume)) for p in points]
    vol_ma20 = _sma(volumes, 20)
    limit_pct = _limit_threshold_pct(symbol) if is_daily else None

    markers: list[ChartMarker] = []
    for i in range(max(1, start_index), n):
        p = points[i]
        prev_c = points[i - 1].close
        pct = ((p.close - prev_c) / prev_c * 100.0) if prev_c > 0 else 0.0

        is_limit_up = limit_pct is not None and pct >= limit_pct
        is_limit_down = limit_pct is not None and pct <= -limit_pct

        v_ma = vol_ma20[i]
        vol_ratio = (volumes[i] / v_ma) if (v_ma is not None and v_ma > 0) else 0.0
        # For daily bars flag >= 2.0x; for intraday use >= 3.0x to avoid noisy markers
        vol_thresh = 2.0 if is_daily else 3.0
        is_vol_spike = vol_ratio >= vol_thresh

        if is_limit_up and is_vol_spike:
            markers.append(
                ChartMarker(
                    time=p.time,
                    kind="limit_up_vol",
                    label=f"涨停·放量{vol_ratio:.1f}x",
                    position="aboveBar",
                    detail=f"涨幅 +{pct:.2f}%，成交量为20日均量 {vol_ratio:.2f} 倍",
                    pct_change=round(pct, 2),
                    vol_ratio=round(vol_ratio, 2),
                )
            )
        elif is_limit_down and is_vol_spike:
            markers.append(
                ChartMarker(
                    time=p.time,
                    kind="limit_down_vol",
                    label=f"跌停·放量{vol_ratio:.1f}x",
                    position="belowBar",
                    detail=f"跌幅 {pct:.2f}%，成交量为20日均量 {vol_ratio:.2f} 倍",
                    pct_change=round(pct, 2),
                    vol_ratio=round(vol_ratio, 2),
                )
            )
        elif is_limit_up:
            markers.append(
                ChartMarker(
                    time=p.time,
                    kind="limit_up",
                    label="涨停",
                    position="aboveBar",
                    detail=f"单日涨幅 +{pct:.2f}%",
                    pct_change=round(pct, 2),
                )
            )
        elif is_limit_down:
            markers.append(
                ChartMarker(
                    time=p.time,
                    kind="limit_down",
                    label="跌停",
                    position="belowBar",
                    detail=f"单日跌幅 {pct:.2f}%",
                    pct_change=round(pct, 2),
                )
            )
        elif is_vol_spike:
            markers.append(
                ChartMarker(
                    time=p.time,
                    kind="vol_spike",
                    label=f"放量{vol_ratio:.1f}x",
                    position="belowBar",
                    detail=f"成交量为20日均量 {vol_ratio:.2f} 倍（涨跌 {pct:+.2f}%）",
                    pct_change=round(pct, 2),
                    vol_ratio=round(vol_ratio, 2),
                )
            )

    return markers


def compute_kit_features(
    points: Sequence[HistoryPoint],
    markers: Sequence[ChartMarker],
    is_daily: bool = True,
) -> KitFeatureSnapshot | None:
    """
    Compute KiT-style 5D dimensionless log-relative candlestick features on the latest bar:
      r_gap  = ln(O_t / C_{t-1})
      r_body = ln(C_t / O_t)
      r_up   = ln(H_t / max(O_t, C_t))
      r_dn   = ln(min(O_t, C_t) / L_t)
      v_rel  = ln((V_t + 1) / (EMA20(V)_t + 1))
    Plus 20-bar annualized volatility and positive-bar ratio.
    """
    if len(points) < 2:
        return None

    last = points[-1]
    prev = points[-2]
    o = max(last.open, 1e-6)
    h = max(last.high, o, last.close, 1e-6)
    l = max(min(last.low, o, last.close), 1e-6)
    c = max(last.close, 1e-6)
    prev_c = max(prev.close, 1e-6)

    r_gap = math.log(o / prev_c)
    r_body = math.log(c / o)
    r_up = max(0.0, math.log(h / max(o, c)))
    r_dn = max(0.0, math.log(min(o, c) / l))

    vols = [float(max(0, p.volume)) for p in points]
    ema20_vols = _ema(vols, 20)
    ema_v = max(ema20_vols[-1], 0.0)
    v_rel = math.log((vols[-1] + 1.0) / (ema_v + 1.0))

    # Rolling 20-bar log-return volatility & win ratio
    vol_20d_ann_pct: float | None = None
    up_ratio_20d_pct: float | None = None
    if len(points) >= 21:
        recent = points[-21:]
        log_rets = [
            math.log(max(recent[i].close, 1e-6) / max(recent[i - 1].close, 1e-6))
            for i in range(1, len(recent))
        ]
        mean_r = sum(log_rets) / len(log_rets)
        var_r = sum((r - mean_r) ** 2 for r in log_rets) / max(1, len(log_rets) - 1)
        annualize = math.sqrt(252.0) if is_daily else math.sqrt(252.0 * 48.0)
        vol_20d_ann_pct = round(math.sqrt(var_r) * annualize * 100.0, 2)
        up_cnt = sum(1 for r in log_rets if r > 0)
        up_ratio_20d_pct = round((up_cnt / len(log_rets)) * 100.0, 1)

    limit_up_count = sum(1 for m in markers if m.kind in ("limit_up", "limit_up_vol"))
    limit_down_count = sum(1 for m in markers if m.kind in ("limit_down", "limit_down_vol"))
    vol_spike_count = sum(1 for m in markers if m.kind in ("vol_spike", "limit_up_vol", "limit_down_vol"))

    return KitFeatureSnapshot(
        as_of=str(last.time),
        r_gap=round(r_gap, 4),
        r_body=round(r_body, 4),
        r_up=round(r_up, 4),
        r_dn=round(r_dn, 4),
        v_rel=round(v_rel, 4),
        vol_20d_ann_pct=vol_20d_ann_pct,
        up_ratio_20d_pct=up_ratio_20d_pct,
        limit_up_count=limit_up_count,
        limit_down_count=limit_down_count,
        vol_spike_count=vol_spike_count,
    )


def build_benchmark_comparison(
    stock_points: Sequence[HistoryPoint],
    benchmark_points: Sequence[HistoryPoint],
    benchmark_symbol: str,
    benchmark_name: str,
) -> BenchmarkComparison | None:
    """Align daily stock & benchmark bars by YYYY-MM-DD and normalize cumulative % return."""
    bench_map = {str(p.time): p.close for p in benchmark_points if isinstance(p.time, str) and p.close > 0}
    aligned: list[tuple[str, float, float]] = []
    for p in stock_points:
        if not isinstance(p.time, str) or p.close <= 0:
            continue
        b_close = bench_map.get(p.time)
        if b_close is not None and b_close > 0:
            aligned.append((p.time, p.close, b_close))

    if len(aligned) < 2:
        return None

    base_s = aligned[0][1]
    base_b = aligned[0][2]
    cmp_points: list[BenchmarkPoint] = []
    for dt, sc, bc in aligned:
        cmp_points.append(
            BenchmarkPoint(
                time=dt,
                stock_pct=round((sc / base_s - 1.0) * 100.0, 2),
                benchmark_pct=round((bc / base_b - 1.0) * 100.0, 2),
            )
        )

    last = cmp_points[-1]
    return BenchmarkComparison(
        benchmark_symbol=benchmark_symbol,
        benchmark_name=benchmark_name,
        stock_return_pct=last.stock_pct,
        benchmark_return_pct=last.benchmark_pct,
        excess_return_pct=round(last.stock_pct - last.benchmark_pct, 2),
        points=cmp_points,
    )


def attach_indicators(
    points: Sequence[HistoryPoint],
    trim_to: int | None = None,
    symbol: str = "",
    is_daily: bool = True,
) -> tuple[list[HistoryPoint], IndicatorSummary | None, list[ChartMarker], KitFeatureSnapshot | None]:
    """
    Compute indicators, anomaly markers, and KiT 5D features over the full (optionally warmed-up)
    series, then slice the trailing `trim_to` points so early visible bars already have valid values.
    """
    enriched = compute_indicators(points)
    start_idx = 0
    if trim_to is not None and trim_to > 0 and len(enriched) > trim_to:
        start_idx = len(enriched) - trim_to

    markers = detect_anomalies(enriched, symbol=symbol, start_index=start_idx, is_daily=is_daily)
    kit_features = compute_kit_features(enriched, markers=markers, is_daily=is_daily)
    visible = enriched[start_idx:]
    return visible, build_indicator_summary(visible), markers, kit_features
