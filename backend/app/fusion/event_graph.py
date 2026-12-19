from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Sequence

from app.fusion.aligner import AlignedDataset, bar_close_datetime
from app.fusion.text_quant import QuantifiedNewsItem
from app.schemas import HistoryPoint

_MECHANISM_MAP: dict[str, str] = {
    "分红派现": "现金分红预期 → 股息率重估与长期资金配置",
    "业绩变动": "盈利预期修正 → 估值锚点重算与机构调仓",
    "主力资金": "大单净流入催化 → 短期盘口流动性与情绪强化",
    "大宗交易": "机构折溢价换手 → 筹码结构与市场定价信号",
    "回购增持": "股东增持/回购托底 → 风险偏好改善与下沿支撑",
    "减持风险": "供给增加预期 → 短期抛压上升与风险折价",
    "公司公告": "公司重大事项披露 → 基本面预期更新",
    "行业动态": "行业景气度变化 → 板块资金轮动传导",
}


@dataclass
class GraphNewsNode:
    id: str
    title: str
    published_at: str
    event_type: str
    direction: str
    polarity_score: float
    impact_intensity: float
    evidence_span: str


@dataclass
class GraphAnomalyNode:
    id: str
    date: str
    close: float
    pct_change: float
    anomaly_type: str
    detail: str
    severity: float


@dataclass
class GraphEdge:
    source_id: str
    target_id: str
    mechanism: str
    lag_hours: float
    direction: str
    strength: float
    evidence_span: str


@dataclass
class EventGraphResult:
    news_nodes: list[GraphNewsNode] = field(default_factory=list)
    anomaly_nodes: list[GraphAnomalyNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    disclaimer: str = "连线仅表示满足「新闻发布时间 ≤ 盘面异动收盘时间」的时序传导关联，不直接等同于因果关系。"


def _std(vals: Sequence[float]) -> float:
    if len(vals) < 2:
        return 1e-6
    m = sum(vals) / len(vals)
    return max(math.sqrt(sum((x - m) ** 2 for x in vals) / (len(vals) - 1)), 1e-6)


def build_event_anomaly_graph(
    aligned: AlignedDataset,
    quantified_news: Sequence[QuantifiedNewsItem],
    max_lag_hours: float = 96.0,
) -> EventGraphResult:
    """
    Construct a strictly time-ordered directed graph:
      Off-market News Event [Ni] -> Conduction Mechanism -> On-market Anomaly Bar [Aj]
    Hard rule: every edge MUST satisfy news.pub_dt <= anomaly_bar_close_dt and lag <= max_lag_hours.
    """
    bars: Sequence[HistoryPoint] = aligned.bars
    if len(bars) < 25 or not quantified_news:
        return EventGraphResult()

    # Compute baseline 60-bar distributions strictly <= T_anchor
    base_bars = bars[-61:] if len(bars) > 61 else bars
    r_gaps: list[float] = []
    r_bodies: list[float] = []
    vols: list[float] = []
    for i in range(1, len(base_bars)):
        prev_c = max(float(base_bars[i - 1].close), 1e-6)
        o = max(float(base_bars[i].open), 1e-6)
        c = max(float(base_bars[i].close), 1e-6)
        r_gaps.append(math.log(o / prev_c))
        r_bodies.append(math.log(c / o))
        vols.append(float(max(0, base_bars[i].volume)))

    gap_std = _std(r_gaps)
    body_std = _std(r_bodies)
    vol_mean = sum(vols) / max(1, len(vols))

    # Inspect bars within [window_start - 1d, anchor_dt]
    window_start_dt = aligned.anchor_dt - timedelta(days=aligned.audit.lookback_days + 1)
    candidates: list[tuple[float, GraphAnomalyNode, object]] = []

    for i in range(1, len(bars)):
        b = bars[i]
        b_dt = bar_close_datetime(b.time)
        if b_dt < window_start_dt or b_dt > aligned.anchor_dt:
            continue

        prev_c = max(float(bars[i - 1].close), 1e-6)
        o = max(float(b.open), 1e-6)
        h = max(float(b.high), o, float(b.close), 1e-6)
        l = max(min(float(b.low), o, float(b.close)), 1e-6)
        c = max(float(b.close), 1e-6)

        pct = (c - prev_c) / prev_c * 100.0
        gap_z = abs(math.log(o / prev_c)) / gap_std
        body_z = abs(math.log(c / o)) / body_std
        vol_ratio = float(max(0, b.volume)) / max(vol_mean, 1.0)
        shadow_len = max(math.log(h / max(o, c)), math.log(min(o, c) / l))

        tags: list[str] = []
        severity = 0.0
        if gap_z >= 1.6:
            tags.append(f"跳空{gap_z:.1f}σ")
            severity = max(severity, gap_z)
        if body_z >= 1.6:
            tags.append(f"大实体{body_z:.1f}σ")
            severity = max(severity, body_z)
        if vol_ratio >= 1.55:
            tags.append(f"放量{vol_ratio:.1f}x")
            severity = max(severity, vol_ratio)
        if shadow_len >= 0.022:
            tags.append("长影线博弈")
            severity = max(severity, 1.5)

        if tags:
            a_type = " · ".join(tags[:2])
        else:
            # Keep candidate score for fallback if stock was low-volatility during window
            a_type = "显著波动日"
            severity = max(gap_z, body_z, abs(pct) / 1.5, vol_ratio * 0.7)

        detail = f"收盘 {c:.2f}（{pct:+.2f}%），量能 {vol_ratio:.2f}x 均量"
        node = GraphAnomalyNode(
            id="",
            date=str(b.time),
            close=round(c, 2),
            pct_change=round(pct, 2),
            anomaly_type=a_type,
            detail=detail,
            severity=round(severity, 2),
        )
        candidates.append((severity, node, b_dt))

    # Prefer genuine anomalies, AND ensure every aligned news cluster has its subsequent closed reaction bar
    # so recent news (e.g. published last night / today morning) always maps cleanly to the next closed K-line
    # while strictly preserving news.pub_dt <= bar_close_dt.
    pub_dt_by_id = {n.news_id: n.pub_dt for n in aligned.news}
    top_news = sorted(quantified_news, key=lambda x: x.effective_weight, reverse=True)[:8]
    top_news.sort(key=lambda x: x.published_at, reverse=True)

    strong = [c for c in candidates if c[1].anomaly_type != "显著波动日"]
    chosen_by_date: dict[str, tuple[float, GraphAnomalyNode, object]] = {
        c[1].date: c for c in strong[-4:]
    }

    # For each top news item, check if an existing chosen bar already falls in [0, max_lag_hours].
    # If not, attach the earliest closed trading bar strictly at/after pub_dt (within max_lag_hours).
    candidates_by_date = sorted(candidates, key=lambda x: x[1].date)
    for it in top_news:
        pub_dt = pub_dt_by_id.get(it.news_id)
        if pub_dt is None:
            continue
        has_target = any(
            0.0 <= (b_dt - pub_dt).total_seconds() / 3600.0 <= max_lag_hours
            for _, _, b_dt in chosen_by_date.values()
        )
        if has_target:
            continue
        for sev, node, b_dt in candidates_by_date:
            lag_h = (b_dt - pub_dt).total_seconds() / 3600.0
            if 0.0 <= lag_h <= max_lag_hours:
                if node.anomaly_type == "显著波动日":
                    node.anomaly_type = "事件承接日"
                chosen_by_date[node.date] = (sev, node, b_dt)
                break

    if not chosen_by_date:
        for item in sorted(candidates, key=lambda x: x[0], reverse=True)[:4]:
            chosen_by_date[item[1].date] = item

    chosen = sorted(chosen_by_date.values(), key=lambda x: x[1].date)[-5:]

    anomaly_nodes: list[GraphAnomalyNode] = []
    anomaly_dts: dict[str, object] = {}
    for idx, (_sev, node, b_dt) in enumerate(chosen, start=1):
        node.id = f"A{idx}"
        anomaly_nodes.append(node)
        anomaly_dts[node.id] = b_dt

    news_nodes = [
        GraphNewsNode(
            id=it.news_id,
            title=it.title[:42],
            published_at=it.published_at,
            event_type=it.event_type,
            direction=it.direction,
            polarity_score=it.polarity_score,
            impact_intensity=it.impact_intensity,
            evidence_span=it.evidence_span,
        )
        for it in top_news
    ]

    # Link news -> anomaly strictly when pub_dt <= bar_close_dt and 0 <= lag <= max_lag_hours
    edges: list[GraphEdge] = []
    for it in top_news:
        pub_dt = pub_dt_by_id.get(it.news_id)
        if pub_dt is None:
            continue
        mech = _MECHANISM_MAP.get(it.event_type, f"{it.event_type} → 市场预期与风险偏好调整")
        linked_for_news = 0
        for a_node in anomaly_nodes:
            a_dt = anomaly_dts[a_node.id]
            lag_h = (a_dt - pub_dt).total_seconds() / 3600.0
            if lag_h < 0 or lag_h > max_lag_hours:
                continue
            # Hard anti-reverse-causality assertion (Slide 12)
            assert pub_dt <= a_dt, "CRITICAL: Graph edge violated news_time <= anomaly_time!"
            strength = round(min(1.0, max(0.15, it.impact_intensity * math.exp(-0.015 * lag_h))), 3)
            edges.append(
                GraphEdge(
                    source_id=it.news_id,
                    target_id=a_node.id,
                    mechanism=mech,
                    lag_hours=round(lag_h, 1),
                    direction=it.direction,
                    strength=strength,
                    evidence_span=it.evidence_span,
                )
            )
            linked_for_news += 1
            if linked_for_news >= 2:
                break

    return EventGraphResult(
        news_nodes=news_nodes,
        anomaly_nodes=anomaly_nodes,
        edges=edges,
    )
