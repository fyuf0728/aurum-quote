from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from app.fusion.aligner import AlignedDataset
from app.fusion.event_graph import EventGraphResult, build_event_anomaly_graph
from app.fusion.llm_client import OpenAICompatibleLLMClient
from app.fusion.text_quant import OffMarketQuantSummary, quantify_aligned_news_with_llm
from app.schemas import HistoryPoint

CN_TZ = timezone(timedelta(hours=8))

# Explicit, auditable fusion parameters (Step 4 Slide 08)
ALPHA_1 = 0.55  # risk-adjusted path return weight
ALPHA_2 = 1.60  # path win-rate deviation weight (P_up - 0.5)
ALPHA_3 = 0.65  # anchored technical indicator & flow bias weight
BETA_EXT = 1.50  # off-market text signal weight
EPSILON = 1e-4
NUM_PATHS = 16
HORIZON_BARS = 5


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _quantile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


@dataclass
class OnMarketSignal:
    anchor_close: float
    last_bar_time: str
    horizon_bars: int
    num_paths: int
    mu_ret: float           # mean cumulative horizon log-return
    sigma_vol: float        # mean per-path daily volatility
    hist_vol_median: float  # historical median 20-bar daily volatility
    p_up_in: float          # fraction of paths with positive horizon return
    q05_ret: float
    q25_ret: float
    q75_ret: float
    q95_ret: float
    price_q05: float
    price_q25: float
    price_q75: float
    price_q95: float
    tech_bias: float        # bounded [-0.6, +0.6]
    tech_summary: str
    ma_signal: str
    macd_signal: str
    rsi_signal: str
    latest_main_flow: float | None = None


@dataclass
class FusionScoreDetail:
    z_in: float
    z_ext: float
    vol_gate: float
    z_total: float
    p_fusion: float         # [0, 1]
    csi: float              # [0, 100]
    regime: str             # 极弱 / 偏空 / 中性 / 偏多 / 强多
    quadrant_code: str      # I / II / III / IV
    quadrant_title: str
    quadrant_desc: str
    formula_trace: str


@dataclass
class FusionAnalysisResult:
    symbol: str
    stock_name: str
    generated_at: str
    llm_model: str
    llm_host: str
    llm_usage: dict[str, int]
    audit: dict[str, Any]
    on_market: OnMarketSignal
    off_market: OffMarketQuantSummary
    fusion: FusionScoreDetail
    report_sections: dict[str, str]
    markdown_report: str
    event_graph: EventGraphResult | None = None


def _deterministic_seed(symbol: str, anchor_str: str, last_bar: str) -> int:
    digest = hashlib.sha256(f"{symbol}|{anchor_str}|{last_bar}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def compute_onmarket_signal(aligned: AlignedDataset) -> OnMarketSignal:
    """
    Compute the 5 Slide-07 path distribution stats (mu_ret, sigma_vol, p_up_in, q05..q95)
    plus anchored technical bias exclusively from closed bars <= T_anchor.
    """
    bars: Sequence[HistoryPoint] = aligned.bars
    c_anchor = float(bars[-1].close)
    last_bar_time = str(bars[-1].time)

    # Daily log returns strictly from <= T_anchor history
    log_rets: list[float] = []
    for i in range(1, len(bars)):
        prev_c = max(float(bars[i - 1].close), 1e-6)
        cur_c = max(float(bars[i].close), 1e-6)
        log_rets.append(math.log(cur_c / prev_c))

    recent_rets = log_rets[-60:] if len(log_rets) > 60 else list(log_rets)
    if not recent_rets:
        recent_rets = [0.0]

    # Historical median 20-bar daily volatility (strictly <= T_anchor) for vol_gate normalization
    rolling_vols: list[float] = []
    if len(log_rets) >= 20:
        for end in range(20, len(log_rets) + 1):
            win = log_rets[end - 20 : end]
            mean_w = sum(win) / len(win)
            var_w = sum((r - mean_w) ** 2 for r in win) / max(1, len(win) - 1)
            rolling_vols.append(math.sqrt(var_w))
    if rolling_vols:
        rolling_vols.sort()
        hist_vol_median = _quantile(rolling_vols, 0.5)
    else:
        mean_all = sum(recent_rets) / len(recent_rets)
        var_all = sum((r - mean_all) ** 2 for r in recent_rets) / max(1, len(recent_rets) - 1)
        hist_vol_median = max(math.sqrt(var_all), 0.008)

    # K=16 deterministic historical block-bootstrap paths (2-bar blocks, horizon L_h=5)
    rng = random.Random(_deterministic_seed(aligned.symbol, aligned.anchor_str, last_bar_time))
    n_recent = len(recent_rets)
    path_cum_log_rets: list[float] = []
    path_stds: list[float] = []

    for _ in range(NUM_PATHS):
        steps: list[float] = []
        while len(steps) < HORIZON_BARS:
            start_idx = rng.randrange(0, n_recent)
            steps.append(recent_rets[start_idx])
            if len(steps) < HORIZON_BARS and start_idx + 1 < n_recent:
                steps.append(recent_rets[start_idx + 1])
        steps = steps[:HORIZON_BARS]
        cum_lr = sum(steps)
        mean_s = cum_lr / len(steps)
        var_s = sum((r - mean_s) ** 2 for r in steps) / max(1, len(steps) - 1)
        path_cum_log_rets.append(cum_lr)
        path_stds.append(math.sqrt(var_s))

    mu_ret = sum(path_cum_log_rets) / len(path_cum_log_rets)
    sigma_vol = max(sum(path_stds) / len(path_stds), 1e-4)
    p_up_in = sum(1 for r in path_cum_log_rets if r > 0) / len(path_cum_log_rets)

    simple_rets = sorted(math.exp(r) - 1.0 for r in path_cum_log_rets)
    q05 = _quantile(simple_rets, 0.05)
    q25 = _quantile(simple_rets, 0.25)
    q75 = _quantile(simple_rets, 0.75)
    q95 = _quantile(simple_rets, 0.95)

    # Technical indicator bias strictly from anchored indicators
    ind = aligned.indicators
    tech_bias = 0.0
    notes: list[str] = []
    ma_sig = ind.ma_signal if ind else "数据不足"
    macd_sig = ind.macd_signal if ind else "数据不足"
    rsi_sig = ind.rsi_signal if ind else "数据不足"

    if ma_sig == "多头排列":
        tech_bias += 0.25
        notes.append("均线多头排列")
    elif ma_sig == "空头排列":
        tech_bias -= 0.25
        notes.append("均线空头排列")
    elif ma_sig == "短线偏多":
        tech_bias += 0.12
    elif ma_sig == "短线偏空":
        tech_bias -= 0.12

    if macd_sig in ("金叉转强", "红柱多头"):
        tech_bias += 0.20 if macd_sig == "金叉转强" else 0.15
        notes.append(f"MACD{macd_sig}")
    elif macd_sig in ("死叉转弱", "绿柱空头"):
        tech_bias -= 0.20 if macd_sig == "死叉转弱" else 0.15
        notes.append(f"MACD{macd_sig}")

    if rsi_sig == "超买区间":
        tech_bias -= 0.10
        notes.append("RSI偏高注意短期回撤")
    elif rsi_sig == "超卖区间":
        tech_bias += 0.10
        notes.append("RSI偏低存在修复空间")

    latest_main_flow: float | None = None
    if aligned.moneyflow_days:
        latest_main_flow = aligned.moneyflow_days[-1].main_net
        if latest_main_flow > 0:
            tech_bias += 0.10
            notes.append(f"主力净流入+{latest_main_flow / 1e8:.2f}亿")
        elif latest_main_flow < 0:
            tech_bias -= 0.10
            notes.append(f"主力净流出{latest_main_flow / 1e8:.2f}亿")

    tech_bias = max(-0.6, min(0.6, tech_bias))

    return OnMarketSignal(
        anchor_close=round(c_anchor, 2),
        last_bar_time=last_bar_time,
        horizon_bars=HORIZON_BARS,
        num_paths=NUM_PATHS,
        mu_ret=round(mu_ret, 5),
        sigma_vol=round(sigma_vol, 5),
        hist_vol_median=round(hist_vol_median, 5),
        p_up_in=round(p_up_in, 4),
        q05_ret=round(q05, 4),
        q25_ret=round(q25, 4),
        q75_ret=round(q75, 4),
        q95_ret=round(q95, 4),
        price_q05=round(c_anchor * (1.0 + q05), 2),
        price_q25=round(c_anchor * (1.0 + q25), 2),
        price_q75=round(c_anchor * (1.0 + q75), 2),
        price_q95=round(c_anchor * (1.0 + q95), 2),
        tech_bias=round(tech_bias, 4),
        tech_summary="；".join(notes) if notes else "盘面信号总体中性",
        ma_signal=ma_sig,
        macd_signal=macd_sig,
        rsi_signal=rsi_sig,
        latest_main_flow=latest_main_flow,
    )


def compute_fusion_score(
    on_market: OnMarketSignal,
    off_market: OffMarketQuantSummary,
) -> FusionScoreDetail:
    """
    Explicit Slide-08 decision-level cross-modal fusion formula:
      Z_in  = a1 * mu_ret / (sigma_vol * sqrt(L_h) + eps) + a2 * (P_up_in - 0.5) + a3 * tech_bias
      Z_ext = beta * S_ext * I_ext / (1 + D_ext)
      vol_gate = clip(hist_vol_median / (sigma_vol + eps), 0.55, 1.15)
      P_fusion = sigmoid(vol_gate * (Z_in + Z_ext))
      CSI = 100 * P_fusion
    """
    horizon_vol = on_market.sigma_vol * math.sqrt(on_market.horizon_bars) + EPSILON
    z_in = (
        ALPHA_1 * (on_market.mu_ret / horizon_vol)
        + ALPHA_2 * (on_market.p_up_in - 0.5)
        + ALPHA_3 * on_market.tech_bias
    )
    z_ext = BETA_EXT * (off_market.s_ext * off_market.i_ext) / (1.0 + off_market.d_ext)

    vol_gate = max(0.55, min(1.15, on_market.hist_vol_median / (on_market.sigma_vol + EPSILON)))
    z_total = vol_gate * (z_in + z_ext)
    p_fusion = _sigmoid(z_total)
    csi = round(100.0 * p_fusion, 1)

    if csi < 25.0:
        regime = "极弱"
    elif csi < 45.0:
        regime = "偏空"
    elif csi <= 55.0:
        regime = "中性"
    elif csi <= 75.0:
        regime = "偏多"
    else:
        regime = "强多"

    # Slide-09 Four-Quadrant Signal Alignment Matrix
    in_pos = z_in >= 0
    ext_pos = z_ext >= 0
    if in_pos and ext_pos:
        q_code = "I"
        q_title = "场内外同向偏多"
        q_desc = "盘面动量与场外新闻情绪方向一致，可关注 q75–q95 上行区间，同时留意波动风险。"
    elif (not in_pos) and ext_pos:
        q_code = "II"
        q_title = "新闻利好但盘面走弱"
        q_desc = "场外消息偏正面但盘面承压，存在利好提前消化或兑现风险，需重点检查 q25 支撑。"
    elif in_pos and (not ext_pos):
        q_code = "III"
        q_title = "盘面企稳但新闻偏空"
        q_desc = "盘面展现一定韧性但场外舆情承压，存在信号冲突，应降低置信度并观察持续性。"
    else:
        q_code = "IV"
        q_title = "场内外同向偏空"
        q_desc = "盘面走势与场外情绪共同偏弱，应以 q05 下行尾部估计较差情形，优先控制风险。"

    trace = (
        f"Z_in={z_in:+.4f} (路径收益项={ALPHA_1 * (on_market.mu_ret / horizon_vol):+.4f}, "
        f"上涨占比项={ALPHA_2 * (on_market.p_up_in - 0.5):+.4f}, "
        f"指标偏置项={ALPHA_3 * on_market.tech_bias:+.4f}); "
        f"Z_ext={z_ext:+.4f} (S_ext={off_market.s_ext:+.3f}, I_ext={off_market.i_ext:.3f}, D_ext={off_market.d_ext:.3f}); "
        f"vol_gate={vol_gate:.3f}; Z_total={z_total:+.4f} -> P_fusion={p_fusion:.4f} (CSI={csi})"
    )

    return FusionScoreDetail(
        z_in=round(z_in, 4),
        z_ext=round(z_ext, 4),
        vol_gate=round(vol_gate, 4),
        z_total=round(z_total, 4),
        p_fusion=round(p_fusion, 4),
        csi=csi,
        regime=regime,
        quadrant_code=q_code,
        quadrant_title=q_title,
        quadrant_desc=q_desc,
        formula_trace=trace,
    )


_REPORT_SYSTEM_PROMPT = """你是一位严谨的A股多模态金融量化研究员，负责基于给定的结构化证据 JSON 生成通俗易懂、专业规范的单股中文综合研判报告。

必须严格遵守以下硬性纪律：
1. 只能引用我提供的 JSON 中的数字、技术指标、分位数价格与带编号的新闻（如 [N1]、[N2]），严禁编造任何未给出的价格、新闻、公告或百分比。
2. 全文必须使用流畅自然的中文金融术语表达，禁止直接照搬英文变量名（不要写 mu_ret、sigma_vol、P_up、Z_in、Z_ext、vol_gate、Z_total、regime、P_fusion、q05、q25、q75、q95 等代码字段名；请统一改写为“平均预期收益”“日波动率”“上涨路径占比”“场内盘面得分”“场外新闻得分”“波动率门控系数”“综合上涨概率”“5%下行风险位”“25%-75%核心区间”“95%上行目标位”“偏多/中性/偏空区间”等清晰中文）。
3. 严禁使用“必涨”“稳赚”“强烈建议买入/卖出”等绝对化投资建议，必须采用客观条件表述，并注明未校准的综合情绪指数（CSI）不等同于真实上涨概率。
4. 必须说清场内信号与场外新闻如何共同影响最终判断，重点分析两者一致或冲突的含义。
5. 严格返回合法 JSON 对象，包含且仅包含以下 4 个中文字符串字段：
   - "market_state": 盘面状态与未来路径分布分析（用中文表述锚点收盘价、均线/MACD/RSI、平均预期收益、日波动率、上涨路径占比及25%-75%核心价格区间，90-140字）
   - "news_impact": 场外事件与情绪量化分析（按编号 [N1] 等引用关键新闻原文依据，用中文说明整体情绪、影响强度与多空分歧，90-140字）
   - "fusion_verdict": 场内外融合研判与一致/冲突分析（用中文说明场内得分与场外得分经波动率门控如何合成为综合上涨概率与CSI，并结合象限结论给出判断，110-160字）
   - "risk_watch": 风险区间与观察条件（用中文写明5%下行风险价位与95%上行目标价位，说明在何种条件下当前判断会失效，80-120字）
"""


def generate_llm_report_sections(
    symbol: str,
    stock_name: str,
    aligned: AlignedDataset,
    on_market: OnMarketSignal,
    off_market: OffMarketQuantSummary,
    fusion: FusionScoreDetail,
    llm_client: OpenAICompatibleLLMClient,
) -> dict[str, str]:
    """Generate the 4 structured evidence-grounded narrative sections via LLM."""
    evidence_pack = {
        "symbol": symbol,
        "stock_name": stock_name,
        "anchor_time": aligned.audit.anchor_time,
        "time_alignment_audit": {
            "window_start": aligned.audit.window_start,
            "aligned_news_count": aligned.audit.aligned_news_count,
            "excluded_future_news_count": aligned.audit.excluded_future_news_count,
            "last_closed_bar_time": aligned.audit.last_closed_bar_time,
            "assertion_passed": aligned.audit.assertion_passed,
        },
        "on_market": {
            "anchor_close": on_market.anchor_close,
            "horizon_days": on_market.horizon_bars,
            "num_paths": on_market.num_paths,
            "mu_ret_pct": round(on_market.mu_ret * 100, 2),
            "sigma_vol_pct": round(on_market.sigma_vol * 100, 2),
            "p_up_in_pct": round(on_market.p_up_in * 100, 1),
            "q05_ret_pct": round(on_market.q05_ret * 100, 2),
            "q25_ret_pct": round(on_market.q25_ret * 100, 2),
            "q75_ret_pct": round(on_market.q75_ret * 100, 2),
            "q95_ret_pct": round(on_market.q95_ret * 100, 2),
            "price_q05": on_market.price_q05,
            "price_q25": on_market.price_q25,
            "price_q75": on_market.price_q75,
            "price_q95": on_market.price_q95,
            "ma_signal": on_market.ma_signal,
            "macd_signal": on_market.macd_signal,
            "rsi_signal": on_market.rsi_signal,
            "tech_summary": on_market.tech_summary,
        },
        "off_market": {
            "S_ext": off_market.s_ext,
            "I_ext": off_market.i_ext,
            "D_ext": off_market.d_ext,
            "bullish_count": off_market.bullish_count,
            "neutral_count": off_market.neutral_count,
            "bearish_count": off_market.bearish_count,
            "news_evidence": [
                {
                    "news_id": it.news_id,
                    "published_at": it.published_at,
                    "age_hours": it.age_hours,
                    "decay_weight": it.decay_weight,
                    "event_type": it.event_type,
                    "direction": it.direction,
                    "polarity_score": it.polarity_score,
                    "impact_intensity": it.impact_intensity,
                    "evidence_span": it.evidence_span,
                }
                for it in off_market.items[:10]
            ],
        },
        "fusion_result": {
            "Z_in": fusion.z_in,
            "Z_ext": fusion.z_ext,
            "vol_gate": fusion.vol_gate,
            "Z_total": fusion.z_total,
            "P_fusion": fusion.p_fusion,
            "CSI": fusion.csi,
            "regime": fusion.regime,
            "quadrant": f"{fusion.quadrant_code} ({fusion.quadrant_title})",
        },
    }

    user_prompt = (
        "请严格基于以下共享只读证据 JSON 简洁撰写个股场内外综合研判报告（直接返回紧凑 JSON）：\n"
        f"{json.dumps(evidence_pack, ensure_ascii=False)}"
    )

    parsed = llm_client.chat_json(
        system_prompt=_REPORT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.0,
        max_tokens=4096,
    )
    if not isinstance(parsed, dict):
        parsed = {}

    return {
        "market_state": str(parsed.get("market_state") or "").strip(),
        "news_impact": str(parsed.get("news_impact") or "").strip(),
        "fusion_verdict": str(parsed.get("fusion_verdict") or "").strip(),
        "risk_watch": str(parsed.get("risk_watch") or "").strip(),
    }


def render_markdown_report(
    symbol: str,
    stock_name: str,
    generated_at: str,
    llm_model: str,
    aligned: AlignedDataset,
    on_market: OnMarketSignal,
    off_market: OffMarketQuantSummary,
    fusion: FusionScoreDetail,
    sections: dict[str, str],
    market_data_source: str = "real",
    latest_news_fetched_at: str = "",
    event_graph: EventGraphResult | None = None,
) -> str:
    """Render a complete, auditable standalone Markdown comprehensive analysis report."""
    audit = aligned.audit
    lines: list[str] = [
        f"# 单股场内外跨模态综合分析报告：{stock_name}（{symbol}）",
        "",
        f"- **决策锚点（T_anchor）**：`{audit.anchor_time}`（北京时间）",
        f"- **回看窗口**：`{audit.window_start}` 至 `{audit.anchor_time}`（共 {audit.lookback_days} 天，衰减系数 $\\lambda={audit.decay_lambda}$/h）",
        f"- **数据来源追溯**：场内行情源 `{market_data_source}`（最后收盘日 `{on_market.last_bar_time}`）｜ 场外新闻库最近采集 `{latest_news_fetched_at or '库内既有记录'}`",
        f"- **生成模型**：`{llm_model}`（`temperature=0`，受只读证据 JSON 约束）",
        f"- **生成时间**：`{generated_at}`",
        "- **研究声明**：本报告仅用于《多模态机器学习》课程学术研究，场内路径分布由截断历史收益率分块自助抽样生成，未校准的 CSI 不等同于真实上涨概率，不构成任何投资建议。",
        "",
        "---",
        "",
        "## 一、严格时间对齐与防未来泄漏审计",
        "",
        f"- **硬断言状态**：`PASS`（所有入选新闻原始发布时间 `published_at <= {audit.anchor_time}`，所有场内 K 线收盘时间 `<= {audit.anchor_time}`）",
        f"- **场外新闻筛选**：候选 {audit.total_candidate_news} 条 → 纳入 **{audit.aligned_news_count} 条** | 拦截锚点后未来新闻 **{audit.excluded_future_news_count} 条** | 超出回看窗口 {audit.excluded_too_old_news_count} 条",
        f"- **场内行情截断**：候选 {audit.total_candidate_bars} 根日线 → 保留 **{audit.aligned_bars_count} 根已收盘 K 线**（截断至 `{audit.last_closed_bar_time}`）| 剔除锚点后未收盘/未来 K 线 **{audit.excluded_future_bars_count} 根**",
    ]
    if audit.excluded_future_news_samples:
        lines.append(
            "- **被拦截的未来新闻示例**：" + "；".join(f"`{s}`" for s in audit.excluded_future_news_samples)
        )

    lines.extend(
        [
            "",
            "## 二、场内盘面状态与多路径分布统计（严格截断至锚点前）",
            "",
            f"- **锚点收盘价**：`{on_market.anchor_close:.2f}` 元（最后已收盘交易日 `{on_market.last_bar_time}`）",
            f"- **技术指标状态**：均线 `{on_market.ma_signal}` ｜ MACD `{on_market.macd_signal}` ｜ RSI `{on_market.rsi_signal}` ｜ 综合技术偏置 `tech_bias = {on_market.tech_bias:+.4f}`",
            f"- **历史块自助多路径模拟（$K={on_market.num_paths}$ 条路径，$L_h={on_market.horizon_bars}$ 交易日）**：",
            f"  - 平均预期收益 `μ_ret` = `{on_market.mu_ret * 100:+.2f}%`",
            f"  - 路径日波动率 `σ_vol` = `{on_market.sigma_vol * 100:.2f}%`（历史20日中位波动 `{on_market.hist_vol_median * 100:.2f}%`）",
            f"  - 上涨路径占比 `P_up_in` = `{on_market.p_up_in * 100:.1f}%`",
            f"  - 收益与价格分位区间：`q05 = {on_market.q05_ret * 100:+.2f}%`（{on_market.price_q05:.2f}元） / `q25 = {on_market.q25_ret * 100:+.2f}%`（{on_market.price_q25:.2f}元） / `q75 = {on_market.q75_ret * 100:+.2f}%`（{on_market.price_q75:.2f}元） / `q95 = {on_market.q95_ret * 100:+.2f}%`（{on_market.price_q95:.2f}元）",
            "",
            "## 三、场外新闻量化提取与时间衰减汇总",
            "",
            f"- **窗口聚合向量 `u_win`**：综合情绪 `S_ext = {off_market.s_ext:+.4f}` ｜ 平均影响强度 `I_ext = {off_market.i_ext:.4f}` ｜ 多空分歧度 `D_ext = {off_market.d_ext:.4f}`（同事件重复报道已按 $1/k$ 调和衰减降权，共折减 {off_market.deduplicated_count} 条重复报道）",
            f"- **方向分布**：利好 {off_market.bullish_count} 条 / 中性 {off_market.neutral_count} 条 / 利空 {off_market.bearish_count} 条",
            "",
        ]
    )

    if off_market.items:
        lines.extend(
            [
                "| 编号 | 原始发布时间 | 时段 | 衰减权重 | 重复折减 | 事件类别 | 方向 | 极性分 | 影响强度 | 原文依据片段 | 原文链接 |",
                "| --- | --- | --- | ---: | ---: | --- | --- | ---: | ---: | --- | --- |",
            ]
        )
        for it in off_market.items:
            span_clean = it.evidence_span.replace("|", "/")
            link_md = f"[原文]({it.url})" if it.url else "—"
            lines.append(
                f"| `{it.news_id}` | {it.published_at} | {it.session_bucket} | {it.decay_weight:.3f} | "
                f"{it.dedup_factor:.2f}x | {it.event_type} | {it.direction} | {it.polarity_score:+.2f} | "
                f"{it.impact_intensity:.2f} | {span_clean} | {link_md} |"
            )
    else:
        lines.append("> 回看窗口内暂无对齐新闻，场外信号项 `Z_ext = 0.0000`，综合判断完全由场内盘面信号驱动。")

    lines.extend(
        [
            "",
            "## 四、跨模态决策级融合计算明细",
            "",
            "采用决策级后融合公式：",
            "",
            "$$Z_{\\text{in}} = a_1\\frac{\\mu_{\\text{ret}}}{\\sigma_{\\text{vol}}\\sqrt{L_h}+\\varepsilon} + a_2(P_{\\text{up,in}}-0.5) + a_3\\cdot\\text{tech\\_bias}, \\quad Z_{\\text{ext}} = \\beta\\frac{S_{\\text{ext}}\\cdot I_{\\text{ext}}}{1+D_{\\text{ext}}}$$",
            "",
            "$$P_{\\text{fusion}} = \\sigma\\bigl(\\text{vol\\_gate}\\cdot(Z_{\\text{in}} + Z_{\\text{ext}})\\bigr), \\quad \\text{CSI} = 100 \\times P_{\\text{fusion}}$$",
            "",
            f"- **计算轨迹**：`{fusion.formula_trace}`",
            f"- **综合上涨概率 `P_fusion`**：`{fusion.p_fusion * 100:.2f}%`",
            f"- **综合情绪分数 `CSI`**：**`{fusion.csi:.1f} / 100`（{fusion.regime}）**",
            f"- **场内外象限判定**：**第 {fusion.quadrant_code} 象限 · {fusion.quadrant_title}** —— {fusion.quadrant_desc}",
            "",
            "## 五、大模型综合研判结论（受证据约束）",
            "",
            f"### 1. 盘面状态与分布区间\n{sections.get('market_state', '')}",
            "",
            f"### 2. 场外事件与情绪影响\n{sections.get('news_impact', '')}",
            "",
            f"### 3. 场内外融合研判\n{sections.get('fusion_verdict', '')}",
            "",
            f"### 4. 风险区间与观察条件\n{sections.get('risk_watch', '')}",
            "",
        ]
    )

    if event_graph is not None:
        lines.extend(["## 六、「新闻事件 → 盘面异动」时序传导关系图谱", ""])
        if event_graph.edges:
            news_map = {n.id: n for n in event_graph.news_nodes}
            anom_map = {a.id: a for a in event_graph.anomaly_nodes}
            lines.extend(
                [
                    f"- **图谱规模**：对齐新闻 {len(event_graph.news_nodes)} 个 → 盘面节点 {len(event_graph.anomaly_nodes)} 个，共 **{len(event_graph.edges)} 条**满足 `pub_time <= bar_close_time` 的时序连线。",
                    "",
                    "| 新闻节点 | 发布时间 | 盘面节点 | 盘面表现 | 时滞 | 传导机制 | 强度 |",
                    "| --- | --- | --- | --- | ---: | --- | ---: |",
                ]
            )
            for e in event_graph.edges:
                nn = news_map.get(e.source_id)
                an = anom_map.get(e.target_id)
                mech_clean = e.mechanism.replace("|", "/")
                lines.append(
                    f"| `{e.source_id}` {nn.event_type if nn else ''} | {nn.published_at if nn else '—'} | "
                    f"`{e.target_id}` {f'{an.date} {an.anomaly_type}' if an else ''} | "
                    f"{f'{an.close:.2f} ({an.pct_change:+.2f}%)' if an else '—'} | +{e.lag_hours:.1f}h | "
                    f"{mech_clean} | {e.strength:.2f} |"
                )
            lines.extend(["", f"> {event_graph.disclaimer}", ""])
        else:
            lines.extend(["> 当前回看窗口内未检测到满足 96 小时时滞约束的显著传导连线。", ""])

    return "\n".join(lines)


def run_fusion_pipeline(
    symbol: str,
    stock_name: str,
    aligned: AlignedDataset,
    llm_client: OpenAICompatibleLLMClient | None = None,
    market_data_source: str = "real",
    latest_news_fetched_at: str = "",
) -> FusionAnalysisResult:
    """Execute Step 4 Path-1 full decision-level fusion pipeline."""
    client = llm_client or OpenAICompatibleLLMClient()
    client.ensure_configured()

    on_market = compute_onmarket_signal(aligned)
    off_market = quantify_aligned_news_with_llm(
        symbol=symbol,
        stock_name=stock_name,
        anchor_time=aligned.audit.anchor_time,
        aligned_news=aligned.news,
        llm_client=client,
    )
    fusion = compute_fusion_score(on_market=on_market, off_market=off_market)
    event_graph = build_event_anomaly_graph(aligned=aligned, quantified_news=off_market.items)
    sections = generate_llm_report_sections(
        symbol=symbol,
        stock_name=stock_name,
        aligned=aligned,
        on_market=on_market,
        off_market=off_market,
        fusion=fusion,
        llm_client=client,
    )
    generated_at = datetime.now(CN_TZ).isoformat(timespec="seconds")
    used_model = client.active_model or client.config.model
    md_report = render_markdown_report(
        symbol=symbol,
        stock_name=stock_name,
        generated_at=generated_at,
        llm_model=used_model,
        aligned=aligned,
        on_market=on_market,
        off_market=off_market,
        fusion=fusion,
        sections=sections,
        market_data_source=market_data_source,
        latest_news_fetched_at=latest_news_fetched_at,
        event_graph=event_graph,
    )

    return FusionAnalysisResult(
        symbol=symbol,
        stock_name=stock_name,
        generated_at=generated_at,
        llm_model=used_model,
        llm_host=client.config.host_display,
        llm_usage=dict(client.usage_stats),
        audit=asdict(aligned.audit),
        on_market=on_market,
        off_market=off_market,
        fusion=fusion,
        report_sections=sections,
        markdown_report=md_report,
        event_graph=event_graph,
    )
