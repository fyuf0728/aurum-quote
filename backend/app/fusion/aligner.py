from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from app.quant.indicators import attach_indicators
from app.schemas import HistoryPoint, IndicatorSummary, KitFeatureSnapshot, MoneyFlowDay

CN_TZ = timezone(timedelta(hours=8))
DEFAULT_LOOKBACK_DAYS = 10
DEFAULT_DECAY_LAMBDA = 0.025  # per hour (~27.7h half-life)


def parse_cn_datetime(raw: str | None) -> datetime | None:
    """Parse common China-time strings into timezone-aware datetime (UTC+8)."""
    s = (raw or "").strip()
    if not s:
        return None
    normalized = s.replace("T", " ").replace("/", "-")
    # Strip trailing +08:00 / Z suffix for uniform CST parsing
    if "+" in normalized:
        normalized = normalized.split("+", 1)[0].strip()
    elif normalized.endswith("Z"):
        normalized = normalized[:-1].strip()

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(normalized[: len(fmt.replace("%Y", "2026").replace("%m", "01").replace("%d", "01").replace("%H", "00").replace("%M", "00").replace("%S", "00"))], fmt)
            if fmt == "%Y-%m-%d":
                # Date-only anchor defaults to A-share market close 15:00
                dt = dt.replace(hour=15, minute=0, second=0)
            return dt.replace(tzinfo=CN_TZ)
        except ValueError:
            continue
    return None


def classify_session_bucket(pub_dt: datetime) -> str:
    """Label when a news item was published relative to A-share trading sessions."""
    if pub_dt.weekday() >= 5:
        return "周末/非交易日"
    hhmm = pub_dt.hour * 100 + pub_dt.minute
    if hhmm < 930:
        return "盘前"
    if 930 <= hhmm <= 1130:
        return "上午盘中"
    if 1130 < hhmm < 1300:
        return "午间休市"
    if 1300 <= hhmm <= 1500:
        return "下午盘中"
    return "盘后"


def bar_close_datetime(bar_time: int | str) -> datetime:
    """
    Return the exact completion/close timestamp of a bar in UTC+8.
    - Daily bar 'YYYY-MM-DD' completes at A-share close 15:00 of that date.
    - Intraday UNIX timestamp completes at that exact timestamp.
    """
    if isinstance(bar_time, (int, float)):
        return datetime.fromtimestamp(float(bar_time), tz=CN_TZ)
    dt = parse_cn_datetime(str(bar_time))
    if dt is None:
        raise ValueError(f"Unparseable bar time: {bar_time!r}")
    return dt


@dataclass
class AlignedNewsItem:
    news_id: str
    db_id: int
    source: str
    media_name: str
    title: str
    clean_content: str
    url: str
    published_at: str
    pub_dt: datetime
    age_hours: float
    decay_weight: float
    session_bucket: str


@dataclass
class AlignmentAudit:
    anchor_time: str
    lookback_days: int
    window_start: str
    decay_lambda: float
    total_candidate_news: int
    aligned_news_count: int
    excluded_future_news_count: int
    excluded_too_old_news_count: int
    excluded_future_news_samples: list[str] = field(default_factory=list)
    total_candidate_bars: int = 0
    aligned_bars_count: int = 0
    excluded_future_bars_count: int = 0
    last_closed_bar_time: str = ""
    assertion_passed: bool = True


@dataclass
class AlignedDataset:
    symbol: str
    anchor_dt: datetime
    anchor_str: str
    audit: AlignmentAudit
    news: list[AlignedNewsItem]
    bars: list[HistoryPoint]
    indicators: IndicatorSummary | None
    kit_features: KitFeatureSnapshot | None
    moneyflow_days: list[MoneyFlowDay]


def align_news_strict(
    raw_rows: Sequence[dict[str, Any]],
    anchor_dt: datetime,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    decay_lambda: float = DEFAULT_DECAY_LAMBDA,
    max_items: int = 50,
) -> tuple[list[AlignedNewsItem], int, int, list[str]]:
    """
    Strictly filter off-market news using ONLY original `published_at` (never `fetched_at`).
    Guarantees: window_start <= pub_dt <= anchor_dt with an explicit hard assertion.
    """
    window_start = anchor_dt - timedelta(days=max(1, lookback_days))
    kept: list[tuple[datetime, dict[str, Any]]] = []
    excluded_future = 0
    excluded_too_old = 0
    future_samples: list[str] = []

    for row in raw_rows:
        pub_raw = str(row.get("published_at") or "").strip()
        pub_dt = parse_cn_datetime(pub_raw)
        if pub_dt is None:
            # Reject items without a verifiable original publish timestamp
            excluded_too_old += 1
            continue

        if pub_dt > anchor_dt:
            excluded_future += 1
            if len(future_samples) < 3:
                title_short = str(row.get("title") or "")[:28]
                future_samples.append(f"{pub_dt.strftime('%Y-%m-%d %H:%M')} | {title_short}")
            continue

        if pub_dt < window_start:
            excluded_too_old += 1
            continue

        kept.append((pub_dt, row))

    # Hard anti-look-ahead assertion (Step 4 Slide 04)
    assert all(pub_dt <= anchor_dt for pub_dt, _ in kept), (
        "CRITICAL: Future news item leaked past anchor_dt!"
    )

    # Sort newest-first so most recent items receive N1, N2, ...
    kept.sort(key=lambda pair: pair[0], reverse=True)
    kept = kept[:max(1, max_items)]

    aligned: list[AlignedNewsItem] = []
    for idx, (pub_dt, row) in enumerate(kept, start=1):
        age_hours = max(0.0, (anchor_dt - pub_dt).total_seconds() / 3600.0)
        decay_w = math.exp(-decay_lambda * age_hours)
        aligned.append(
            AlignedNewsItem(
                news_id=f"N{idx}",
                db_id=int(row.get("id") or idx),
                source=str(row.get("source") or "unknown"),
                media_name=str(row.get("media_name") or ""),
                title=str(row.get("title") or "").strip(),
                clean_content=str(row.get("clean_content") or "").strip(),
                url=str(row.get("url") or "").strip(),
                published_at=pub_dt.strftime("%Y-%m-%d %H:%M"),
                pub_dt=pub_dt,
                age_hours=round(age_hours, 2),
                decay_weight=round(decay_w, 4),
                session_bucket=classify_session_bucket(pub_dt),
            )
        )

    # Second defense-in-depth assertion on final output
    assert all(item.pub_dt <= anchor_dt for item in aligned), (
        "CRITICAL: AlignedNewsItem violated pub_dt <= anchor_dt!"
    )

    return aligned, excluded_future, excluded_too_old, future_samples


def align_market_bars_strict(
    raw_bars: Sequence[HistoryPoint],
    anchor_dt: datetime,
    symbol: str,
) -> tuple[list[HistoryPoint], IndicatorSummary | None, KitFeatureSnapshot | None, int]:
    """
    Strictly truncate OHLCV bars to ONLY closed bars with bar_close_dt <= anchor_dt,
    then recompute ALL indicators & KiT features exclusively on the truncated history.
    """
    kept_raw: list[HistoryPoint] = []
    excluded_future_bars = 0

    for bar in raw_bars:
        close_dt = bar_close_datetime(bar.time)
        if close_dt > anchor_dt:
            excluded_future_bars += 1
            continue
        kept_raw.append(
            HistoryPoint(
                time=bar.time,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
        )

    # Hard anti-look-ahead assertion on OHLCV bars
    assert all(bar_close_datetime(b.time) <= anchor_dt for b in kept_raw), (
        "CRITICAL: Future OHLCV bar leaked past anchor_dt!"
    )

    if not kept_raw:
        return [], None, None, excluded_future_bars

    enriched, summary, _markers, kit_features = attach_indicators(
        kept_raw,
        trim_to=None,
        symbol=symbol,
        is_daily=isinstance(kept_raw[-1].time, str),
    )
    return enriched, summary, kit_features, excluded_future_bars


def align_moneyflow_strict(
    flow_days: Sequence[MoneyFlowDay],
    anchor_dt: datetime,
) -> list[MoneyFlowDay]:
    """Keep only completed daily capital-flow records whose close (15:00) <= anchor_dt."""
    kept: list[MoneyFlowDay] = []
    for day in flow_days:
        close_dt = parse_cn_datetime(day.date)
        if close_dt is not None and close_dt <= anchor_dt:
            kept.append(day)
    assert all((parse_cn_datetime(d.date) or anchor_dt) <= anchor_dt for d in kept)
    return kept


def build_aligned_dataset(
    symbol: str,
    raw_bars: Sequence[HistoryPoint],
    raw_news_rows: Sequence[dict[str, Any]],
    raw_moneyflow_days: Sequence[MoneyFlowDay] = (),
    anchor_time: str | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    decay_lambda: float = DEFAULT_DECAY_LAMBDA,
    max_news: int = 50,
) -> AlignedDataset:
    """Build a strictly look-ahead-free aligned multimodal snapshot at `anchor_time`."""
    anchor_dt = parse_cn_datetime(anchor_time)
    if anchor_dt is None:
        # Default to latest closed bar timestamp if available, else current Beijing time
        if raw_bars:
            anchor_dt = bar_close_datetime(raw_bars[-1].time)
        else:
            anchor_dt = datetime.now(CN_TZ).replace(second=0, microsecond=0)

    bars, indicators, kit_features, excluded_bars = align_market_bars_strict(
        raw_bars=raw_bars,
        anchor_dt=anchor_dt,
        symbol=symbol,
    )
    if len(bars) < 5:
        raise ValueError(
            f"在锚点 {anchor_dt.strftime('%Y-%m-%d %H:%M')} 之前仅有 {len(bars)} 根已收盘 K 线（至少需要 5 根），"
            "请将决策锚点调整至更晚的交易日。"
        )

    news, excluded_future_news, excluded_old_news, future_samples = align_news_strict(
        raw_rows=raw_news_rows,
        anchor_dt=anchor_dt,
        lookback_days=lookback_days,
        decay_lambda=decay_lambda,
        max_items=max_news,
    )
    flow_days = align_moneyflow_strict(raw_moneyflow_days, anchor_dt)

    window_start = anchor_dt - timedelta(days=max(1, lookback_days))
    audit = AlignmentAudit(
        anchor_time=anchor_dt.strftime("%Y-%m-%d %H:%M"),
        lookback_days=lookback_days,
        window_start=window_start.strftime("%Y-%m-%d %H:%M"),
        decay_lambda=decay_lambda,
        total_candidate_news=len(raw_news_rows),
        aligned_news_count=len(news),
        excluded_future_news_count=excluded_future_news,
        excluded_too_old_news_count=excluded_old_news,
        excluded_future_news_samples=future_samples,
        total_candidate_bars=len(raw_bars),
        aligned_bars_count=len(bars),
        excluded_future_bars_count=excluded_bars,
        last_closed_bar_time=str(bars[-1].time),
        assertion_passed=True,
    )

    return AlignedDataset(
        symbol=symbol,
        anchor_dt=anchor_dt,
        anchor_str=anchor_dt.strftime("%Y-%m-%d %H:%M"),
        audit=audit,
        news=news,
        bars=bars,
        indicators=indicators,
        kit_features=kit_features,
        moneyflow_days=flow_days,
    )
