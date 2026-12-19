from __future__ import annotations

from fastapi.testclient import TestClient

from app.fusion.aligner import build_aligned_dataset
from app.fusion.fusion_core import (
    OnMarketSignal,
    compute_fusion_score,
    compute_onmarket_signal,
    run_fusion_pipeline,
)
from app.fusion.llm_client import LLMConfig, OpenAICompatibleLLMClient
from app.fusion.text_quant import OffMarketQuantSummary
from app.main import app
from app.schemas import HistoryPoint


def _sample_daily_bars() -> list[HistoryPoint]:
    dates = [
        "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30",
        "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
        "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10",
        "2026-12-11",
    ]
    bars: list[HistoryPoint] = []
    price = 1480.0
    for idx, d in enumerate(dates):
        o = round(price, 2)
        c = round(price + (4.5 if idx % 3 != 0 else -2.0), 2)
        bars.append(
            HistoryPoint(
                time=d,
                open=o,
                high=round(max(o, c) + 6.0, 2),
                low=round(min(o, c) - 5.0, 2),
                close=c,
                volume=4200000 + idx * 100000,
            )
        )
        price = c
    return bars


def test_strict_anti_lookahead_midday_cutoff() -> None:
    """
    PPT Slide 04 & 11 classroom test:
    When anchor is 2026-12-11 11:30:
      - News at 12:00 and 15:00 MUST be rejected as future leaks.
      - Daily bar 2026-12-11 (closes at 15:00) MUST be rejected; last closed bar is 2026-12-10.
      - Decay weights strictly decrease with age_hours.
    """
    raw_news = [
        {"id": 1, "source": "eastmoney_news", "media_name": "证券时报", "title": "旧闻超窗", "clean_content": "内容", "url": "http://x/1", "published_at": "2026-11-15 10:00"},
        {"id": 2, "source": "cninfo_ann", "media_name": "巨潮资讯网", "title": "昨日盘后分红公告", "clean_content": "拟每10股派现256元", "url": "http://x/2", "published_at": "2026-12-10 19:40"},
        {"id": 3, "source": "eastmoney_news", "media_name": "财联社", "title": "今日盘前快讯", "clean_content": "白酒板块资金流入", "url": "http://x/3", "published_at": "2026-12-11 08:45"},
        {"id": 4, "source": "eastmoney_news", "media_name": "财联社", "title": "上午盘中快讯", "clean_content": "主力净买超2亿", "url": "http://x/4", "published_at": "2026-12-11 11:10"},
        {"id": 5, "source": "eastmoney_news", "media_name": "财联社", "title": "午间未来新闻(应拦截)", "clean_content": "12点发布", "url": "http://x/5", "published_at": "2026-12-11 12:00"},
        {"id": 6, "source": "eastmoney_news", "media_name": "财联社", "title": "收盘复盘(应拦截)", "clean_content": "15点发布", "url": "http://x/6", "published_at": "2026-12-11 15:00"},
    ]

    aligned = build_aligned_dataset(
        symbol="SH600519",
        raw_bars=_sample_daily_bars(),
        raw_news_rows=raw_news,
        anchor_time="2026-12-11 11:30",
        lookback_days=10,
    )

    assert aligned.audit.assertion_passed is True
    assert aligned.audit.aligned_news_count == 3
    assert aligned.audit.excluded_future_news_count == 2
    assert aligned.audit.excluded_too_old_news_count == 1
    assert aligned.audit.excluded_future_bars_count == 1
    assert aligned.audit.last_closed_bar_time == "2026-12-10"

    # Strictly ordered newest -> oldest; decay_weight monotonically decreases
    assert [n.published_at for n in aligned.news] == [
        "2026-12-11 11:10",
        "2026-12-11 08:45",
        "2026-12-10 19:40",
    ]
    assert aligned.news[0].decay_weight > aligned.news[1].decay_weight > aligned.news[2].decay_weight


def test_volatility_gate_conservatism_and_quadrants() -> None:
    """
    PPT Slide 08 classroom check:
    Higher volatility must shrink vol_gate and pull P_fusion closer to 0.50 (more conservative).
    """
    base_in = OnMarketSignal(
        anchor_close=1500.0,
        last_bar_time="2026-12-10",
        horizon_bars=5,
        num_paths=16,
        mu_ret=0.025,
        sigma_vol=0.012,
        hist_vol_median=0.012,
        p_up_in=0.75,
        q05_ret=-0.03,
        q25_ret=0.005,
        q75_ret=0.04,
        q95_ret=0.07,
        price_q05=1455.0,
        price_q25=1507.5,
        price_q75=1560.0,
        price_q95=1605.0,
        tech_bias=0.30,
        tech_summary="多头",
        ma_signal="多头排列",
        macd_signal="红柱多头",
        rsi_signal="中性区间",
    )
    bull_ext = OffMarketQuantSummary(
        s_ext=0.75, i_ext=0.85, d_ext=0.10, avg_confidence=0.85,
        bullish_count=3, neutral_count=0, bearish_count=0, items=[],
    )
    bear_ext = OffMarketQuantSummary(
        s_ext=-0.70, i_ext=0.80, d_ext=0.15, avg_confidence=0.80,
        bullish_count=0, neutral_count=0, bearish_count=3, items=[],
    )

    f_calm = compute_fusion_score(base_in, bull_ext)
    high_vol_in = OnMarketSignal(**{**base_in.__dict__, "sigma_vol": 0.036})
    f_volatile = compute_fusion_score(high_vol_in, bull_ext)

    assert f_calm.quadrant_code == "I"
    assert f_volatile.vol_gate < f_calm.vol_gate
    assert abs(f_volatile.p_fusion - 0.5) < abs(f_calm.p_fusion - 0.5)

    # Quadrant III: positive on-market, negative off-market
    f_q3 = compute_fusion_score(base_in, bear_ext)
    assert f_q3.quadrant_code == "III"
    assert f_q3.csi < f_calm.csi


def test_end_to_end_fusion_pipeline_with_mocked_llm() -> None:
    raw_news = [
        {"id": 10, "source": "cninfo_ann", "media_name": "巨潮资讯网", "title": "贵州茅台拟派现320亿元", "clean_content": "公司实施中期分红每10股派256元", "url": "http://x/10", "published_at": "2026-12-10 18:30"},
        {"id": 11, "source": "eastmoney_news", "media_name": "证券时报", "title": "白酒行业资金净流入", "clean_content": "贵州茅台获主力资金净流入2.21亿元", "url": "http://x/11", "published_at": "2026-12-11 10:15"},
    ]
    aligned = build_aligned_dataset(
        symbol="SH600519",
        raw_bars=_sample_daily_bars(),
        raw_news_rows=raw_news,
        anchor_time="2026-12-11 15:00",
        lookback_days=10,
    )

    class _FakeLLMClient(OpenAICompatibleLLMClient):
        def __init__(self) -> None:
            super().__init__(
                LLMConfig(
                    base_url="http://10.3.68.122:30088/llm-gw/v1",
                    api_key="test-fake-key",
                    model="deepseek-v4.1-flash",
                    fallback_models=("deepseek-v4.1-flash",),
                    timeout_seconds=10.0,
                )
            )
            self.calls = 0

        def chat_json(self, system_prompt, user_prompt, *, temperature=0.0, max_tokens=1800):
            assert temperature == 0.0
            self.calls += 1
            if self.calls == 1:
                return {
                    "items": [
                        {
                            "news_id": "N1",
                            "event_type": "主力资金",
                            "direction": "BULLISH",
                            "polarity_score": 0.72,
                            "impact_intensity": 0.75,
                            "confidence": 0.85,
                            "half_life_bars": 5,
                            "evidence_span": "贵州茅台获主力资金净流入2.21亿元",
                        },
                        {
                            "news_id": "N2",
                            "event_type": "分红派现",
                            "direction": "BULLISH",
                            "polarity_score": 0.88,
                            "impact_intensity": 0.90,
                            "confidence": 0.92,
                            "half_life_bars": 12,
                            "evidence_span": "公司实施中期分红每10股派256元",
                        },
                    ]
                }
            return {
                "market_state": "截至2026-12-11收盘，盘面路径分布偏强。",
                "news_impact": "结合[N1]主力资金流入与[N2]中期分红公告，场外情绪偏利好。",
                "fusion_verdict": "场内外同向偏多，综合CSI处于偏多区间（未校准不代表必然上涨）。",
                "risk_watch": "需关注q05下行尾部支撑，若跌破则当前偏多判断失效。",
            }

    fake_llm = _FakeLLMClient()
    result = run_fusion_pipeline(
        symbol="SH600519",
        stock_name="贵州茅台",
        aligned=aligned,
        llm_client=fake_llm,
    )

    assert fake_llm.calls == 2
    assert result.off_market.bullish_count == 2
    assert result.off_market.s_ext > 0.7
    assert result.fusion.csi > 50.0
    assert "[N1]" in result.markdown_report
    assert "时间对齐" in result.markdown_report
    assert result.audit["assertion_passed"] is True


def test_fusion_status_and_unconfigured_guard(monkeypatch) -> None:
    import app.fusion.llm_client as llm_mod

    monkeypatch.setattr(llm_mod, "load_local_env", lambda force=False: None)
    monkeypatch.setenv("LLM_API_KEY", "your_api_key_here")
    client = TestClient(app)
    r_status = client.get("/api/fusion/status")
    assert r_status.status_code == 200
    assert r_status.json()["configured"] is False

    r_run = client.post("/api/fusion/analyze", json={"symbol": "SH600519", "anchor_time": "2026-12-11 15:00"})
    assert r_run.status_code == 503
    assert "LLM_API_KEY" in r_run.json()["detail"]


def _make_bars(n: int) -> list[HistoryPoint]:
    from datetime import date, timedelta

    bars: list[HistoryPoint] = []
    cur = date(2026, 4, 1)
    price = 1450.0
    while len(bars) < n:
        if cur.weekday() < 5:
            idx = len(bars)
            o = round(price, 2)
            delta = 6.5 if idx % 3 != 0 else -5.2
            c = round(price + delta, 2)
            bars.append(
                HistoryPoint(
                    time=cur.isoformat(),
                    open=o,
                    high=round(max(o, c) + 8.0, 2),
                    low=round(min(o, c) - 7.0, 2),
                    close=c,
                    volume=4_000_000 + (idx % 7) * 180_000,
                )
            )
            price = c
        cur += timedelta(days=1)
    return bars


def test_event_graph_strict_time_direction_and_debate_mocked() -> None:
    from app.fusion import (
        build_event_anomaly_graph,
        compute_fusion_score,
        compute_onmarket_signal,
        run_multi_agent_debate,
    )
    from app.fusion.text_quant import OffMarketQuantSummary, QuantifiedNewsItem

    bars = _make_bars(80)
    # Inject a clear volume + bullish body anomaly on the last bar (bars[-1])
    bars[-1].close = round(bars[-1].open * 1.045, 2)
    bars[-1].high = round(bars[-1].close * 1.01, 2)
    bars[-1].volume = bars[-1].volume * 4

    last_date = bars[-1].time
    prev_date = bars[-2].time
    news = [
        {
            "id": 1,
            "published_at": f"{prev_date} 20:00",
            "source": "cninfo",
            "media_name": "巨潮资讯",
            "title": "贵州茅台发布现金分红实施公告",
            "clean_content": "每股派发现金红利25.6元。",
            "url": "https://example.com/div",
        },
        {
            "id": 2,
            "published_at": f"{last_date} 10:15",
            "source": "eastmoney",
            "media_name": "东方财富",
            "title": "主力资金大幅净流入白酒龙头",
            "clean_content": "早盘主力资金净流入超过3亿元。",
            "url": "https://example.com/flow",
        },
    ]
    aligned = build_aligned_dataset(
        symbol="SH600519",
        raw_bars=bars,
        raw_news_rows=news,
        anchor_time=f"{last_date} 15:00",
        lookback_days=10,
    )
    q_items = [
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
            event_type="分红派现" if i == 0 else "主力资金",
            direction="BULLISH",
            polarity_score=0.75,
            impact_intensity=0.85,
            confidence=0.9,
            half_life_bars=5,
            evidence_span=n.title,
            effective_weight=n.decay_weight * 0.85,
        )
        for i, n in enumerate(aligned.news)
    ]

    graph = build_event_anomaly_graph(aligned, q_items)
    assert len(graph.anomaly_nodes) >= 1
    assert len(graph.edges) >= 1
    for edge in graph.edges:
        assert edge.lag_hours >= 0.0
        assert edge.lag_hours <= 96.0

    on_market = compute_onmarket_signal(aligned)
    off_market = OffMarketQuantSummary(
        s_ext=0.75,
        i_ext=0.85,
        d_ext=0.05,
        avg_confidence=0.9,
        bullish_count=2,
        neutral_count=0,
        bearish_count=0,
        items=q_items,
    )
    fusion = compute_fusion_score(on_market, off_market)

    class _FakeDebateLLM(OpenAICompatibleLLMClient):
        def __init__(self) -> None:
            super().__init__(
                LLMConfig(
                    base_url="http://10.3.68.122:30088/llm-gw/v1",
                    api_key="test-key",
                    model="deepseek-v4.1-flash",
                    fallback_models=("deepseek-v4.1-flash",),
                    timeout_seconds=10.0,
                )
            )

        def chat_json(self, system_prompt, user_prompt, *, temperature=0.0, max_tokens=1800):
            if "多头分析师" in system_prompt:
                return {
                    "summary": "分红与主力资金共振支撑短线偏多",
                    "key_points": ["[N1] 现金分红提供股息支撑", "[N2] 主力资金流入改善情绪"],
                    "cited_news": ["N1", "N2"],
                }
            if "空头分析师" in system_prompt:
                return {
                    "summary": "需警惕利好兑现后的短线波动回撤",
                    "key_points": ["短线放量上冲后存在获利回吐风险", "需关注5%下行风险位支撑"],
                    "cited_news": ["N1"],
                }
            return {
                "bull_weight_pct": 62,
                "bear_weight_pct": 38,
                "confidence": "中",
                "fact_check_passed": True,
                "verdict": "综合场外分红与资金流入证据及盘面放量表现，给予多头较高权重，但仍需防范短期兑现回撤。",
                "invalidation_conditions": ["放量跌破5%下行风险位", "后续出现大额减持或业绩下修公告"],
            }

    debate = run_multi_agent_debate(
        symbol="SH600519",
        stock_name="贵州茅台",
        aligned=aligned,
        on_market=on_market,
        off_market=off_market,
        fusion=fusion,
        llm_client=_FakeDebateLLM(),
    )
    assert debate.judge.bull_weight_pct + debate.judge.bear_weight_pct == 100
    assert debate.judge.fact_check_passed is True
    assert "N1" in debate.bull.cited_news


def test_rolling_ablation_zero_leakage_and_metrics() -> None:
    from app.fusion import run_rolling_ablation

    bars = _make_bars(130)
    # Create chronological news spanning multiple days inside the 130-bar history
    news = []
    for idx in range(30, 120, 4):
        dt = bars[idx].time
        is_pos = idx % 8 == 0
        news.append(
            {
                "id": idx,
                "published_at": f"{dt} 10:00",
                "source": "eastmoney",
                "media_name": "东方财富",
                "title": "主力资金大幅净流入与分红利好" if is_pos else "行业承压出现短线抛压风险",
                "clean_content": "机构增持回暖" if is_pos else "短期净流出下滑",
                "url": f"https://example.com/{idx}",
            }
        )

    res = run_rolling_ablation(
        symbol="SH600519",
        raw_bars=bars,
        raw_news_rows=news,
        horizon_days=3,
        lookback_days=7,
    )
    assert res.zero_leakage_verified is True
    assert len(res.folds) == 3
    assert len(res.groups) == 3
    assert len(res.top_features) >= 4
    for g in res.groups:
        assert 0.0 <= g.accuracy_pct <= 100.0
        assert 0.0 <= g.auc <= 1.0
        assert -1.0 <= g.rank_ic <= 1.0
        assert 0.0 <= g.brier_score <= 1.0
    # Verify strict chronological fold ordering with T+H purge gap (train_end < val_start)
    for f in res.folds:
        assert f.train_start <= f.train_end < f.val_start <= f.val_end
    # Verify pure off-market group has 4 pure text features and fusion adds interaction (8+4+1=13)
    assert res.groups[0].feature_count == 8
    assert res.groups[1].feature_count == 4
    assert res.groups[2].feature_count == 13
    # Verify independent out-of-sample Platt calibration summary is present and bounded
    assert res.calibration is not None
    assert res.calibration.eval_samples > 0
    assert 0.0 <= res.calibration.raw_brier <= 1.0
    assert 0.0 <= res.calibration.cal_brier <= 1.0
    assert 0.0 <= res.calibration.cal_ece <= 1.0


def test_audit_hardening_seconds_cutoff_and_omitted_llm_item() -> None:
    from app.fusion.text_quant import quantify_aligned_news_with_llm

    bars = _sample_daily_bars()
    # 15:00:59 MUST be rejected at 15:00 cutoff; missing timestamp MUST also be rejected
    news = [
        {
            "id": 1,
            "published_at": "2026-12-11 14:59:59",
            "source": "eastmoney",
            "media_name": "东方财富",
            "title": "收盘前最后一秒合法快讯",
            "clean_content": "收盘前发布，应纳入。",
            "url": "https://example.com/ok",
        },
        {
            "id": 2,
            "published_at": "2026-12-11 15:00:59",
            "source": "eastmoney",
            "media_name": "东方财富",
            "title": "收盘后59秒越界快讯",
            "clean_content": "晚于15:00:00，必须拦截。",
            "url": "https://example.com/leak",
        },
        {
            "id": 3,
            "published_at": "",
            "source": "eastmoney",
            "media_name": "东方财富",
            "title": "缺失发布时间新闻",
            "clean_content": "无发布时间，不可纳入。",
            "url": "https://example.com/empty",
        },
    ]
    aligned = build_aligned_dataset(
        symbol="SH600519",
        raw_bars=bars,
        raw_news_rows=news,
        anchor_time="2026-12-11 15:00",
        lookback_days=5,
    )
    assert aligned.audit.aligned_news_count == 1
    assert aligned.audit.excluded_future_news_count == 1
    assert aligned.news[0].title == "收盘前最后一秒合法快讯"

    # When LLM omits an item (returns empty items list), it must be marked zero-weight, NOT fake 0.4/0.7
    class _EmptyLLM(OpenAICompatibleLLMClient):
        def __init__(self) -> None:
            super().__init__(
                LLMConfig(
                    base_url="http://10.3.68.122:30088/llm-gw/v1",
                    api_key="test-key",
                    model="deepseek-v4.1-flash",
                    fallback_models=("deepseek-v4.1-flash",),
                    timeout_seconds=10.0,
                )
            )

        def chat_json(self, system_prompt, user_prompt, *, temperature=0.0, max_tokens=1800):
            return {"items": []}

    summary = quantify_aligned_news_with_llm(
        symbol="SH600519",
        stock_name="贵州茅台",
        anchor_time=aligned.audit.anchor_time,
        aligned_news=aligned.news,
        llm_client=_EmptyLLM(),
    )
    assert len(summary.items) == 1
    assert summary.items[0].event_type == "模型未返回"
    assert summary.items[0].confidence == 0.0
    assert summary.items[0].impact_intensity == 0.0
    assert summary.items[0].effective_weight == 0.0
    assert summary.s_ext == 0.0
    assert summary.i_ext == 0.0

    # Verify repeat-event harmonic damping (1/k) on duplicate dividend reports
    from app.fusion.text_quant import QuantifiedNewsItem, aggregate_offmarket_features

    dup_items = [
        QuantifiedNewsItem(
            news_id=f"N{i}",
            published_at="2026-12-11 10:00",
            age_hours=5.0,
            decay_weight=0.88,
            session_bucket="上午盘中",
            source="eastmoney",
            media_name="东方财富",
            title=f"贵州茅台分红报道{i}",
            url=f"https://example.com/{i}",
            event_type="分红派现",
            direction="BULLISH",
            polarity_score=0.7,
            impact_intensity=0.8,
            confidence=0.9,
            half_life_bars=5,
            evidence_span="每股派25.6元",
            effective_weight=0.88 * 0.8 * 0.9,
        )
        for i in (1, 2, 3)
    ]
    dedup_res = aggregate_offmarket_features(dup_items)
    assert dedup_res.deduplicated_count == 2
    assert dedup_res.items[0].dedup_factor == 1.0
    assert dedup_res.items[1].dedup_factor == 0.5
    assert round(dedup_res.items[2].dedup_factor, 2) == 0.33
