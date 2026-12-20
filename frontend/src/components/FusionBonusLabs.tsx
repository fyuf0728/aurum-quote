import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchFusionAblation,
  fetchFusionEventGraph,
  runFusionDebate,
} from "../services/api";
import type {
  EventGraphData,
  FusionAblationResult,
  FusionDebateResult,
} from "../types/stock";
import { AblationGroupedBarChart } from "./FusionCharts";

interface FusionBonusLabsProps {
  symbol: string;
  stockName: string;
  anchorTime: string | null;
  lookbackDays: number;
  eventGraph?: EventGraphData | null;
  cnColorMode: boolean;
  onDebateChange?: (debate: FusionDebateResult | null) => void;
  onAblationChange?: (ablation: FusionAblationResult | null) => void;
}

type BonusTab = "graph" | "debate" | "ablation";

function truncateText(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text;
  return `${text.slice(0, maxLen - 1)}…`;
}

/** Highlight inline [N1] / N12 evidence citations inside debate chat bubbles */
function renderHighlightedText(text: string) {
  const parts = text.split(/(\[?N\d+\]?)/g);
  return parts.map((part, i) => {
    if (/^\[?N\d+\]?$/.test(part)) {
      const label = part.startsWith("[") ? part : `[${part}]`;
      return (
        <span key={i} className="debate-inline-cite mono">
          {label}
        </span>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

export function FusionBonusLabs({
  symbol,
  stockName,
  anchorTime,
  lookbackDays,
  eventGraph,
  cnColorMode,
  onDebateChange,
  onAblationChange,
}: FusionBonusLabsProps) {
  const [activeTab, setActiveTab] = useState<BonusTab>("graph");
  const [selectedEdgeIdx, setSelectedEdgeIdx] = useState<number>(0);
  const [previewGraph, setPreviewGraph] = useState<EventGraphData | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);

  // Debate state
  const [debate, setDebate] = useState<FusionDebateResult | null>(null);
  const [debateLoading, setDebateLoading] = useState(false);
  const [debateElapsed, setDebateElapsed] = useState(0);
  const [debateError, setDebateError] = useState<string | null>(null);
  const debateAbortRef = useRef<AbortController | null>(null);

  // Ablation state
  const [horizonDays, setHorizonDays] = useState<number>(3);
  const [ablation, setAblation] = useState<FusionAblationResult | null>(null);
  const [ablationLoading, setAblationLoading] = useState(false);
  const [ablationError, setAblationError] = useState<string | null>(null);
  const ablationAbortRef = useRef<AbortController | null>(null);

  const upColor = cnColorMode ? "var(--au-red)" : "var(--au-green)";
  const downColor = cnColorMode ? "var(--au-green)" : "var(--au-red)";

  const dirColor = (dir: "BULLISH" | "NEUTRAL" | "BEARISH") => {
    if (dir === "BULLISH") return upColor;
    if (dir === "BEARISH") return downColor;
    return "var(--au-gold)";
  };

  useEffect(() => {
    onDebateChange?.(debate);
  }, [debate, onDebateChange]);

  useEffect(() => {
    onAblationChange?.(ablation);
  }, [ablation, onAblationChange]);

  // Reset per-stock state when symbol or anchor changes
  useEffect(() => {
    debateAbortRef.current?.abort();
    ablationAbortRef.current?.abort();
    setDebate(null);
    setDebateError(null);
    setDebateLoading(false);
    setAblation(null);
    setAblationError(null);
    setAblationLoading(false);
    setSelectedEdgeIdx(0);
    setPreviewGraph(null);
  }, [symbol, anchorTime, lookbackDays]);

  // Immediately fetch fast event-graph preview (<0.2s) if full LLM eventGraph hasn't arrived yet
  useEffect(() => {
    if (eventGraph) return;
    const ctrl = new AbortController();
    setGraphLoading(true);
    fetchFusionEventGraph(symbol, anchorTime, lookbackDays, ctrl.signal)
      .then((g) => {
        if (!ctrl.signal.aborted) setPreviewGraph(g);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!ctrl.signal.aborted) setGraphLoading(false);
      });
    return () => ctrl.abort();
  }, [symbol, anchorTime, lookbackDays, eventGraph]);

  useEffect(() => {
    if (!debateLoading) {
      setDebateElapsed(0);
      return;
    }
    const timer = window.setInterval(() => setDebateElapsed((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [debateLoading]);

  const loadAblation = useCallback(
    async (targetSymbol: string, horizon: number) => {
      ablationAbortRef.current?.abort();
      const ctrl = new AbortController();
      ablationAbortRef.current = ctrl;
      setAblationLoading(true);
      setAblationError(null);
      try {
        const res = await fetchFusionAblation(targetSymbol, horizon, 7, ctrl.signal);
        if (!ctrl.signal.aborted) setAblation(res);
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setAblationError(err instanceof Error ? err.message : "滚动消融实验运行失败");
        }
      } finally {
        if (!ctrl.signal.aborted) setAblationLoading(false);
      }
    },
    []
  );

  // Auto-load rolling ablation when user clicks the ablation tab (fast <0.3s)
  useEffect(() => {
    if (activeTab === "ablation" && !ablation && !ablationLoading && !ablationError) {
      loadAblation(symbol, horizonDays);
    }
  }, [activeTab, ablation, ablationLoading, ablationError, symbol, horizonDays, loadAblation]);

  const handleRunDebate = async (forceRefresh = false) => {
    debateAbortRef.current?.abort();
    const ctrl = new AbortController();
    debateAbortRef.current = ctrl;
    setDebateLoading(true);
    setDebateError(null);
    try {
      const res = await runFusionDebate(
        {
          symbol,
          anchor_time: anchorTime,
          lookback_days: lookbackDays,
          max_news: 50,
          force_refresh: forceRefresh,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) setDebate(res);
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setDebateError(err instanceof Error ? err.message : "多空 AI 辩论请求失败");
      }
    } finally {
      if (!ctrl.signal.aborted) setDebateLoading(false);
    }
  };

  // SVG Layout geometry for Event-Anomaly Graph (uses full LLM graph once ready, instant preview otherwise)
  const resolvedGraph = eventGraph ?? previewGraph;
  const isLlmCalibratedGraph = Boolean(eventGraph);
  const allNewsNodes = resolvedGraph?.news_nodes ?? [];
  const newsNodes = allNewsNodes.slice(0, 6);
  const visibleNewsIds = new Set(newsNodes.map((n) => n.id));
  const anomalyNodes = resolvedGraph?.anomaly_nodes ?? [];
  const edges = (resolvedGraph?.edges ?? []).filter((e) => visibleNewsIds.has(e.source_id));
  const safeSelectedIdx = selectedEdgeIdx < edges.length ? selectedEdgeIdx : 0;
  const activeEdge = edges[safeSelectedIdx] ?? null;

  const topHeaderY = 20;
  const topPad = 48;
  const nodeH = 42;
  const rowHeight = 52;
  const maxRows = Math.max(newsNodes.length, anomalyNodes.length, 1);
  const svgHeight = Math.max(210, topPad + maxRows * rowHeight + 14);
  const svgWidth = 940;
  const leftX = 14;
  const leftW = 304;
  const rightX = 622;
  const rightW = 304;

  const nodeCenterY = (idx: number, count: number) => {
    const usable = svgHeight - topPad - 18 - nodeH;
    if (count <= 1) return topPad + nodeH / 2 + usable / 2;
    const step = Math.min(rowHeight, usable / (count - 1));
    const totalSpan = step * (count - 1);
    const startY = topPad + nodeH / 2 + (usable - totalSpan) / 2;
    return startY + idx * step;
  };

  const newsPos = new Map<string, { x: number; y: number }>();
  newsNodes.forEach((n, i) =>
    newsPos.set(n.id, { x: leftX + leftW, y: nodeCenterY(i, newsNodes.length) })
  );

  const anomalyPos = new Map<string, { x: number; y: number }>();
  anomalyNodes.forEach((a, i) =>
    anomalyPos.set(a.id, { x: rightX, y: nodeCenterY(i, anomalyNodes.length) })
  );

  // Ablation best-metric highlights
  const bestAcc = ablation ? Math.max(...ablation.groups.map((g) => g.accuracy_pct)) : 0;
  const bestAuc = ablation ? Math.max(...ablation.groups.map((g) => g.auc)) : 0;
  const bestIc = ablation ? Math.max(...ablation.groups.map((g) => g.rank_ic)) : -9;
  const bestBrier = ablation ? Math.min(...ablation.groups.map((g) => g.brier_score)) : 9;
  const maxAbsWeight = ablation
    ? Math.max(...ablation.top_features.map((f) => Math.abs(f.weight)), 0.05)
    : 1;

  return (
    <div className="bonus-labs-box">
      <div className="bonus-tab-bar" role="tablist" aria-label="进阶跨模态拓展实验室">
        <div className="bonus-tab-list">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "graph"}
            className={`bonus-tab-btn ${activeTab === "graph" ? "active" : ""}`}
            onClick={() => setActiveTab("graph")}
          >
            新闻→异动关联图谱
            <span className="bonus-tab-badge mono">{edges.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "debate"}
            className={`bonus-tab-btn ${activeTab === "debate" ? "active" : ""}`}
            onClick={() => setActiveTab("debate")}
          >
            多空 AI 辩论
            <span className="bonus-tab-badge mono">
              {debate ? `${debate.judge.bull_weight_pct}:${debate.judge.bear_weight_pct}` : "3角色"}
            </span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "ablation"}
            className={`bonus-tab-btn ${activeTab === "ablation" ? "active" : ""}`}
            onClick={() => setActiveTab("ablation")}
          >
            滚动验证与消融对照
            <span className="bonus-tab-badge mono">3-Fold</span>
          </button>
        </div>
        <span className="bonus-tab-hint mono">进阶扩展 · 均满足零未来泄漏约束</span>
      </div>

      {/* TAB 1: EVENT -> ANOMALY CONDUCTION GRAPH */}
      {activeTab === "graph" && (
        <div className="bonus-tab-panel">
          {graphLoading && edges.length === 0 ? (
            <div className="bonus-empty">正在构建严格时序的新闻→盘面异动传导图谱…</div>
          ) : edges.length === 0 ? (
            <div className="bonus-empty">
              当前回看窗口内未检测到满足「新闻发布时间 ≤ 盘面异动收盘时间（96h内）」的传导连线（对齐新闻 {newsNodes.length} 条，盘面节点 {anomalyNodes.length} 个）。
            </div>
          ) : (
            <>
              <div className="graph-meta-row mono">
                <span className="fusion-audit-pass">
                  {isLlmCalibratedGraph
                    ? "✓ 真实行情 × 大模型量化校准"
                    : "⚡ 真实行情与新闻快速预演（主研判完成后自动校准）"}
                </span>
                <span className="f-sub">
                  展示权重最高前 {newsNodes.length} 条对齐新闻 → {anomalyNodes.length} 个盘面节点（共{" "}
                  {edges.length} 条时序连线）
                </span>
              </div>

              <div className="graph-svg-wrap">
                <svg
                  className="graph-svg"
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  role="img"
                  aria-label="场外新闻事件到盘面异动传导关系图"
                >
                  <defs>
                    <marker
                      id="arrow-up"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill={upColor} />
                    </marker>
                    <marker
                      id="arrow-down"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill={downColor} />
                    </marker>
                    <marker
                      id="arrow-gold"
                      viewBox="0 0 10 10"
                      refX="8"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#C9A86A" />
                    </marker>
                  </defs>

                  {/* Column Headers (cleanly above topPad = 48, zero overlap) */}
                  <text x={leftX} y={topHeaderY} className="graph-col-title">
                    场外新闻事件（pub_time ≤ 异动收盘）
                  </text>
                  <text x={svgWidth / 2} y={topHeaderY} textAnchor="middle" className="graph-col-title">
                    时序滞后与传导路径（悬停/点击查看明细）
                  </text>
                  <text x={rightX} y={topHeaderY} className="graph-col-title">
                    场内盘面异动 / 承接 K 线
                  </text>
                  <line
                    x1={leftX}
                    y1={30}
                    x2={rightX + rightW}
                    y2={30}
                    stroke="rgba(255,255,255,0.06)"
                    strokeWidth="1"
                  />

                  {/* Directed Bezier Edges */}
                  {edges.map((edge, idx) => {
                    const p1 = newsPos.get(edge.source_id);
                    const p2 = anomalyPos.get(edge.target_id);
                    if (!p1 || !p2) return null;
                    const isSelected = idx === safeSelectedIdx;
                    const cx1 = p1.x + 115;
                    const cx2 = p2.x - 115;
                    const d = `M ${p1.x} ${p1.y} C ${cx1} ${p1.y}, ${cx2} ${p2.y}, ${p2.x - 5} ${p2.y}`;
                    const strokeColor = dirColor(edge.direction);
                    const marker =
                      edge.direction === "BULLISH"
                        ? "url(#arrow-up)"
                        : edge.direction === "BEARISH"
                          ? "url(#arrow-down)"
                          : "url(#arrow-gold)";

                    // Place lag badge along the cubic bezier at t=0.32..0.44 staggered to avoid vertical collision
                    const t = 0.34 + (idx % 2) * 0.14;
                    const u = 1 - t;
                    const lx =
                      u * u * u * p1.x +
                      3 * u * u * t * cx1 +
                      3 * u * t * t * cx2 +
                      t * t * t * (p2.x - 5);
                    const ly =
                      u * u * u * p1.y +
                      3 * u * u * t * p1.y +
                      3 * u * t * t * p2.y +
                      t * t * t * p2.y;

                    return (
                      <g
                        key={`${edge.source_id}-${edge.target_id}`}
                        className="graph-edge-group"
                        onClick={() => setSelectedEdgeIdx(idx)}
                        onMouseEnter={() => setSelectedEdgeIdx(idx)}
                      >
                        <path
                          d={d}
                          fill="none"
                          stroke={strokeColor}
                          strokeWidth={isSelected ? 2.4 : 1.15}
                          strokeOpacity={isSelected ? 0.96 : 0.32}
                          markerEnd={marker}
                        />
                        <rect
                          x={lx - 24}
                          y={ly - 9}
                          width={48}
                          height={18}
                          rx={3}
                          fill={isSelected ? "#1B1E24" : "#101319"}
                          stroke={isSelected ? strokeColor : "rgba(255,255,255,0.14)"}
                          strokeWidth={1}
                        />
                        <text
                          x={lx}
                          y={ly + 3.5}
                          textAnchor="middle"
                          className="graph-edge-lag"
                          fill={isSelected ? strokeColor : "#9AA3B2"}
                        >
                          +{edge.lag_hours.toFixed(0)}h
                        </text>
                      </g>
                    );
                  })}

                  {/* Left Column: News Nodes */}
                  {newsNodes.map((node) => {
                    const pos = newsPos.get(node.id);
                    if (!pos) return null;
                    const highlighted = activeEdge?.source_id === node.id;
                    const c = dirColor(node.direction);
                    return (
                      <g key={node.id} transform={`translate(${leftX}, ${pos.y - nodeH / 2})`}>
                        <rect
                          width={leftW}
                          height={nodeH}
                          rx={3}
                          fill={highlighted ? "rgba(201,168,106,0.09)" : "#12151B"}
                          stroke={highlighted ? c : "rgba(255,255,255,0.12)"}
                          strokeWidth={highlighted ? 1.4 : 1}
                        />
                        <circle cx={13} cy={14} r={3.2} fill={c} />
                        <text x={22} y={17} className="graph-node-id" fill={c}>
                          {node.id} · {node.event_type}
                        </text>
                        <text x={leftW - 10} y={17} textAnchor="end" className="graph-node-time">
                          {node.published_at.slice(5)}
                        </text>
                        <text x={13} y={33} className="graph-node-title">
                          {truncateText(node.title, 23)}
                        </text>
                      </g>
                    );
                  })}

                  {/* Right Column: Anomaly Nodes */}
                  {anomalyNodes.map((node) => {
                    const pos = anomalyPos.get(node.id);
                    if (!pos) return null;
                    const highlighted = activeEdge?.target_id === node.id;
                    const c = node.pct_change >= 0 ? upColor : downColor;
                    return (
                      <g key={node.id} transform={`translate(${rightX}, ${pos.y - nodeH / 2})`}>
                        <rect
                          width={rightW}
                          height={nodeH}
                          rx={3}
                          fill={highlighted ? "rgba(201,168,106,0.09)" : "#12151B"}
                          stroke={highlighted ? c : "rgba(255,255,255,0.12)"}
                          strokeWidth={highlighted ? 1.4 : 1}
                        />
                        <text x={12} y={17} className="graph-node-id" fill={c}>
                          {node.id} · {node.anomaly_type}
                        </text>
                        <text x={rightW - 10} y={17} textAnchor="end" className="graph-node-time">
                          {node.date}
                        </text>
                        <text x={12} y={33} className="graph-node-title">
                          {truncateText(node.detail, 26)}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>

              {activeEdge && (
                <div className="graph-edge-caption">
                  <div className="graph-caption-head mono">
                    <span style={{ color: "var(--au-gold)" }}>{activeEdge.source_id}</span>
                    <span>→</span>
                    <span style={{ color: dirColor(activeEdge.direction) }}>
                      {activeEdge.target_id}
                    </span>
                    <span className="graph-caption-sep">·</span>
                    <span>时滞 +{activeEdge.lag_hours.toFixed(1)} 小时</span>
                    <span className="graph-caption-sep">·</span>
                    <span>传导机制：{activeEdge.mechanism}</span>
                  </div>
                  <div className="graph-caption-span">
                    原文依据：{activeEdge.evidence_span}
                  </div>
                </div>
              )}

              <p className="bonus-footnote">{resolvedGraph?.disclaimer}</p>
            </>
          )}
        </div>
      )}

      {/* TAB 2: MULTI-AGENT BULL / BEAR / JUDGE DEBATE */}
      {activeTab === "debate" && (
        <div className="bonus-tab-panel">
          {!debate && !debateLoading && (
            <div className="debate-cta-box">
              <div>
                <h4>多角色对抗辩论（多头 Bull vs 空头 Bear → 风控裁判 Judge）</h4>
                <p>
                  基于上方同一份只读对齐证据，先并行生成多头与空头两方陈述，再由风控裁判核对事实并输出多空权重配比与失效条件（复用已量化新闻，直接调用大模型约需 15–30 秒）。
                </p>
              </div>
              <button
                type="button"
                className="search-submit"
                onClick={() => handleRunDebate(false)}
              >
                发起 {stockName} 多空辩论
              </button>
            </div>
          )}

          {debateError && (
            <div className="status-banner error" role="alert" style={{ marginBottom: 12 }}>
              <span>多空辩论失败：{debateError}</span>
              <button
                type="button"
                className="banner-btn"
                onClick={() => handleRunDebate(false)}
              >
                重试
              </button>
            </div>
          )}

          {debateLoading && (
            <div className="fusion-loading-card" role="status">
              <div className="fusion-loading-row">
                <span className="live-dot loading" />
                <strong>
                  多头分析师与空头分析师正在并行辩论，随后由风控裁判裁决（已耗时 {debateElapsed}s）…
                </strong>
              </div>
              <p className="fusion-loading-sub">
                三角色共享同一只读对齐证据包，禁止引入锚点后信息；裁决完成后缓存 30 分钟。
              </p>
            </div>
          )}

          {debate && !debateLoading && (
            <div className="debate-arena">
              {/* Arena Top Scoreboard: Bull vs Bear Tug-of-War + Meta */}
              <div className="debate-scoreboard">
                <div className="debate-sb-top">
                  <div className="debate-judge-badges mono">
                    <span className="fusion-audit-pass">
                      {debate.judge.fact_check_passed ? "✓ 裁判事实核查通过" : "⚠ 需复核"}
                    </span>
                    <span>置信度：{debate.judge.confidence}</span>
                    {debate.llm_usage && debate.llm_usage.calls > 0 && (
                      <span className="fusion-meta-usage">
                        {debate.llm_model}
                        {debate.cached ? " · 缓存" : ""} ·{" "}
                        {debate.llm_usage.total_tokens.toLocaleString()} tokens ·{" "}
                        {(debate.llm_usage.elapsed_ms / 1000).toFixed(1)}s
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    className="refresh-btn"
                    onClick={() => handleRunDebate(true)}
                  >
                    重新辩论
                  </button>
                </div>

                <div className="debate-vs-strip">
                  <div className="debate-vs-side left">
                    <span className="debate-avatar bull" style={{ borderColor: upColor, color: upColor }}>
                      多
                    </span>
                    <div>
                      <strong style={{ color: upColor }}>{debate.bull.role}</strong>
                      <span className="mono debate-vs-pct" style={{ color: upColor }}>
                        {debate.judge.bull_weight_pct}%
                      </span>
                    </div>
                  </div>

                  <div className="debate-vs-bar">
                    <div className="debate-weight-track">
                      <div
                        className="debate-weight-bull"
                        style={{
                          width: `${debate.judge.bull_weight_pct}%`,
                          background: upColor,
                        }}
                      />
                      <div
                        className="debate-weight-bear"
                        style={{
                          width: `${debate.judge.bear_weight_pct}%`,
                          background: downColor,
                        }}
                      />
                    </div>
                    <span className="debate-vs-caption mono">VS · 裁判综合采信权重比</span>
                  </div>

                  <div className="debate-vs-side right">
                    <div style={{ textAlign: "right" }}>
                      <strong style={{ color: downColor }}>{debate.bear.role}</strong>
                      <span className="mono debate-vs-pct" style={{ color: downColor }}>
                        {debate.judge.bear_weight_pct}%
                      </span>
                    </div>
                    <span className="debate-avatar bear" style={{ borderColor: downColor, color: downColor }}>
                      空
                    </span>
                  </div>
                </div>
              </div>

              {/* Conversational Courtroom Dialogue Stream */}
              <div className="debate-chat-stream">
                <div className="debate-round-divider mono">
                  <span>ROUND 1 · 双方立论交锋（共享同一只读对齐证据）</span>
                </div>

                {/* Bull Chat Bubble (Left) */}
                <div className="debate-msg left">
                  <div className="debate-avatar bull" style={{ borderColor: upColor, color: upColor }}>
                    多
                  </div>
                  <div className="debate-bubble bull" style={{ borderLeftColor: upColor }}>
                    <div className="debate-bubble-head">
                      <strong style={{ color: upColor }}>{debate.bull.role}</strong>
                      <span className="debate-stance-tag mono" style={{ color: upColor }}>
                        看多立论
                      </span>
                    </div>
                    <div className="debate-bubble-quote">“{debate.bull.summary}”</div>
                    <div className="debate-bubble-points">
                      {debate.bull.key_points.map((pt, idx) => (
                        <div key={idx} className="debate-point-item">
                          <span className="debate-pt-num mono" style={{ color: upColor }}>
                            0{idx + 1}
                          </span>
                          <span>{renderHighlightedText(pt)}</span>
                        </div>
                      ))}
                    </div>
                    {debate.bull.cited_news.length > 0 && (
                      <div className="debate-cited mono">
                        引用证据：
                        {debate.bull.cited_news.map((id) => (
                          <span key={id} className="debate-cite-tag">
                            {id}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Bear Chat Bubble (Right) */}
                <div className="debate-msg right">
                  <div className="debate-bubble bear" style={{ borderRightColor: downColor }}>
                    <div className="debate-bubble-head">
                      <span className="debate-stance-tag mono" style={{ color: downColor }}>
                        风控反驳
                      </span>
                      <strong style={{ color: downColor }}>{debate.bear.role}</strong>
                    </div>
                    <div className="debate-bubble-quote">“{debate.bear.summary}”</div>
                    <div className="debate-bubble-points">
                      {debate.bear.key_points.map((pt, idx) => (
                        <div key={idx} className="debate-point-item">
                          <span className="debate-pt-num mono" style={{ color: downColor }}>
                            0{idx + 1}
                          </span>
                          <span>{renderHighlightedText(pt)}</span>
                        </div>
                      ))}
                    </div>
                    {debate.bear.cited_news.length > 0 && (
                      <div className="debate-cited mono" style={{ justifyContent: "flex-end" }}>
                        核查证据：
                        {debate.bear.cited_news.map((id) => (
                          <span key={id} className="debate-cite-tag">
                            {id}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="debate-avatar bear" style={{ borderColor: downColor, color: downColor }}>
                    空
                  </div>
                </div>

                {/* Round 2: Centered Judge Gavel Verdict Bubble */}
                <div className="debate-round-divider mono">
                  <span>FINAL VERDICT · 风控裁判终审定音</span>
                </div>

                <div className="debate-judge-bubble">
                  <div className="debate-judge-bubble-head">
                    <span className="debate-avatar judge">裁</span>
                    <div>
                      <strong>风控裁判（Judge）</strong>
                      <span className="f-sub mono">
                        {" "}
                        · 采信配比 多 {debate.judge.bull_weight_pct}% / 空{" "}
                        {debate.judge.bear_weight_pct}%
                      </span>
                    </div>
                  </div>
                  <p className="debate-verdict-text">
                    {renderHighlightedText(debate.judge.verdict)}
                  </p>
                  {debate.judge.invalidation_conditions.length > 0 && (
                    <div className="debate-invalid-row">
                      <span className="f-label">裁决失效条件：</span>
                      {debate.judge.invalidation_conditions.map((cond, i) => (
                        <span key={i} className="debate-invalid-pill">
                          {cond}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: CHRONOLOGICAL ROLLING ML ABLATION EXPERIMENT */}
      {activeTab === "ablation" && (
        <div className="bonus-tab-panel">
          <div className="ablation-top-bar">
            <div className="ablation-meta mono">
              {ablation ? (
                <>
                  <span className="fusion-audit-pass">✓ 严格时间滚动（禁止随机打乱）</span>
                  <span>样本 {ablation.total_samples} 个交易日</span>
                  <span>新闻覆盖 {ablation.news_covered_days} 日</span>
                  <span>预测窗口 T+{ablation.horizon_days} 日</span>
                </>
              ) : (
                <span>严格时间顺序 Expanding-Window 3折消融对照实验</span>
              )}
            </div>
            <div className="ablation-controls">
              <select
                className="intel-select"
                value={horizonDays}
                onChange={(e) => {
                  const h = Number(e.target.value);
                  setHorizonDays(h);
                  loadAblation(symbol, h);
                }}
                aria-label="预测周期"
              >
                <option value={3}>预测未来 3 日涨跌</option>
                <option value={5}>预测未来 5 日涨跌</option>
              </select>
            </div>
          </div>

          {ablationLoading && (
            <div className="bonus-empty">正在执行 3 折严格时间滚动消融实验…</div>
          )}

          {ablationError && (
            <div className="status-banner error" role="alert">
              <span>消融实验失败：{ablationError}</span>
            </div>
          )}

          {ablation && !ablationLoading && (
            <div className="ablation-content">
              {/* Visual Grouped Bar Comparison Chart */}
              <AblationGroupedBarChart groups={ablation.groups} />

              {/* 3-Row Ablation Comparison Table */}
              <div className="fusion-table-scroll">
                <table className="fusion-table ablation-table">
                  <thead>
                    <tr>
                      <th>实验对照分组</th>
                      <th>输入模态特征</th>
                      <th>特征数</th>
                      <th>方向准确率 (Acc ↑)</th>
                      <th>ROC-AUC ↑</th>
                      <th>Spearman RankIC ↑</th>
                      <th>Brier 误差 (↓)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ablation.groups.map((g) => (
                      <tr
                        key={g.name}
                        className={g.name.includes("融合") ? "ablation-fusion-row" : ""}
                      >
                        <td style={{ fontWeight: 600, color: "var(--au-ink)" }}>{g.name}</td>
                        <td className="f-sub">{g.feature_set}</td>
                        <td className="mono">{g.feature_count}</td>
                        <td
                          className="mono"
                          style={{
                            color: g.accuracy_pct === bestAcc ? "var(--au-gold)" : undefined,
                            fontWeight: g.accuracy_pct === bestAcc ? 600 : 400,
                          }}
                        >
                          {g.accuracy_pct.toFixed(1)}%
                        </td>
                        <td
                          className="mono"
                          style={{
                            color: g.auc === bestAuc ? "var(--au-gold)" : undefined,
                            fontWeight: g.auc === bestAuc ? 600 : 400,
                          }}
                        >
                          {g.auc.toFixed(3)}
                        </td>
                        <td
                          className="mono"
                          style={{
                            color: g.rank_ic === bestIc ? "var(--au-gold)" : undefined,
                            fontWeight: g.rank_ic === bestIc ? 600 : 400,
                          }}
                        >
                          {g.rank_ic >= 0 ? "+" : ""}
                          {g.rank_ic.toFixed(3)}
                        </td>
                        <td
                          className="mono"
                          style={{
                            color: g.brier_score === bestBrier ? "var(--au-gold)" : undefined,
                            fontWeight: g.brier_score === bestBrier ? 600 : 400,
                          }}
                        >
                          {g.brier_score.toFixed(4)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* 2-Column: Expanding Window Timeline + Top Feature Importance */}
              <div className="ablation-sub-grid">
                <div className="ablation-card">
                  <h4>3 折时间滚动切分轨迹（Expanding Window）</h4>
                  <div className="fold-list">
                    {ablation.folds.map((f) => {
                      const total = f.train_size + f.val_size;
                      const trainPct = Math.round((f.train_size / Math.max(1, total)) * 100);
                      const valPct = 100 - trainPct;
                      return (
                        <div key={f.fold} className="fold-item">
                          <div className="fold-head mono">
                            <span>Fold {f.fold}</span>
                            <span className="f-sub">
                              训 {f.train_start}–{f.train_end} ({f.train_size}日) → 验{" "}
                              {f.val_start}–{f.val_end} ({f.val_size}日)
                            </span>
                            <span style={{ color: "var(--au-gold)" }}>
                              融合 {f.fusion_acc_pct.toFixed(1)}%
                            </span>
                          </div>
                          <div className="fold-bar">
                            <div
                              className="fold-bar-train"
                              style={{ width: `${trainPct}%` }}
                              title={`训练集 ${f.train_size} 日`}
                            />
                            <div
                              className="fold-bar-val"
                              style={{ width: `${valPct}%` }}
                              title={`验证集 ${f.val_size} 日`}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div className="ablation-card">
                  <h4>融合模型 Top 6 特征权重（L2 逻辑回归）</h4>
                  <div className="feat-list">
                    {ablation.top_features.map((fi) => {
                      const widthPct = Math.max(
                        8,
                        Math.round((Math.abs(fi.weight) / maxAbsWeight) * 100)
                      );
                      const barColor = fi.weight >= 0 ? upColor : downColor;
                      return (
                        <div key={fi.feature} className="feat-row">
                          <div className="feat-label">
                            <span className="feat-mod-tag">{fi.modality}</span>
                            <span>{fi.feature}</span>
                          </div>
                          <div className="feat-bar-track">
                            <div
                              className="feat-bar-fill"
                              style={{ width: `${widthPct}%`, background: barColor }}
                            />
                          </div>
                          <span className="feat-val mono" style={{ color: barColor }}>
                            {fi.weight >= 0 ? "+" : ""}
                            {fi.weight.toFixed(3)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              {ablation.calibration && (
                <div className="ablation-card">
                  <div className="fusion-tile-head" style={{ marginBottom: 10 }}>
                    <h4 style={{ margin: 0 }}>
                      主公式综合分值 · 独立样本外 Platt 概率校准验证
                    </h4>
                    <span className="mono f-sub">
                      验证期 {ablation.calibration.val_period} · 样本 N=
                      {ablation.calibration.eval_samples} · T+{ablation.calibration.horizon_days}日
                    </span>
                  </div>
                  <div className="fusion-table-scroll">
                    <table className="fusion-table">
                      <thead>
                        <tr>
                          <th>概率口径</th>
                          <th>样本外准确率 (Acc ↑)</th>
                          <th>ROC-AUC ↑</th>
                          <th>Brier 误差 (↓)</th>
                          <th>期望校准误差 ECE (↓)</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td>未校准显式主公式 P_fusion</td>
                          <td className="mono">{ablation.calibration.raw_accuracy_pct.toFixed(1)}%</td>
                          <td className="mono">{ablation.calibration.raw_auc.toFixed(4)}</td>
                          <td className="mono">{ablation.calibration.raw_brier.toFixed(4)}</td>
                          <td className="mono">{ablation.calibration.raw_ece.toFixed(4)}</td>
                        </tr>
                        <tr className="ablation-fusion-row">
                          <td style={{ fontWeight: 600, color: "var(--au-gold)" }}>
                            样本外 Platt 校准概率 P_cal
                          </td>
                          <td className="mono">{ablation.calibration.cal_accuracy_pct.toFixed(1)}%</td>
                          <td className="mono">{ablation.calibration.cal_auc.toFixed(4)}</td>
                          <td
                            className="mono"
                            style={{
                              color:
                                ablation.calibration.cal_brier <= ablation.calibration.raw_brier
                                  ? "var(--au-gold)"
                                  : undefined,
                            }}
                          >
                            {ablation.calibration.cal_brier.toFixed(4)}
                          </td>
                          <td
                            className="mono"
                            style={{
                              color:
                                ablation.calibration.cal_ece <= ablation.calibration.raw_ece
                                  ? "var(--au-gold)"
                                  : undefined,
                            }}
                          >
                            {ablation.calibration.cal_ece.toFixed(4)}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p className="bonus-footnote">{ablation.calibration.note}</p>
                </div>
              )}

              <div className="ablation-conclusion">{ablation.conclusion}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
