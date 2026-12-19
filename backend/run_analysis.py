#!/usr/bin/env python3
"""
Step 4 One-Click CLI Entrypoint:
Align Step-2 off-market news & Step-3 real A-share OHLCV strictly <= T_anchor,
run LLM text quantification & decision-level fusion, and export:
  - outputs/<symbol>_analysis.md
  - outputs/<symbol>_metrics.json

Usage:
  python run_analysis.py --code SH600519 --anchor "2026-12-11 15:00" --lookback 10
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from app.adapters.mock_adapter import MockDataAdapter
from app.adapters.real_adapter import RealDataAdapter
from app.fusion import build_aligned_dataset, run_fusion_pipeline
from app.intel.adapter import normalize_ashare_query
from app.intel.db import DEFAULT_DB_PATH, IntelRepository
from app.intel.pipeline import run_ingest_with_report
from app.normalizer import normalize_symbol


def main() -> int:
    parser = argparse.ArgumentParser(description="Step 4: 场内外时空对齐与决策级跨模态融合分析")
    parser.add_argument("--code", default="SH600519", help="股票代码，如 SH600519 / 600519 / 300750")
    parser.add_argument("--anchor", default="", help="决策锚点（YYYY-MM-DD HH:MM），留空默认最新收盘日15:00")
    parser.add_argument("--lookback", type=int, default=10, help="新闻回看天数（默认10天）")
    parser.add_argument("--max-news", type=int, default=50, help="最多纳入量化分析的新闻条数（默认50，覆盖窗口内全部对齐新闻）")
    parser.add_argument("--fetch-news", action="store_true", help="分析前先主动抓取最新新闻与公告")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "outputs",
        help="输出目录（保存 analysis.md 与 metrics.json）",
    )
    args = parser.parse_args()

    norm = normalize_symbol(args.code)
    code6 = normalize_ashare_query(norm.symbol)
    adapter = RealDataAdapter(MockDataAdapter())

    quote, _, _ = adapter.get_quote(norm)
    history, hist_source, hist_fallback = adapter.get_history(norm, "1Y")
    if hist_fallback or str(hist_source).startswith("mock"):
        raise SystemExit("[ERROR] 真实历史行情源不可达，已阻止模拟行情进入正式分析。")
    moneyflow, _, _ = adapter.get_money_flow(norm, days=15)

    repo = IntelRepository(db_path=DEFAULT_DB_PATH)
    news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)
    if args.fetch_news or not news_rows:
        try:
            run_ingest_with_report(query=code6, source="all", limit=15, db_path=DEFAULT_DB_PATH)
            news_rows = repo.list_items(query=code6, source="all", sort="time", limit=150)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 场外资讯实时抓取失败，继续使用库内已有记录: {exc}", file=sys.stderr)

    latest_fetched = max(
        (str(r.get("fetched_at") or "") for r in news_rows if r.get("fetched_at")),
        default="",
    )

    aligned = build_aligned_dataset(
        symbol=norm.symbol,
        raw_bars=history.points,
        raw_news_rows=news_rows,
        raw_moneyflow_days=moneyflow.days if moneyflow.supported else (),
        anchor_time=args.anchor or None,
        lookback_days=args.lookback,
        max_news=args.max_news,
    )

    result = run_fusion_pipeline(
        symbol=norm.symbol,
        stock_name=quote.name,
        aligned=aligned,
        market_data_source=str(hist_source),
        latest_news_fetched_at=latest_fetched,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    md_path = args.out_dir / f"{norm.symbol}_analysis.md"
    json_path = args.out_dir / f"{norm.symbol}_metrics.json"

    md_path.write_text(result.markdown_report, encoding="utf-8")
    metrics_payload = {
        "symbol": result.symbol,
        "stock_name": result.stock_name,
        "generated_at": result.generated_at,
        "llm_model": result.llm_model,
        "llm_host": result.llm_host,
        "llm_usage": result.llm_usage,
        "audit": result.audit,
        "on_market": asdict(result.on_market),
        "off_market": asdict(result.off_market),
        "fusion": asdict(result.fusion),
        "event_graph": asdict(result.event_graph) if result.event_graph else None,
        "report_sections": result.report_sections,
    }
    json_path.write_text(json.dumps(metrics_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"标的: {result.stock_name} ({result.symbol}) | 锚点: {result.audit['anchor_time']} | 模型: {result.llm_model}")
    print(
        f"时间对齐硬断言: PASS | 纳入新闻 {result.audit['aligned_news_count']} 条 | "
        f"拦截未来新闻 {result.audit['excluded_future_news_count']} 条 | "
        f"拦截未来K线 {result.audit['excluded_future_bars_count']} 根"
    )
    print(
        f"融合结果: P_fusion = {result.fusion.p_fusion * 100:.2f}% | "
        f"CSI = {result.fusion.csi:.1f}/100 ({result.fusion.regime}) | "
        f"象限 {result.fusion.quadrant_code} ({result.fusion.quadrant_title})"
    )
    print(f"Markdown 报告已保存: {md_path}")
    print(f"可审计指标 JSON 已保存: {json_path}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
