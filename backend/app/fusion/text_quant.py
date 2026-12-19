from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import math
from typing import Any, Sequence

from app.fusion.aligner import AlignedNewsItem
from app.fusion.llm_client import OpenAICompatibleLLMClient


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


@dataclass
class QuantifiedNewsItem:
    news_id: str
    published_at: str
    age_hours: float
    decay_weight: float
    session_bucket: str
    source: str
    media_name: str
    title: str
    url: str
    event_type: str
    direction: str  # BULLISH | NEUTRAL | BEARISH
    polarity_score: float  # [-1.0, +1.0]
    impact_intensity: float  # [0.0, 1.0]
    confidence: float  # [0.0, 1.0]
    half_life_bars: int
    evidence_span: str
    effective_weight: float
    dedup_factor: float = 1.0


@dataclass
class OffMarketQuantSummary:
    s_ext: float  # weighted polarity in [-1, 1]
    i_ext: float  # decay-weighted impact intensity in [0, 1]
    d_ext: float  # weighted polarity disagreement (std) in [0, 1]
    avg_confidence: float
    bullish_count: int
    neutral_count: int
    bearish_count: int
    items: list[QuantifiedNewsItem]
    deduplicated_count: int = 0


_TEXT_QUANT_SYSTEM_PROMPT = """你是一位严谨的A股量化金融NLP抽取专家。
你的任务是对提供的每一条已通过时间对齐的个股新闻/公告进行结构化事件抽取与情感量化。

严格遵守以下规则：
1. 只能基于我提供的新闻标题与正文内容打分，严禁引入外部知识或编造原文中不存在的数字和事实。
2. 必须先在原文中定位依据片段（evidence_span，尽量摘录原文短句，不超过45字），再给出分数。
3. 必须严格返回合法 JSON 对象，顶层格式为 {"items": [...]}，不要输出任何额外说明文字。
4. 每个元素必须包含字段：
   - news_id: 字符串，必须与输入编号完全一致（如 "N1"）
   - event_type: 简短中文事件类别（如 "分红派现"、"业绩变动"、"主力资金"、"大宗交易"、"回购增持"、"减持风险"、"公司公告"、"行业动态"、"市场行情"）
   - direction: 仅允许 "BULLISH"、"NEUTRAL"、"BEARISH" 三者之一
   - polarity_score: 浮点数，范围 [-1.0, 1.0]（利好为正、中性接近0、利空为负）
   - impact_intensity: 浮点数，范围 [0.0, 1.0]（对股价短期影响强度，重大分红/业绩/并购可0.7-0.95，普通市场汇总0.25-0.5）
   - confidence: 浮点数，范围 [0.0, 1.0]（判断置信度）
   - half_life_bars: 整数，范围 [1, 30]（预计影响持续的交易日半衰期）
   - evidence_span: 原文关键依据短句
"""


def aggregate_offmarket_features(items: Sequence[QuantifiedNewsItem]) -> OffMarketQuantSummary:
    """
    Pure Python aggregation of window-level off-market features u_win = [S_ext, I_ext, D_ext].
    Applies harmonic repeat-event damping (1/k for k-th repeat of same event_type + direction)
    so syndicated reposts of the exact same corporate event (e.g. 9 dividend articles) do not
    linearly inflate the off-market score. Never delegates arithmetic to the LLM.
    """
    if not items:
        return OffMarketQuantSummary(
            s_ext=0.0,
            i_ext=0.0,
            d_ext=0.0,
            avg_confidence=0.0,
            bullish_count=0,
            neutral_count=0,
            bearish_count=0,
            items=[],
            deduplicated_count=0,
        )

    # Harmonic damping for repeated reports of the same (event_type, direction) cluster
    cluster_counts: dict[tuple[str, str], int] = {}
    damped_items: list[QuantifiedNewsItem] = []
    dedup_hits = 0

    for it in items:
        if it.confidence <= 0.0 or it.event_type == "模型未返回":
            damped_items.append(it)
            continue
        key = (it.event_type.strip(), it.direction)
        k = cluster_counts.get(key, 0) + 1
        cluster_counts[key] = k
        factor = round(1.0 / k, 4)
        if k > 1:
            dedup_hits += 1
        damped_w = round(it.impact_intensity * it.confidence * it.decay_weight * factor, 5)
        damped_items.append(
            QuantifiedNewsItem(
                news_id=it.news_id,
                published_at=it.published_at,
                age_hours=it.age_hours,
                decay_weight=it.decay_weight,
                session_bucket=it.session_bucket,
                source=it.source,
                media_name=it.media_name,
                title=it.title,
                url=it.url,
                event_type=it.event_type,
                direction=it.direction,
                polarity_score=it.polarity_score,
                impact_intensity=it.impact_intensity,
                confidence=it.confidence,
                half_life_bars=it.half_life_bars,
                evidence_span=it.evidence_span,
                effective_weight=damped_w,
                dedup_factor=factor,
            )
        )

    total_w = sum(it.effective_weight for it in damped_items)
    total_decay = sum(it.decay_weight * it.dedup_factor for it in damped_items if it.confidence > 0.0)

    if total_w > 1e-9:
        s_ext = sum(it.effective_weight * it.polarity_score for it in damped_items) / total_w
        var_pol = sum(it.effective_weight * ((it.polarity_score - s_ext) ** 2) for it in damped_items) / total_w
        d_ext = math.sqrt(max(0.0, var_pol))
    else:
        s_ext = 0.0
        d_ext = 0.0

    if total_decay > 1e-9:
        i_ext = (
            sum(it.decay_weight * it.dedup_factor * it.impact_intensity for it in damped_items if it.confidence > 0.0)
            / total_decay
        )
        avg_conf = (
            sum(it.decay_weight * it.dedup_factor * it.confidence for it in damped_items if it.confidence > 0.0)
            / total_decay
        )
    else:
        i_ext = 0.0
        avg_conf = 0.0

    bullish = sum(1 for it in damped_items if it.direction == "BULLISH" and it.confidence > 0.0)
    neutral = sum(1 for it in damped_items if it.direction == "NEUTRAL" and it.confidence > 0.0)
    bearish = sum(1 for it in damped_items if it.direction == "BEARISH" and it.confidence > 0.0)

    return OffMarketQuantSummary(
        s_ext=round(_clamp(s_ext, -1.0, 1.0), 4),
        i_ext=round(_clamp(i_ext, 0.0, 1.0), 4),
        d_ext=round(_clamp(d_ext, 0.0, 1.0), 4),
        avg_confidence=round(_clamp(avg_conf, 0.0, 1.0), 4),
        bullish_count=bullish,
        neutral_count=neutral,
        bearish_count=bearish,
        items=damped_items,
        deduplicated_count=dedup_hits,
    )


def _quantify_batch(
    symbol: str,
    stock_name: str,
    anchor_time: str,
    batch: Sequence[AlignedNewsItem],
    llm_client: OpenAICompatibleLLMClient,
) -> dict[str, dict[str, Any]]:
    payload_items = [
        {
            "news_id": it.news_id,
            "published_at": it.published_at,
            "source": "公告" if it.source == "cninfo_ann" else "新闻",
            "title": it.title[:60],
            "content": it.clean_content[:120],
        }
        for it in batch
    ]
    user_prompt = (
        f"标的：{stock_name}（{symbol}），锚点：{anchor_time}。\n"
        f"请简洁快速地对以下 {len(payload_items)} 条新闻逐条输出紧凑 JSON（不要冗长思考）：\n"
        f"{json.dumps(payload_items, ensure_ascii=False)}"
    )
    parsed = llm_client.chat_json(
        system_prompt=_TEXT_QUANT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.0,
        max_tokens=4096,
    )
    if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
        raw_list = [x for x in parsed["items"] if isinstance(x, dict)]
    elif isinstance(parsed, list):
        raw_list = [x for x in parsed if isinstance(x, dict)]
    else:
        raw_list = []

    out: dict[str, dict[str, Any]] = {}
    for entry in raw_list:
        nid = str(entry.get("news_id") or "").strip().upper()
        if nid:
            out[nid] = entry
    return out


def quantify_aligned_news_with_llm(
    symbol: str,
    stock_name: str,
    anchor_time: str,
    aligned_news: Sequence[AlignedNewsItem],
    llm_client: OpenAICompatibleLLMClient,
    batch_size: int = 8,
) -> OffMarketQuantSummary:
    """
    Quantify ALL aligned news items within the lookback window by splitting into compact
    batches (<=8 items each) and running them concurrently against the LLM gateway,
    then aggregating u_win = [S_ext, I_ext, D_ext] strictly in Python.
    """
    if not aligned_news:
        llm_client.ensure_configured()
        return aggregate_offmarket_features([])

    batches = [
        list(aligned_news[i : i + batch_size])
        for i in range(0, len(aligned_news), batch_size)
    ]

    by_id: dict[str, dict[str, Any]] = {}
    if len(batches) == 1:
        by_id.update(_quantify_batch(symbol, stock_name, anchor_time, batches[0], llm_client))
    else:
        max_workers = min(3, len(batches))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(_quantify_batch, symbol, stock_name, anchor_time, b, llm_client)
                for b in batches
            ]
            for fut in futures:
                by_id.update(fut.result())

    quantified: list[QuantifiedNewsItem] = []
    for base in aligned_news:
        entry = by_id.get(base.news_id.upper())
        if not entry:
            # Never fabricate fake neutral 0.4/0.7 scores when LLM omits an item:
            # mark explicitly as omitted with 0 weight so S_ext/I_ext are unpolluted.
            quantified.append(
                QuantifiedNewsItem(
                    news_id=base.news_id,
                    published_at=base.published_at,
                    age_hours=base.age_hours,
                    decay_weight=base.decay_weight,
                    session_bucket=base.session_bucket,
                    source=base.source,
                    media_name=base.media_name,
                    title=base.title,
                    url=base.url,
                    event_type="模型未返回",
                    direction="NEUTRAL",
                    polarity_score=0.0,
                    impact_intensity=0.0,
                    confidence=0.0,
                    half_life_bars=1,
                    evidence_span="（模型本批次未返回该条结构化评分，已置零权重排除）",
                    effective_weight=0.0,
                )
            )
            continue

        raw_dir = str(entry.get("direction") or "NEUTRAL").strip().upper()
        if raw_dir not in ("BULLISH", "NEUTRAL", "BEARISH"):
            raw_dir = "NEUTRAL"

        try:
            pol = _clamp(float(entry.get("polarity_score", 0.0)), -1.0, 1.0)
        except (TypeError, ValueError):
            pol = 0.0
        try:
            imp = _clamp(float(entry.get("impact_intensity", 0.4)), 0.0, 1.0)
        except (TypeError, ValueError):
            imp = 0.4
        try:
            conf = _clamp(float(entry.get("confidence", 0.7)), 0.0, 1.0)
        except (TypeError, ValueError):
            conf = 0.7
        try:
            hl = max(1, min(30, int(round(float(entry.get("half_life_bars", 5))))))
        except (TypeError, ValueError):
            hl = 5

        # Keep polarity sign consistent with explicit direction label
        if raw_dir == "BULLISH" and pol < 0:
            pol = abs(pol)
        elif raw_dir == "BEARISH" and pol > 0:
            pol = -abs(pol)

        event_type = str(entry.get("event_type") or "市场资讯").strip()[:24]
        evidence_span = str(entry.get("evidence_span") or base.title).strip()[:90]
        eff_w = round(imp * conf * base.decay_weight, 5)

        quantified.append(
            QuantifiedNewsItem(
                news_id=base.news_id,
                published_at=base.published_at,
                age_hours=base.age_hours,
                decay_weight=base.decay_weight,
                session_bucket=base.session_bucket,
                source=base.source,
                media_name=base.media_name,
                title=base.title,
                url=base.url,
                event_type=event_type,
                direction=raw_dir,
                polarity_score=round(pol, 3),
                impact_intensity=round(imp, 3),
                confidence=round(conf, 3),
                half_life_bars=hl,
                evidence_span=evidence_span,
                effective_weight=eff_w,
            )
        )

    return aggregate_offmarket_features(quantified)
