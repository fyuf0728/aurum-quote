import type {
  AblationGroupMetric,
  FusionOffMarket,
  FusionOnMarket,
  FusionScore,
} from "../types/stock";

/* 1. Semi-Circular CSI Precision Gauge */
export function CsiRadialGauge({
  csi,
  regime,
  pFusion,
  upColor,
  downColor,
}: {
  csi: number;
  regime: string;
  pFusion: number;
  upColor: string;
  downColor: string;
}) {
  const clamped = Math.max(0, Math.min(100, csi));
  const cx = 130;
  const cy = 114;
  const r = 88;

  // Map 0..100 -> 180deg (left) .. 0deg (right)
  const polar = (pct: number, radius = r) => {
    const rad = Math.PI * (1 - pct / 100);
    return {
      x: cx + radius * Math.cos(rad),
      y: cy - radius * Math.sin(rad),
    };
  };

  const arcPath = (startPct: number, endPct: number) => {
    const p1 = polar(startPct);
    const p2 = polar(endPct);
    return `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} A ${r} ${r} 0 0 1 ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  };

  const needleTip = polar(clamped, r - 10);
  const accent = clamped >= 55 ? upColor : clamped <= 45 ? downColor : "#C9A86A";

  return (
    <svg className="viz-gauge-svg" viewBox="0 0 260 144" role="img" aria-label={`综合情绪指数 ${csi}`}>
      {/* Track background */}
      <path d={arcPath(0, 100)} fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="14" />
      {/* 5 Regime colored arcs */}
      <path d={arcPath(0, 25)} fill="none" stroke={downColor} strokeOpacity="0.65" strokeWidth="12" />
      <path d={arcPath(25.6, 45)} fill="none" stroke={downColor} strokeOpacity="0.32" strokeWidth="12" />
      <path d={arcPath(45.6, 55)} fill="none" stroke="#C9A86A" strokeOpacity="0.45" strokeWidth="12" />
      <path d={arcPath(55.6, 75)} fill="none" stroke={upColor} strokeOpacity="0.36" strokeWidth="12" />
      <path d={arcPath(75.6, 100)} fill="none" stroke={upColor} strokeOpacity="0.72" strokeWidth="12" />

      {/* Tick labels */}
      {[0, 25, 50, 75, 100].map((v) => {
        const pt = polar(v, r + 15);
        return (
          <text key={v} x={pt.x} y={pt.y + 3} textAnchor="middle" className="viz-axis-txt">
            {v}
          </text>
        );
      })}

      {/* Needle */}
      <line
        x1={cx}
        y1={cy}
        x2={needleTip.x}
        y2={needleTip.y}
        stroke="#C9A86A"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <circle cx={cx} cy={cy} r="5" fill="#C9A86A" />
      <circle cx={cx} cy={cy} r="2" fill="#0B0D11" />

      {/* Center Readout */}
      <text x={cx} y={cy - 26} textAnchor="middle" className="viz-gauge-score" fill={accent}>
        {csi.toFixed(1)}
      </text>
      <text x={cx} y={cy - 10} textAnchor="middle" className="viz-gauge-regime" fill={accent}>
        {regime} · 融合概率 {(pFusion * 100).toFixed(1)}%
      </text>
    </svg>
  );
}

/* 2. Slide-09 Four-Quadrant Signal Alignment Matrix */
export function QuadrantMatrixChart({
  fusion,
  upColor,
  downColor,
}: {
  fusion: FusionScore;
  upColor: string;
  downColor: string;
}) {
  const w = 260;
  const h = 156;
  const padL = 24;
  const padR = 14;
  const padT = 16;
  const padB = 22;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const midX = padL + plotW / 2;
  const midY = padT + plotH / 2;

  const clampScore = (v: number) => Math.max(-1.6, Math.min(1.6, v));
  // Strict PPT Slide 09 orientation:
  //   X-axis (horizontal) = Off-market news score Z_ext (bearish left -> bullish right)
  //   Y-axis (vertical)   = On-market score Z_in (weak bottom -> strong top)
  const px = midX + (clampScore(fusion.z_ext) / 1.6) * (plotW / 2 - 12);
  const py = midY - (clampScore(fusion.z_in) / 1.6) * (plotH / 2 - 12);

  return (
    <svg className="viz-quad-svg" viewBox={`0 0 ${w} ${h}`} role="img" aria-label="场内外信号四象限矩阵">
      {/* 4 Quadrant Backgrounds (matches PPT Slide 09: Top-Left=III, Top-Right=I, Bottom-Left=IV, Bottom-Right=II) */}
      <rect
        x={midX}
        y={padT}
        width={plotW / 2}
        height={plotH / 2}
        fill={fusion.quadrant_code === "I" ? "rgba(255,69,58,0.12)" : "rgba(255,255,255,0.015)"}
      />
      <rect
        x={padL}
        y={padT}
        width={plotW / 2}
        height={plotH / 2}
        fill={fusion.quadrant_code === "III" ? "rgba(201,168,106,0.13)" : "rgba(255,255,255,0.015)"}
      />
      <rect
        x={midX}
        y={midY}
        width={plotW / 2}
        height={plotH / 2}
        fill={fusion.quadrant_code === "II" ? "rgba(201,168,106,0.13)" : "rgba(255,255,255,0.015)"}
      />
      <rect
        x={padL}
        y={midY}
        width={plotW / 2}
        height={plotH / 2}
        fill={fusion.quadrant_code === "IV" ? "rgba(48,209,88,0.12)" : "rgba(255,255,255,0.015)"}
      />

      {/* Border & Center Axes */}
      <rect
        x={padL}
        y={padT}
        width={plotW}
        height={plotH}
        fill="none"
        stroke="rgba(255,255,255,0.12)"
        strokeWidth="1"
      />
      <line x1={midX} y1={padT} x2={midX} y2={padT + plotH} stroke="rgba(255,255,255,0.22)" strokeDasharray="3 3" />
      <line x1={padL} y1={midY} x2={padL + plotW} y2={midY} stroke="rgba(255,255,255,0.22)" strokeDasharray="3 3" />

      {/* Quadrant Titles (exact PPT Slide 09 layout) */}
      <text x={midX + 6} y={padT + 13} className="viz-q-label" fill={fusion.quadrant_code === "I" ? upColor : "#7D8596"}>
        I 同向偏多
      </text>
      <text x={padL + 6} y={padT + 13} className="viz-q-label" fill={fusion.quadrant_code === "III" ? "#C9A86A" : "#7D8596"}>
        III 企稳偏空
      </text>
      <text x={midX + 6} y={padT + plotH - 6} className="viz-q-label" fill={fusion.quadrant_code === "II" ? "#C9A86A" : "#7D8596"}>
        II 利好走弱
      </text>
      <text x={padL + 6} y={padT + plotH - 6} className="viz-q-label" fill={fusion.quadrant_code === "IV" ? downColor : "#7D8596"}>
        IV 同向偏空
      </text>

      {/* Axis labels (exact PPT Slide 09) */}
      <text x={padL + plotW} y={h - 5} textAnchor="end" className="viz-axis-txt">
        场外新闻情绪 →
      </text>
      <text x={padL} y={11} className="viz-axis-txt">
        ↑ 场内盘面得分
      </text>

      {/* Crosshair & Glowing Gold Point */}
      <line x1={px} y1={midY} x2={px} y2={py} stroke="rgba(201,168,106,0.45)" strokeWidth="1" />
      <line x1={midX} y1={py} x2={px} y2={py} stroke="rgba(201,168,106,0.45)" strokeWidth="1" />
      <circle cx={px} cy={py} r="9" fill="rgba(201,168,106,0.2)" />
      <circle cx={px} cy={py} r="4.5" fill="#C9A86A" stroke="#0B0D11" strokeWidth="1.2" />
    </svg>
  );
}

/* 3. Price Quantile Fan / Boxplot Bar (q05 - q25 - Anchor - q75 - q95) */
export function PriceQuantileRangeChart({
  onMarket,
  upColor,
  downColor,
}: {
  onMarket: FusionOnMarket;
  upColor: string;
  downColor: string;
}) {
  const { price_q05, price_q25, anchor_close, price_q75, price_q95, q05_ret, q95_ret } = onMarket;
  const minP = Math.min(price_q05, anchor_close) * 0.996;
  const maxP = Math.max(price_q95, anchor_close) * 1.004;
  const span = Math.max(maxP - minP, 0.01);

  const xOf = (p: number) => 22 + ((p - minP) / span) * 436;
  const x05 = xOf(price_q05);
  const x25 = xOf(price_q25);
  const xCur = xOf(anchor_close);
  const x75 = xOf(price_q75);
  const x95 = xOf(price_q95);

  return (
    <svg className="viz-range-svg" viewBox="0 0 480 76" role="img" aria-label="未来5日价格分位区间分布">
      {/* Base rail */}
      <line x1="22" y1="36" x2="458" y2="36" stroke="rgba(255,255,255,0.08)" strokeWidth="2" />
      {/* q05 - q95 Whisker */}
      <line x1={x05} y1="36" x2={x95} y2="36" stroke="rgba(201,168,106,0.55)" strokeWidth="3" />
      <line x1={x05} y1="28" x2={x05} y2="44" stroke={downColor} strokeWidth="2" />
      <line x1={x95} y1="28" x2={x95} y2="44" stroke={upColor} strokeWidth="2" />
      {/* q25 - q75 Core IQR Box */}
      <rect
        x={x25}
        y="27"
        width={Math.max(6, x75 - x25)}
        height="18"
        rx="2"
        fill="rgba(201,168,106,0.22)"
        stroke="#C9A86A"
        strokeWidth="1.2"
      />
      {/* Anchor Close Marker */}
      <line x1={xCur} y1="20" x2={xCur} y2="52" stroke="#FFFFFF" strokeWidth="2" />
      <circle cx={xCur} cy="36" r="3.5" fill="#FFFFFF" />

      {/* Top Labels */}
      <text x={x05} y="16" textAnchor="start" className="viz-range-val" fill={downColor}>
        5%风险 {price_q05.toFixed(2)} ({(q05_ret * 100).toFixed(1)}%)
      </text>
      <text x={x95} y="16" textAnchor="end" className="viz-range-val" fill={upColor}>
        95%目标 {price_q95.toFixed(2)} ({q95_ret >= 0 ? "+" : ""}
        {(q95_ret * 100).toFixed(1)}%)
      </text>

      {/* Bottom Labels */}
      <text x={xCur} y="68" textAnchor="middle" className="viz-range-anchor">
        锚点收盘 {anchor_close.toFixed(2)} 元（核心 25%–75% 区间：{price_q25.toFixed(2)}–
        {price_q75.toFixed(2)}）
      </text>
    </svg>
  );
}

/* 4. On-Market Path Win-Rate Ring + Indicator Signal Strip */
export function OnMarketMiniVisual({
  onMarket,
  upColor,
  downColor,
}: {
  onMarket: FusionOnMarket;
  upColor: string;
  downColor: string;
}) {
  const pct = Math.round(onMarket.p_up_in * 100);
  const r = 24;
  const circ = 2 * Math.PI * r;
  const dash = (pct / 100) * circ;
  const ringColor = pct >= 55 ? upColor : pct <= 45 ? downColor : "#C9A86A";

  return (
    <div className="viz-mini-row">
      <div className="viz-donut-box">
        <svg width="64" height="64" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r={r} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="6" />
          <circle
            cx="32"
            cy="32"
            r={r}
            fill="none"
            stroke={ringColor}
            strokeWidth="6"
            strokeDasharray={`${dash} ${circ}`}
            transform="rotate(-90 32 32)"
            strokeLinecap="round"
          />
          <text x="32" y="35" textAnchor="middle" className="viz-donut-txt" fill={ringColor}>
            {pct}%
          </text>
        </svg>
        <span className="f-label">上涨路径占比</span>
      </div>

      <div className="viz-pill-stack">
        <div className="viz-signal-pills">
          <span className="viz-sig-pill">均线 · {onMarket.ma_signal}</span>
          <span className="viz-sig-pill">MACD · {onMarket.macd_signal}</span>
          <span className="viz-sig-pill">RSI · {onMarket.rsi_signal}</span>
        </div>
        <div className="viz-kpi-mini mono">
          <span>
            5日预期{" "}
            <strong style={{ color: onMarket.mu_ret >= 0 ? upColor : downColor }}>
              {onMarket.mu_ret >= 0 ? "+" : ""}
              {(onMarket.mu_ret * 100).toFixed(2)}%
            </strong>
          </span>
          <span>
            日波动 <strong>{(onMarket.sigma_vol * 100).toFixed(2)}%</strong>
          </span>
          <span>
            模拟路径 <strong>{onMarket.num_paths} 条</strong>
          </span>
        </div>
      </div>
    </div>
  );
}

/* 5. Off-Market News Sentiment Stacked Bar + Polarity Strip */
export function OffMarketMiniVisual({
  offMarket,
  upColor,
  downColor,
}: {
  offMarket: FusionOffMarket;
  upColor: string;
  downColor: string;
}) {
  const total = Math.max(
    1,
    offMarket.bullish_count + offMarket.neutral_count + offMarket.bearish_count
  );
  const bullPct = (offMarket.bullish_count / total) * 100;
  const neuPct = (offMarket.neutral_count / total) * 100;
  const bearPct = (offMarket.bearish_count / total) * 100;

  return (
    <div className="viz-off-wrap">
      <div className="viz-stack-header mono">
        <span style={{ color: upColor }}>利好 {offMarket.bullish_count}</span>
        <span style={{ color: "var(--au-mute)" }}>中性 {offMarket.neutral_count}</span>
        <span style={{ color: downColor }}>利空 {offMarket.bearish_count}</span>
      </div>
      <div className="viz-stack-track">
        {bullPct > 0 && <div style={{ width: `${bullPct}%`, background: upColor }} />}
        {neuPct > 0 && <div style={{ width: `${neuPct}%`, background: "rgba(255,255,255,0.22)" }} />}
        {bearPct > 0 && <div style={{ width: `${bearPct}%`, background: downColor }} />}
      </div>

      {/* Individual News Polarity Chips */}
      {offMarket.items.length > 0 && (
        <div className="viz-news-chips mono">
          {offMarket.items.slice(0, 10).map((it) => {
            const c =
              it.direction === "BULLISH"
                ? upColor
                : it.direction === "BEARISH"
                  ? downColor
                  : "#8A93A2";
            return (
              <span
                key={it.news_id}
                className="viz-news-chip"
                style={{ borderColor: c, color: c }}
                title={`${it.news_id} ${it.published_at} · ${it.event_type} · ${it.evidence_span}`}
              >
                {it.news_id} {it.polarity_score >= 0 ? "+" : ""}
                {it.polarity_score.toFixed(1)}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* 6. Ablation Grouped Bar Chart (On-Market vs Off-Market vs Fusion) */
export function AblationGroupedBarChart({ groups }: { groups: AblationGroupMetric[] }) {
  if (!groups.length) return null;

  const metrics = [
    {
      label: "方向准确率 (%)",
      vals: groups.map((g) => g.accuracy_pct),
      fmt: (v: number) => `${v.toFixed(1)}%`,
      max: 100,
    },
    {
      label: "ROC-AUC (×100)",
      vals: groups.map((g) => g.auc * 100),
      fmt: (v: number) => (v / 100).toFixed(3),
      max: 100,
    },
    {
      label: "校准度 1-Brier (×100)",
      vals: groups.map((g) => Math.max(0, (1 - g.brier_score) * 100)),
      fmt: (v: number) => (v / 100).toFixed(3),
      max: 100,
    },
  ];

  const colors = ["#5B8FF9", "#7D8596", "#C9A86A"];
  const w = 680;
  const h = 168;
  const plotTop = 26;
  const plotBottom = 136;
  const plotH = plotBottom - plotTop;
  const groupSpan = 200;

  return (
    <div className="viz-ablation-chart-box">
      <div className="viz-ablation-legend mono">
        {groups.map((g, i) => (
          <span key={g.name} className="viz-legend-item">
            <i style={{ background: colors[i % colors.length] }} />
            {g.name}
          </span>
        ))}
      </div>
      <svg className="viz-ablation-svg" viewBox={`0 0 ${w} ${h}`} role="img" aria-label="消融实验分组柱状对比图">
        {/* Horizontal gridlines */}
        {[25, 50, 75, 100].map((v) => {
          const y = plotBottom - (v / 100) * plotH;
          return (
            <g key={v}>
              <line x1="32" y1={y} x2={w - 16} y2={y} stroke="rgba(255,255,255,0.06)" />
              <text x="26" y={y + 3} textAnchor="end" className="viz-axis-txt">
                {v}
              </text>
            </g>
          );
        })}

        {metrics.map((m, mi) => {
          const baseX = 56 + mi * groupSpan;
          const barW = 36;
          const gap = 10;
          return (
            <g key={m.label}>
              {m.vals.map((val, gi) => {
                const bh = Math.max(4, (Math.min(100, Math.max(0, val)) / m.max) * plotH);
                const x = baseX + gi * (barW + gap);
                const y = plotBottom - bh;
                return (
                  <g key={gi}>
                    <rect
                      x={x}
                      y={y}
                      width={barW}
                      height={bh}
                      rx="2"
                      fill={colors[gi % colors.length]}
                      fillOpacity={gi === 2 ? 0.92 : 0.72}
                    />
                    <text
                      x={x + barW / 2}
                      y={y - 5}
                      textAnchor="middle"
                      className="viz-bar-val"
                      fill={gi === 2 ? "#C9A86A" : "#C4CAD6"}
                    >
                      {m.fmt(val)}
                    </text>
                  </g>
                );
              })}
              <text
                x={baseX + (3 * barW + 2 * gap) / 2}
                y={h - 8}
                textAnchor="middle"
                className="viz-bar-cat"
              >
                {m.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
