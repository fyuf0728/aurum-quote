from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from app.fusion.aligner import AlignedDataset
from app.fusion.fusion_core import FusionScoreDetail, OnMarketSignal
from app.fusion.llm_client import OpenAICompatibleLLMClient
from app.fusion.text_quant import OffMarketQuantSummary


@dataclass
class DebateRoleOutput:
    role: str
    stance: str
    summary: str
    key_points: list[str]
    cited_news: list[str]


@dataclass
class JudgeVerdictOutput:
    bull_weight_pct: int
    bear_weight_pct: int
    confidence: str
    fact_check_passed: bool
    verdict: str
    invalidation_conditions: list[str]


@dataclass
class MultiAgentDebateResult:
    symbol: str
    stock_name: str
    anchor_time: str
    llm_model: str
    llm_usage: dict[str, int]
    bull: DebateRoleOutput
    bear: DebateRoleOutput
    judge: JudgeVerdictOutput


_BULL_SYSTEM_PROMPT = """你是一位A股量化多头分析师（Bull）。你只能读取提供的只读共享证据 JSON，严禁编造任何新闻、价格或指标。
要求：
1. 重点挖掘利好新闻编号（如 [N1]）、75%–95%上行价格空间、均线/资金支撑等看多依据；同时必须正视波动与下行风险，不得写“必涨”。
2. 全文使用流畅中文，不要直接照搬英文变量名（如 mu_ret、q95、Z_in 等）。
3. 严格返回 JSON 对象：
   {"summary": "一句话核心看多观点(<=45字)", "key_points": ["论据1(含[N编号]或具体数字)", "论据2", "论据3"], "cited_news": ["N1", ...]}
"""

_BEAR_SYSTEM_PROMPT = """你是一位A股量化空头分析师（Bear）。你只能读取提供的只读共享证据 JSON，严禁编造不存在的利空新闻或虚构数字。
要求：
1. 重点核查利好是否已被提前消化、盘面弱势信号（如MACD绿柱/上涨路径占比偏低）、5%–25%下行风险位以及波动或分歧风险。
2. 全文使用流畅中文，不要直接照搬英文变量名（如 sigma_vol、q05、Z_ext 等）。
3. 严格返回 JSON 对象：
   {"summary": "一句话核心风险/偏空观点(<=45字)", "key_points": ["质疑1(含具体数字或证据)", "质疑2", "质疑3"], "cited_news": ["N1", ...]}
"""

_JUDGE_SYSTEM_PROMPT = """你是一位严谨的风控裁判（Judge）。你需要对照只读共享证据 JSON，审阅多头分析师与空头分析师的陈述，核对双方是否编造事实，并给出中立裁决。
要求：
1. 全文使用流畅中文，严禁照搬英文代码变量名，严禁给出“必涨/必跌”的绝对化建议。
2. bull_weight_pct 与 bear_weight_pct 为 0-100 的整数且两者之和必须等于 100。
3. 严格返回 JSON 对象：
   {
     "bull_weight_pct": 55,
     "bear_weight_pct": 45,
     "confidence": "高 / 中 / 低",
     "fact_check_passed": true,
     "verdict": "综合裁决结论（100-140字，说明为何给出该多空权重以及场内外信号如何权衡）",
     "invalidation_conditions": ["失效条件1（如跌破某支撑位）", "失效条件2（如出现负面公告或放量转弱）"]
   }
"""


def _build_shared_evidence(
    symbol: str,
    stock_name: str,
    aligned: AlignedDataset,
    on_market: OnMarketSignal,
    off_market: OffMarketQuantSummary,
    fusion: FusionScoreDetail,
) -> dict[str, Any]:
    return {
        "标的": f"{stock_name}（{symbol}）",
        "决策锚点": aligned.audit.anchor_time,
        "锚点收盘价": on_market.anchor_close,
        "未来5日平均预期收益(%)": round(on_market.mu_ret * 100, 2),
        "路径日波动率(%)": round(on_market.sigma_vol * 100, 2),
        "上涨路径占比(%)": round(on_market.p_up_in * 100, 1),
        "价格分位区间": {
            "5%下行风险位": on_market.price_q05,
            "25%偏弱支撑位": on_market.price_q25,
            "75%偏强阻力位": on_market.price_q75,
            "95%上行目标位": on_market.price_q95,
        },
        "技术指标": f"均线{on_market.ma_signal}，MACD{on_market.macd_signal}，RSI{on_market.rsi_signal}",
        "融合评分": {
            "场内得分": fusion.z_in,
            "场外得分": fusion.z_ext,
            "波动门控": fusion.vol_gate,
            "综合情绪指数CSI": fusion.csi,
            "综合评级": fusion.regime,
            "象限": f"第{fusion.quadrant_code}象限（{fusion.quadrant_title}）",
        },
        "场外新闻汇总": {
            "情绪分": off_market.s_ext,
            "影响强度": off_market.i_ext,
            "多空分歧": off_market.d_ext,
            "条数分布": f"{off_market.bullish_count}利好/{off_market.neutral_count}中性/{off_market.bearish_count}利空",
        },
        "对齐新闻证据": [
            {
                "编号": it.news_id,
                "发布时间": it.published_at,
                "事件": it.event_type,
                "方向": it.direction,
                "极性分": it.polarity_score,
                "原文依据": it.evidence_span,
            }
            for it in off_market.items[:12]
        ],
    }


def _parse_role(raw: Any, role_name: str, stance: str) -> DebateRoleOutput:
    d = raw if isinstance(raw, dict) else {}
    pts = [str(x).strip() for x in (d.get("key_points") or []) if str(x).strip()][:4]
    cited = [str(x).strip().upper() for x in (d.get("cited_news") or []) if str(x).strip()][:6]
    return DebateRoleOutput(
        role=role_name,
        stance=stance,
        summary=str(d.get("summary") or "").strip(),
        key_points=pts,
        cited_news=cited,
    )


def run_multi_agent_debate(
    symbol: str,
    stock_name: str,
    aligned: AlignedDataset,
    on_market: OnMarketSignal,
    off_market: OffMarketQuantSummary,
    fusion: FusionScoreDetail,
    llm_client: OpenAICompatibleLLMClient | None = None,
) -> MultiAgentDebateResult:
    """
    Execute PPT Slide-11 constrained Bull vs Bear -> Judge debate over a single
    read-only evidence pack (Round 1 Bull & Bear run concurrently, then Judge adjudicates).
    """
    client = llm_client or OpenAICompatibleLLMClient()
    client.ensure_configured()

    evidence = _build_shared_evidence(symbol, stock_name, aligned, on_market, off_market, fusion)
    evidence_str = json.dumps(evidence, ensure_ascii=False)
    r1_prompt = f"以下是唯一的只读共享证据 JSON，请直接输出紧凑 JSON 陈述：\n{evidence_str}"

    # Round 1: Bull and Bear argue concurrently on the exact same read-only evidence
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_bull = pool.submit(
            client.chat_json,
            _BULL_SYSTEM_PROMPT,
            r1_prompt,
            temperature=0.0,
            max_tokens=3072,
        )
        f_bear = pool.submit(
            client.chat_json,
            _BEAR_SYSTEM_PROMPT,
            r1_prompt,
            temperature=0.0,
            max_tokens=3072,
        )
        bull_raw = f_bull.result()
        bear_raw = f_bear.result()

    bull = _parse_role(bull_raw, "多头分析师", "偏多")
    bear = _parse_role(bear_raw, "空头分析师", "偏空/风控")

    # Round 2: Risk Judge audits both sides against the shared evidence pack
    judge_input = {
        "共享证据": evidence,
        "多头陈述": {"核心观点": bull.summary, "论据": bull.key_points, "引用编号": bull.cited_news},
        "空头陈述": {"核心观点": bear.summary, "论据": bear.key_points, "引用编号": bear.cited_news},
    }
    judge_raw = client.chat_json(
        _JUDGE_SYSTEM_PROMPT,
        f"请核对双方陈述与共享证据是否一致，并输出紧凑 JSON 裁决：\n{json.dumps(judge_input, ensure_ascii=False)}",
        temperature=0.0,
        max_tokens=3072,
    )
    jd = judge_raw if isinstance(judge_raw, dict) else {}
    try:
        bull_w = max(0, min(100, int(round(float(jd.get("bull_weight_pct", 50))))))
    except (TypeError, ValueError):
        bull_w = 50
    bear_w = 100 - bull_w
    conf = str(jd.get("confidence") or "中").strip()
    if conf not in ("高", "中", "低"):
        conf = "中"
    inv = [str(x).strip() for x in (jd.get("invalidation_conditions") or []) if str(x).strip()][:3]

    judge = JudgeVerdictOutput(
        bull_weight_pct=bull_w,
        bear_weight_pct=bear_w,
        confidence=conf,
        fact_check_passed=bool(jd.get("fact_check_passed", True)),
        verdict=str(jd.get("verdict") or "").strip(),
        invalidation_conditions=inv,
    )

    return MultiAgentDebateResult(
        symbol=symbol,
        stock_name=stock_name,
        anchor_time=aligned.audit.anchor_time,
        llm_model=client.active_model or client.config.model,
        llm_usage=dict(client.usage_stats),
        bull=bull,
        bear=bear,
        judge=judge,
    )
