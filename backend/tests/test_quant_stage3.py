from __future__ import annotations

import math

from app.adapters.real_adapter import RealDataAdapter
from app.main import app
from app.normalizer import normalize_symbol
from app.quant.indicators import (
    attach_indicators,
    build_benchmark_comparison,
    compute_indicators,
    detect_anomalies,
)
from app.schemas import HistoryPoint
from fastapi.testclient import TestClient


def _make_points(closes: list[float]) -> list[HistoryPoint]:
    pts: list[HistoryPoint] = []
    for idx, c in enumerate(closes):
        pts.append(
            HistoryPoint(
                time=f"2026-01-{(idx % 28) + 1:02d}",
                open=round(c * 0.995, 2),
                high=round(c * 1.01, 2),
                low=round(c * 0.99, 2),
                close=c,
                volume=100_000 + idx * 1000,
            )
        )
    return pts


def test_ma_and_boll_numerical_accuracy() -> None:
    # Constant price series -> MA == price, BOLL upper == mid == lower == price
    pts = _make_points([100.0] * 30)
    enriched = compute_indicators(pts)
    last = enriched[-1]
    assert last.ma5 == 100.0
    assert last.ma10 == 100.0
    assert last.ma20 == 100.0
    assert last.ma60 is None
    assert last.boll_upper == 100.0
    assert last.boll_mid == 100.0
    assert last.boll_lower == 100.0
    assert last.macd_dif == 0.0
    assert last.macd_dea == 0.0
    assert last.macd_hist == 0.0
    assert last.rsi6 == 50.0
    assert last.rsi12 == 50.0


def test_linear_uptrend_indicators_and_warmup_trim() -> None:
    # Monotonic uptrend of 90 bars -> MA5 > MA10 > MA20 > MA60, RSI == 100, MACD > 0
    closes = [100.0 + float(i) for i in range(90)]
    pts = _make_points(closes)
    trimmed, summary, markers, kit = attach_indicators(pts, trim_to=25, symbol="SH600519", is_daily=True)

    assert len(trimmed) == 25
    assert kit is not None
    assert kit.r_body > 0
    assert kit.r_up >= 0 and kit.r_dn >= 0
    assert kit.up_ratio_20d_pct == 100.0
    assert isinstance(markers, list)
    # Warm-up guarantees bar 0 already has MA60, BOLL, MACD, RSI24
    assert trimmed[0].ma60 is not None
    assert trimmed[0].boll_upper is not None
    assert trimmed[0].rsi24 is not None

    # Exact MA5 on last 5 closes: 185, 186, 187, 188, 189 -> 187.0
    last = trimmed[-1]
    assert last.ma5 == 187.0
    assert last.ma5 > last.ma10 > last.ma20 > last.ma60
    assert last.boll_upper > last.boll_mid > last.boll_lower
    assert math.isclose(last.boll_upper - last.boll_mid, last.boll_mid - last.boll_lower, abs_tol=0.02)
    assert last.macd_dif > 0
    assert last.rsi6 == 100.0
    assert last.rsi12 == 100.0
    assert summary is not None
    assert summary.ma_signal == "多头排列"
    assert summary.rsi_signal == "超买区间"


def test_real_adapter_graceful_fallback_on_network_error(monkeypatch) -> None:
    adapter = RealDataAdapter()

    def _fail(*_args, **_kwargs):
        raise RuntimeError("Simulated upstream outage")

    monkeypatch.setattr(adapter, "_get", _fail)
    norm = normalize_symbol("600519")

    quote, q_src, q_mock = adapter.get_quote(norm)
    assert quote.symbol == "SH600519"
    assert q_mock is True
    assert q_src == "mock_preset"

    hist, h_src, h_mock = adapter.get_history(norm, "3M")
    assert hist.symbol == "SH600519"
    assert h_mock is True
    assert h_src == "mock_preset"
    assert len(hist.points) == 66
    assert hist.points[0].ma60 is not None
    assert hist.indicators is not None
    assert hist.kit_features is not None


def test_anomaly_detection_limit_up_down_and_vol_spike() -> None:
    pts: list[HistoryPoint] = []
    price = 100.0
    for i in range(25):
        vol = 100_000
        if i == 21:
            price = round(price * 1.10, 2)  # +10% limit-up on SH60xxxx
            vol = 280_000                   # 2.8x volume spike
        elif i == 22:
            price = round(price * 0.90, 2)  # -10% limit-down
        elif i == 23:
            price = round(price * 1.02, 2)
            vol = 300_000                   # pure volume spike
        pts.append(
            HistoryPoint(
                time=f"2026-03-{i + 1:02d}",
                open=round(price * 0.99, 2),
                high=round(price * 1.01, 2),
                low=round(price * 0.98, 2),
                close=price,
                volume=vol,
            )
        )

    markers = detect_anomalies(pts, symbol="SH600519", start_index=0, is_daily=True)
    kinds = [m.kind for m in markers]
    assert "limit_up_vol" in kinds
    assert "limit_down" in kinds
    assert "vol_spike" in kinds


def test_benchmark_comparison_alignment_and_alpha() -> None:
    stock = [
        HistoryPoint(time="2026-01-01", open=100, high=102, low=99, close=100, volume=1000),
        HistoryPoint(time="2026-01-02", open=100, high=112, low=100, close=110, volume=1200),
        HistoryPoint(time="2026-01-03", open=110, high=121, low=109, close=120, volume=1500),
    ]
    bench = [
        HistoryPoint(time="2026-01-01", open=3000, high=3010, low=2990, close=3000, volume=5000),
        HistoryPoint(time="2026-01-03", open=3050, high=3160, low=3040, close=3150, volume=6000),
    ]
    cmp = build_benchmark_comparison(stock, bench, "SH000300", "沪深300")
    assert cmp is not None
    assert len(cmp.points) == 2
    assert cmp.stock_return_pct == 20.0
    assert cmp.benchmark_return_pct == 5.0
    assert cmp.excess_return_pct == 15.0


def test_history_compare_and_moneyflow_endpoints() -> None:
    client = TestClient(app)
    res_cmp = client.get("/api/v1/stocks/600519/history?range=3M&compare=SH000300")
    assert res_cmp.status_code == 200
    body = res_cmp.json()["data"]
    assert body["benchmark"] is not None
    assert body["benchmark"]["benchmark_symbol"] == "SH000300"
    assert len(body["benchmark"]["points"]) >= 20
    assert body["kit_features"] is not None

    res_mf = client.get("/api/v1/stocks/600519/moneyflow?days=10")
    assert res_mf.status_code == 200
    mf = res_mf.json()["data"]
    assert mf["symbol"] == "SH600519"
    assert isinstance(mf["supported"], bool)

    # Non-A-share symbol gracefully reports supported=False
    res_us = client.get("/api/v1/stocks/AAPL/moneyflow")
    assert res_us.status_code == 200
    assert res_us.json()["data"]["supported"] is False
