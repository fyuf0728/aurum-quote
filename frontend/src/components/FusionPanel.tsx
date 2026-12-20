import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchFusionAblation,
  fetchFusionStatus,
  runFusionAnalysis,
} from "../services/api";
import type {
  FusionAblationResult,
  FusionAnalyzeResult,
  FusionDebateResult,
  FusionStatus,
} from "../types/stock";
import { FusionBonusLabs } from "./FusionBonusLabs";
import {
  CsiRadialGauge,
  OffMarketMiniVisual,
  OnMarketMiniVisual,
  PriceQuantileRangeChart,
  QuadrantMatrixChart,
} from "./FusionCharts";

interface FusionPanelProps {
  symbol: string;
  stockName?: string;
  cnColorMode: boolean;
}

type AnchorMode = "latest" | "custom";

function downloadBlob(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function directionLabel(dir: "BULLISH" | "NEUTRAL" | "BEARISH"): string {
  if (dir === "BULLISH") return "利好";
  if (dir === "BEARISH") return "利空";
  return "中性";
}

function defaultCalendarDate(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function FusionPanel({ symbol, stockName, cnColorMode }: FusionPanelProps) {
  const [status, setStatus] = useState<FusionStatus | null>(null);
  const [anchorMode, setAnchorMode] = useState<AnchorMode>("latest");
  const [anchorDate, setAnchorDate] = useState<string>(defaultCalendarDate);
  const [anchorClock, setAnchorClock] = useState<string>("15:00");
  const [lookbackDays, setLookbackDays] = useState(10);
  const [running, setRunning] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<FusionAnalyzeResult | null>(null);
  const [debateResult, setDebateResult] = useState<FusionDebateResult | null>(null);
  const [ablationResult, setAblationResult] = useState<FusionAblationResult | null>(null);
  const [showDetails, setShowDetails] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const executeAnalysis = useCallback(
    async (opts: {
      targetSymbol: string;
      anchorTime: string | null;
      lookback: number;
      forceRefresh: boolean;
    }) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setRunning(true);
      setErrorMsg(null);
      try {
        const data = await runFusionAnalysis(
          {
            symbol: opts.targetSymbol,
            anchor_time: opts.anchorTime,
            lookback_days: opts.lookback,
            max_news: 50,
            refresh_news: false,
            force_refresh: opts.forceRefresh,
          },
          controller.signal
        );
        if (controller.signal.aborted) return;
        setResult(data);
        setShowDetails(false);
        fetchFusionStatus()
          .then((res) => setStatus(res.payload))
          .catch(() => undefined);
      } catch (err) {
        if (controller.signal.aborted) return;
        const msg = err instanceof Error ? err.message : "融合分析请求失败";
        setErrorMsg(msg);
      } finally {
        if (!controller.signal.aborted) {
          setRunning(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchFusionStatus(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setStatus(res.payload);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!running) {
      setElapsedSec(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSec((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  // Auto-generate (or load 30-min cached report) whenever user switches stocks
  useEffect(() => {
    setResult(null);
    setErrorMsg(null);
    setShowDetails(false);
    setAnchorMode("latest");
    setLookbackDays(10);
    executeAnalysis({
      targetSymbol: symbol,
      anchorTime: null,
      lookback: 10,
      forceRefresh: false,
    });
    return () => {
      abortRef.current?.abort();
    };
  }, [symbol, executeAnalysis]);

  const handleManualRun = () => {
    const chosenAnchor =
      anchorMode === "custom" && anchorDate ? `${anchorDate} ${anchorClock}` : null;
    // Force refresh if re-running with default latest anchor; custom settings check cache first
    const isSameDefault = anchorMode === "latest" && lookbackDays === 10 && result !== null;
    executeAnalysis({
      targetSymbol: symbol,
      anchorTime: chosenAnchor,
      lookback: lookbackDays,
      forceRefresh: isSameDefault,
    });
  };

  const buildFullMarkdown = (
    base: FusionAnalyzeResult,
    debate: FusionDebateResult | null,
    ablation: FusionAblationResult | null
  ): string => {
    const extra: string[] = [base.markdown_report.trimEnd()];

    // Section VI: Event -> Anomaly Conduction Graph
    if (!base.markdown_report.includes("## 六、")) {
      extra.push("", "## 六、「新闻事件 → 盘面异动」时序传导关系图谱", "");
      const eg = base.event_graph;
      if (eg && eg.edges.length > 0) {
        const newsMap = new Map(eg.news_nodes.map((n) => [n.id, n]));
        const anomMap = new Map(eg.anomaly_nodes.map((a) => [a.id, a]));
        extra.push(
          `- **图谱规模**：对齐新闻节点 ${eg.news_nodes.length} 个 → 盘面异动/承接节点 ${eg.anomaly_nodes.length} 个，共 **${eg.edges.length} 条**满足 \`pub_time <= bar_close_time\` 的时序连线。`,
          "",
          "| 新闻节点 | 发布时间 | 盘面节点 | 盘面表现 | 时滞 | 传导机制 | 强度 |",
          "| --- | --- | --- | --- | ---: | --- | ---: |"
        );
        for (const e of eg.edges) {
          const nn = newsMap.get(e.source_id);
          const an = anomMap.get(e.target_id);
          extra.push(
            `| \`${e.source_id}\` ${nn ? nn.event_type : ""} | ${nn ? nn.published_at : "—"} | \`${e.target_id}\` ${an ? `${an.date} ${an.anomaly_type}` : ""} | ${an ? `${an.close.toFixed(2)} (${an.pct_change >= 0 ? "+" : ""}${an.pct_change.toFixed(2)}%)` : "—"} | +${e.lag_hours.toFixed(1)}h | ${e.mechanism.replace(/\|/g, "/")} | ${e.strength.toFixed(2)} |`
          );
        }
        extra.push("", `> ${eg.disclaimer}`);
      } else {
        extra.push("> 当前回看窗口内未检测到满足 96 小时时滞约束的显著传导连线。");
      }
    }

    // Section VII: Multi-Agent Bull vs Bear -> Judge Debate
    extra.push("", "## 七、多角色 AI 对抗辩论（多头 Bull vs 空头 Bear → 风控裁判 Judge）", "");
    if (debate) {
      extra.push(
        `- **裁决采信权重**：多头分析师 **${debate.judge.bull_weight_pct}%** vs 空头分析师 **${debate.judge.bear_weight_pct}%** ｜ 置信度：\`${debate.judge.confidence}\` ｜ 事实核查：\`${debate.judge.fact_check_passed ? "PASS" : "需复核"}\``,
        `- **调用模型与用量**：\`${debate.llm_model}\`（共 ${debate.llm_usage?.total_tokens ?? 0} tokens）`,
        "",
        `### 1. 多头分析师（Bull）立场：${debate.bull.summary}`,
        ...debate.bull.key_points.map((p) => `- ${p}`),
        debate.bull.cited_news.length ? `- 引用新闻编号：${debate.bull.cited_news.join("、")}` : "",
        "",
        `### 2. 空头分析师（Bear）质疑：${debate.bear.summary}`,
        ...debate.bear.key_points.map((p) => `- ${p}`),
        debate.bear.cited_news.length ? `- 核查新闻编号：${debate.bear.cited_news.join("、")}` : "",
        "",
        "### 3. 风控裁判（Judge）终审裁决",
        debate.judge.verdict,
        ""
      );
      if (debate.judge.invalidation_conditions.length > 0) {
        extra.push(
          "- **裁决失效条件**：" + debate.judge.invalidation_conditions.join("；")
        );
      }
    } else {
      extra.push("> 导出前尚未在前端触发多角色 AI 辩论；点击「多空 AI 辩论」生成后再导出即可自动附带完整辩论记录。");
    }

    // Section VIII: Chronological Rolling ML Ablation + OOS Platt Calibration
    extra.push("", "## 八、严格时间顺序 3 折滚动消融与样本外 Platt 概率校准", "");
    if (ablation) {
      extra.push(
        `- **切分协议**：${ablation.split_protocol}`,
        `- **样本统计**：总样本 ${ablation.total_samples} 个交易日（新闻覆盖 ${ablation.news_covered_days} 日，预测期限 T+${ablation.horizon_days} 日）`,
        "",
        "| 实验对照分组 | 输入模态特征 | 特征数 | 方向准确率 | ROC-AUC | Spearman RankIC | Brier 误差 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ...ablation.groups.map(
          (g) =>
            `| ${g.name} | ${g.feature_set} | ${g.feature_count} | ${g.accuracy_pct.toFixed(1)}% | ${g.auc.toFixed(4)} | ${g.rank_ic >= 0 ? "+" : ""}${g.rank_ic.toFixed(4)} | ${g.brier_score.toFixed(4)} |`
        ),
        "",
        "### 3 折 Purged Expanding-Window 切分轨迹",
        "| Fold | 训练集区间（样本数） | 验证集区间（样本数） | 仅场内 Acc | 融合模型 Acc |",
        "| :---: | --- | --- | ---: | ---: |",
        ...ablation.folds.map(
          (f) =>
            `| Fold ${f.fold} | ${f.train_start} 至 ${f.train_end}（${f.train_size}日） | ${f.val_start} 至 ${f.val_end}（${f.val_size}日） | ${f.onmarket_acc_pct.toFixed(1)}% | ${f.fusion_acc_pct.toFixed(1)}% |`
        )
      );
      if (ablation.calibration) {
        const cal = ablation.calibration;
        extra.push(
          "",
          `### 主公式综合分值 · 独立样本外 Platt 概率校准（${cal.val_period}，N=${cal.eval_samples}，T+${cal.horizon_days}日）`,
          "| 概率口径 | 样本外准确率 | ROC-AUC | Brier 误差 | 期望校准误差 ECE |",
          "| --- | ---: | ---: | ---: | ---: |",
          `| 未校准显式主公式 P_fusion | ${cal.raw_accuracy_pct.toFixed(1)}% | ${cal.raw_auc.toFixed(4)} | ${cal.raw_brier.toFixed(4)} | ${cal.raw_ece.toFixed(4)} |`,
          `| 样本外 Platt 校准概率 P_cal | ${cal.cal_accuracy_pct.toFixed(1)}% | ${cal.cal_auc.toFixed(4)} | ${cal.cal_brier.toFixed(4)} | ${cal.cal_ece.toFixed(4)} |`,
          "",
          `> ${cal.note}`
        );
      }
      extra.push("", `**消融结论**：${ablation.conclusion}`);
    } else {
      extra.push("> 滚动消融数据暂未获取。");
    }

    return extra.filter((line) => line !== undefined).join("\n") + "\n";
  };

  const resolveAblationForExport = async (sym: string): Promise<FusionAblationResult | null> => {
    if (ablationResult && ablationResult.symbol === sym) return ablationResult;
    try {
      const fetched = await fetchFusionAblation(sym, 3, 7);
      setAblationResult(fetched);
      return fetched;
    } catch {
      return null;
    }
  };

  const handleExportMd = async () => {
    if (!result) return;
    const ab = await resolveAblationForExport(result.symbol);
    const fullMd = buildFullMarkdown(result, debateResult, ab);
    downloadBlob(`${result.symbol}_analysis.md`, fullMd, "text/markdown;charset=utf-8");
  };

  const handleExportJson = async () => {
    if (!result) return;
    const ab = await resolveAblationForExport(result.symbol);
    const { markdown_report: _md, ...metricsOnly } = result;
    const fullPayload = {
      ...metricsOnly,
      debate: debateResult,
      ablation: ab,
    };
    downloadBlob(
      `${result.symbol}_metrics.json`,
      JSON.stringify(fullPayload, null, 2),
      "application/json;charset=utf-8"
    );
  };

  const upColor = cnColorMode ? "var(--au-red)" : "var(--au-green)";
  const downColor = cnColorMode ? "var(--au-green)" : "var(--au-red)";

  const dirColor = (dir: "BULLISH" | "NEUTRAL" | "BEARISH") => {
    if (dir === "BULLISH") return upColor;
    if (dir === "BEARISH") return downColor;
    return "var(--au-mute)";
  };

  const csiColor = (csi: number) => {
    if (csi >= 55) return upColor;
    if (csi <= 45) return downColor;
    return "var(--au-gold)";
  };

  const usage = result?.llm_usage;

  return (
    <section id="section-fusion" className="fusion-section" aria-label="场内外跨模态融合研判">
      <div className="intel-header">
        <div>
          <div className="fusion-title-row">
            <h2 className="intel-title">场内外融合研判</h2>
            {status && (
              <span className={`hero-tag ${status.configured ? "live" : ""}`}>
                {status.configured ? `LLM · ${status.model}` : `未配置 Key (${status.env_hint})`}
              </span>
            )}
          </div>
          <p className="intel-subtitle">
            严格按原始发布时间截断至决策锚点，融合窗口内全部对齐新闻与同期盘面给出综合结论
          </p>
        </div>

        <div className="fusion-toolbar">
          <select
            className="intel-select"
            value={anchorMode}
            onChange={(e) => setAnchorMode(e.target.value as AnchorMode)}
            aria-label="锚点模式"
          >
            <option value="latest">最新收盘日 15:00</option>
            <option value="custom">指定历史日期</option>
          </select>

          {anchorMode === "custom" && (
            <>
              <input
                type="date"
                className="fusion-date-picker mono"
                value={anchorDate}
                onChange={(e) => setAnchorDate(e.target.value)}
                aria-label="选择预测日期"
              />
              <select
                className="intel-select"
                value={anchorClock}
                onChange={(e) => setAnchorClock(e.target.value)}
                aria-label="选择交易时段"
              >
                <option value="09:30">09:30 开盘前</option>
                <option value="11:30">11:30 午盘休市</option>
                <option value="15:00">15:00 全天收盘</option>
              </select>
            </>
          )}

          <select
            className="intel-select"
            value={lookbackDays}
            onChange={(e) => setLookbackDays(Number(e.target.value))}
            aria-label="新闻回看窗口"
          >
            <option value={5}>近 5 天</option>
            <option value={10}>近 10 天</option>
            <option value={14}>近 14 天</option>
            <option value={30}>近 30 天</option>
          </select>

          <button
            type="button"
            className="search-submit fusion-run-btn"
            onClick={handleManualRun}
            disabled={running}
          >
            {running
              ? `分析中 ${elapsedSec}s...`
              : anchorMode === "custom"
                ? "按所选时段生成"
                : result
                  ? "重新生成"
                  : "生成研判"}
          </button>
        </div>
      </div>

      {status && !status.configured && !errorMsg && (
        <div className="status-banner" role="status">
          <span>
            尚未配置 <code>LLM_API_KEY</code>，请先在 <code>backend/.env</code> 中填入 API Key。
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="status-banner error" role="alert">
          <span>融合研判失败：{errorMsg}</span>
          <button type="button" className="banner-btn" onClick={() => setErrorMsg(null)}>
            关闭
          </button>
        </div>
      )}

      {running && !result && (
        <div className="fusion-loading-card" role="status" aria-live="polite">
          <div className="fusion-loading-row">
            <span className="live-dot loading" />
            <strong>
              正在为 {stockName || symbol} 自动生成场内外融合研判（已耗时 {elapsedSec}s）…
            </strong>
          </div>
          <p className="fusion-loading-sub">
            正在按原始发布时间严格截断并批量量化窗口内全部对齐新闻，随后结合同期盘面计算综合情绪指数与中文研判；生成完成后会自动缓存 30 分钟，再次查看将秒开。
          </p>
        </div>
      )}

      {result && (
        <div className={`fusion-result-wrap ${running ? "is-updating" : ""}`}>
          {/* Compact Single-Line Meta Strip: Zero-Leakage Audit + Token Usage + Export */}
          <div className="fusion-meta-strip mono">
            <div className="fusion-meta-left">
              <span className="fusion-audit-pass">✓ 零未来泄漏</span>
              <span>锚点 {result.audit.anchor_time}</span>
              <span>
                纳入全部 {result.audit.aligned_news_count} 条新闻（拦截未来{" "}
                {result.audit.excluded_future_news_count} 条）
              </span>
              {result.market_data_source && (
                <span>行情源 {result.market_data_source}</span>
              )}
              {usage && usage.calls > 0 && (
                <span className="fusion-meta-usage">
                  {result.llm_model}
                  {result.cached
                    ? ` · 缓存命中（本次新增 0 tokens · 原分析 ${usage.total_tokens.toLocaleString()} tokens）`
                    : ` · ${usage.total_tokens.toLocaleString()} tokens（输入 ${usage.prompt_tokens.toLocaleString()} / 输出 ${usage.completion_tokens.toLocaleString()}）· ${(usage.elapsed_ms / 1000).toFixed(1)}s`}
                </span>
              )}
            </div>
            <div className="fusion-export-group">
              <button type="button" className="refresh-btn" onClick={handleExportMd}>
                导出 .md
              </button>
              <button type="button" className="refresh-btn" onClick={handleExportJson}>
                导出 .json
              </button>
            </div>
          </div>

          {/* LEVEL 1: VISUAL-FIRST HERO DASHBOARD (Gauge + 4-Quadrant + Price Fan + Core Verdict) */}
          <div className="fusion-verdict-hero visual-first">
            <div className="fusion-hero-visuals">
              <div className="fusion-hero-chart-pair">
                <div className="fusion-chart-tile">
                  <span className="fusion-eyebrow">综合情绪指数 CSI</span>
                  <CsiRadialGauge
                    csi={result.fusion.csi}
                    regime={result.fusion.regime}
                    pFusion={result.fusion.p_fusion}
                    upColor={upColor}
                    downColor={downColor}
                  />
                </div>
                <div className="fusion-chart-tile">
                  <div className="fusion-tile-head">
                    <span className="fusion-eyebrow">场内外信号四象限</span>
                    <span className="mono f-sub">
                      第 {result.fusion.quadrant_code} 象限 · {result.fusion.quadrant_title}
                    </span>
                  </div>
                  <QuadrantMatrixChart
                    fusion={result.fusion}
                    upColor={upColor}
                    downColor={downColor}
                  />
                </div>
              </div>

              <div className="fusion-range-tile">
                <div className="fusion-tile-head">
                  <span className="fusion-eyebrow">未来 5 日价格分位分布区间</span>
                  <span className="mono f-sub">
                    盘面 {result.fusion.z_in >= 0 ? "+" : ""}
                    {result.fusion.z_in.toFixed(2)} ｜ 新闻 {result.fusion.z_ext >= 0 ? "+" : ""}
                    {result.fusion.z_ext.toFixed(2)} ｜ 门控 ×{result.fusion.vol_gate.toFixed(2)}
                  </span>
                </div>
                <PriceQuantileRangeChart
                  onMarket={result.on_market}
                  upColor={upColor}
                  downColor={downColor}
                />
              </div>
            </div>

            <div className="fusion-verdict-text-col">
              <div className="fusion-verdict-block">
                <div className="fusion-verdict-pill-row">
                  <span className="fusion-eyebrow">核心融合结论</span>
                  <span
                    className="fusion-regime-badge"
                    style={{
                      color: csiColor(result.fusion.csi),
                      borderColor: csiColor(result.fusion.csi),
                    }}
                  >
                    {result.fusion.regime} · {result.fusion.csi.toFixed(1)}
                  </span>
                </div>
                <p className="fusion-verdict-lead">
                  {result.report_sections.fusion_verdict || "—"}
                </p>
              </div>

              <div className="fusion-verdict-risk">
                <span className="fusion-eyebrow">风险提示与失效条件</span>
                <p>{result.report_sections.risk_watch || "—"}</p>
              </div>
            </div>
          </div>

          {/* LEVEL 2: VISUAL + CONCISE 2-COLUMN EVIDENCE (On-Market vs Off-Market) */}
          <div className="fusion-evidence-cols">
            <div className="fusion-evidence-card">
              <div className="fusion-ev-head">
                <h3>场内盘面依据</h3>
                <span
                  className="fusion-ev-score mono"
                  style={{ color: result.fusion.z_in >= 0 ? upColor : downColor }}
                >
                  盘面得分 {result.fusion.z_in >= 0 ? "+" : ""}
                  {result.fusion.z_in.toFixed(2)}
                </span>
              </div>
              <OnMarketMiniVisual
                onMarket={result.on_market}
                upColor={upColor}
                downColor={downColor}
              />
              <p className="fusion-ev-text">{result.report_sections.market_state || "—"}</p>
            </div>

            <div className="fusion-evidence-card">
              <div className="fusion-ev-head">
                <h3>场外新闻依据</h3>
                <span
                  className="fusion-ev-score mono"
                  style={{ color: result.fusion.z_ext >= 0 ? upColor : downColor }}
                >
                  新闻得分 {result.fusion.z_ext >= 0 ? "+" : ""}
                  {result.fusion.z_ext.toFixed(2)}
                </span>
              </div>
              <OffMarketMiniVisual
                offMarket={result.off_market}
                upColor={upColor}
                downColor={downColor}
              />
              <p className="fusion-ev-text">{result.report_sections.news_impact || "—"}</p>
            </div>
          </div>

          {/* LEVEL 3: COLLAPSIBLE AUDIT FORMULA & FULL NEWS EVIDENCE TABLE */}
          <div className="fusion-details-box">
            <button
              type="button"
              className="fusion-details-toggle"
              onClick={() => setShowDetails((v) => !v)}
              aria-expanded={showDetails}
            >
              <span>
                {showDetails ? "收起" : "展开"}融合计算公式明细与全部{" "}
                {result.off_market.items.length} 条对齐新闻证据
              </span>
              <span className="mono">{showDetails ? "▴" : "▾"}</span>
            </button>

            {showDetails && (
              <div className="fusion-details-body">
                <div className="fusion-formula-trace mono">
                  <div>
                    <strong>融合公式轨迹：</strong>
                    {result.fusion.formula_trace}
                  </div>
                  {result.audit.excluded_future_news_samples.length > 0 && (
                    <div style={{ marginTop: 6, color: "var(--au-mute)" }}>
                      已拦截的锚点后未来新闻：{result.audit.excluded_future_news_samples.join(" ｜ ")}
                    </div>
                  )}
                </div>

                {result.off_market.items.length > 0 && (
                  <div className="fusion-table-scroll">
                    <table className="fusion-table">
                      <thead>
                        <tr>
                          <th>编号</th>
                          <th>原始发布时间</th>
                          <th>衰减 / 归并</th>
                          <th>事件类别</th>
                          <th>方向</th>
                          <th>极性分</th>
                          <th>影响强度</th>
                          <th>原文依据片段</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.off_market.items.map((it) => (
                          <tr key={it.news_id}>
                            <td className="mono" style={{ color: "var(--au-gold)" }}>
                              {it.url ? (
                                <a
                                  href={it.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  style={{ color: "var(--au-gold)", textDecoration: "underline" }}
                                  title="查看原文出处"
                                >
                                  {it.news_id}
                                </a>
                              ) : (
                                it.news_id
                              )}
                            </td>
                            <td className="mono">
                              {it.published_at}{" "}
                              <span className="f-sub">({it.session_bucket})</span>
                            </td>
                            <td className="mono">
                              {it.decay_weight.toFixed(3)}
                              {it.dedup_factor !== undefined && it.dedup_factor < 1 && (
                                <span className="f-sub"> · {it.dedup_factor.toFixed(2)}x</span>
                              )}
                            </td>
                            <td>{it.event_type}</td>
                            <td style={{ color: dirColor(it.direction), fontWeight: 600 }}>
                              {directionLabel(it.direction)}
                            </td>
                            <td className="mono" style={{ color: dirColor(it.direction) }}>
                              {it.polarity_score >= 0 ? "+" : ""}
                              {it.polarity_score.toFixed(2)}
                            </td>
                            <td className="mono">{it.impact_intensity.toFixed(2)}</td>
                            <td className="fusion-span-cell">{it.evidence_span}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ALWAYS-VISIBLE BONUS LABS: Accessible immediately even while main LLM report is loading */}
      <div style={{ marginTop: 16 }}>
        <FusionBonusLabs
          symbol={result?.symbol ?? symbol}
          stockName={result?.stock_name ?? stockName ?? symbol}
          anchorTime={anchorMode === "custom" && anchorDate ? `${anchorDate} ${anchorClock}` : null}
          lookbackDays={lookbackDays}
          eventGraph={result?.event_graph}
          cnColorMode={cnColorMode}
          onDebateChange={setDebateResult}
          onAblationChange={setAblationResult}
        />
      </div>
    </section>
  );
}
