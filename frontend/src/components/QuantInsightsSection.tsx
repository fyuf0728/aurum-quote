import type { KitFeatureSnapshot, StockMoneyFlowData } from "../types/stock";

interface QuantInsightsSectionProps {
  moneyFlow: StockMoneyFlowData | null;
  moneyFlowLoading: boolean;
  kitFeatures: KitFeatureSnapshot | null;
  cnColorMode: boolean;
}

function formatFlowCny(val: number): string {
  const abs = Math.abs(val);
  const sign = val > 0 ? "+" : val < 0 ? "-" : "";
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)} 万`;
  return `${sign}${Math.round(abs)}`;
}

function formatSignedLog(val: number): string {
  const pct = (Math.exp(val) - 1) * 100;
  return `${val >= 0 ? "+" : ""}${val.toFixed(4)} (${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%)`;
}

export function QuantInsightsSection({
  moneyFlow,
  moneyFlowLoading,
  kitFeatures,
  cnColorMode,
}: QuantInsightsSectionProps) {
  const upColor = cnColorMode ? "var(--au-red)" : "var(--au-green)";
  const downColor = cnColorMode ? "var(--au-green)" : "var(--au-red)";
  const colorOf = (val: number) => (val >= 0 ? upColor : downColor);

  const latest = moneyFlow?.latest ?? null;
  const days = moneyFlow?.days ?? [];
  const maxAbsFlow = days.reduce((acc, d) => Math.max(acc, Math.abs(d.main_net)), 1);

  return (
    <section id="section-quant" className="quant-section" aria-label="资金流向与量化特征">
      <div className="quant-grid">
        {/* Left Card: A-Share Main Capital Flow */}
        <div className="quant-card">
          <div className="quant-card-head">
            <div>
              <h2 className="quant-card-title">主力资金流向（近10日）</h2>
              <p className="quant-card-sub">
                {latest
                  ? `最新交易日 ${latest.date} · 主力净额 = 超大单 + 大单`
                  : "按成交额分档追踪超大单 / 大单 / 中单 / 小单净流入"}
              </p>
            </div>
            {latest && (
              <div className="quant-head-kpi">
                <span className="quant-kpi-val mono" style={{ color: colorOf(latest.main_net) }}>
                  {formatFlowCny(latest.main_net)}
                </span>
                <span className="quant-kpi-label mono">
                  总净占比 {latest.net_ratio_pct >= 0 ? "+" : ""}
                  {latest.net_ratio_pct.toFixed(2)}%
                </span>
              </div>
            )}
          </div>

          {moneyFlowLoading && !moneyFlow ? (
            <div className="skeleton" style={{ width: "100%", height: 150 }} />
          ) : moneyFlow && moneyFlow.supported && latest ? (
            <>
              <div className="flow-tier-grid">
                {[
                  { label: "超大单", val: latest.super_large_net },
                  { label: "大单", val: latest.large_net },
                  { label: "中单", val: latest.medium_net },
                  { label: "小单", val: latest.small_net },
                ].map((tier) => (
                  <div key={tier.label} className="flow-tier-cell">
                    <span className="flow-tier-label">{tier.label}</span>
                    <span className="flow-tier-val mono" style={{ color: colorOf(tier.val) }}>
                      {formatFlowCny(tier.val)}
                    </span>
                  </div>
                ))}
              </div>

              <div className="flow-bars-wrap" role="img" aria-label="近10日主力资金净流入柱状图">
                {days.map((d) => {
                  const pctHeight = Math.max(8, Math.round((Math.abs(d.main_net) / maxAbsFlow) * 100));
                  const positive = d.main_net >= 0;
                  return (
                    <div
                      key={d.date}
                      className="flow-bar-col"
                      title={`${d.date} | 收盘 ${d.close.toFixed(2)} (${d.change_pct >= 0 ? "+" : ""}${d.change_pct.toFixed(2)}%) | 主力净流入 ${formatFlowCny(d.main_net)}`}
                    >
                      <div className="flow-bar-upper">
                        {positive && (
                          <div
                            className="flow-bar-fill"
                            style={{
                              height: `${pctHeight}%`,
                              background: upColor,
                            }}
                          />
                        )}
                      </div>
                      <div className="flow-bar-axis" />
                      <div className="flow-bar-lower">
                        {!positive && (
                          <div
                            className="flow-bar-fill"
                            style={{
                              height: `${pctHeight}%`,
                              background: downColor,
                            }}
                          />
                        )}
                      </div>
                      <span className="flow-bar-date mono">{d.date.slice(5)}</span>
                    </div>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="quant-empty-note">
              {moneyFlow?.note || "暂无主力资金流向数据"}
            </div>
          )}
        </div>

        {/* Right Card: KiT 5D Dimensionless K-Line Features */}
        <div className="quant-card">
          <div className="quant-card-head">
            <div>
              <h2 className="quant-card-title">KiT 五维无量纲 K 线特征</h2>
              <p className="quant-card-sub">
                {kitFeatures
                  ? `特征锚点 ${kitFeatures.as_of} · 对数相对价格与量能编码`
                  : "基于最新 K 线计算跨标的尺度不变对数相对特征"}
              </p>
            </div>
            {kitFeatures && (
              <div className="quant-head-kpi">
                <span className="quant-kpi-val mono" style={{ color: "var(--au-gold)" }}>
                  {kitFeatures.vol_20d_ann_pct !== null
                    ? `${kitFeatures.vol_20d_ann_pct.toFixed(1)}%`
                    : "—"}
                </span>
                <span className="quant-kpi-label mono">20日年化波动</span>
              </div>
            )}
          </div>

          {kitFeatures ? (
            <>
              <div className="kit-feature-list">
                <div className="kit-row">
                  <span className="kit-name">
                    <code className="mono">r_gap</code> 跳空幅度
                  </span>
                  <span className="kit-val mono" style={{ color: colorOf(kitFeatures.r_gap) }}>
                    {formatSignedLog(kitFeatures.r_gap)}
                  </span>
                </div>
                <div className="kit-row">
                  <span className="kit-name">
                    <code className="mono">r_body</code> 实体涨跌
                  </span>
                  <span className="kit-val mono" style={{ color: colorOf(kitFeatures.r_body) }}>
                    {formatSignedLog(kitFeatures.r_body)}
                  </span>
                </div>
                <div className="kit-row">
                  <span className="kit-name">
                    <code className="mono">r_up</code> 上影线长
                  </span>
                  <span className="kit-val mono">{formatSignedLog(kitFeatures.r_up)}</span>
                </div>
                <div className="kit-row">
                  <span className="kit-name">
                    <code className="mono">r_dn</code> 下影线长
                  </span>
                  <span className="kit-val mono">{formatSignedLog(kitFeatures.r_dn)}</span>
                </div>
                <div className="kit-row">
                  <span className="kit-name">
                    <code className="mono">v_rel</code> 相对量能
                  </span>
                  <span
                    className="kit-val mono"
                    style={{ color: kitFeatures.v_rel >= 0 ? "var(--au-gold)" : "var(--au-ink-2)" }}
                  >
                    {kitFeatures.v_rel >= 0 ? "+" : ""}
                    {kitFeatures.v_rel.toFixed(4)} ({Math.exp(kitFeatures.v_rel).toFixed(2)}x EMA20)
                  </span>
                </div>
              </div>

              <div className="kit-footer-stats mono">
                <span>
                  20日上涨占比{" "}
                  <strong>
                    {kitFeatures.up_ratio_20d_pct !== null
                      ? `${kitFeatures.up_ratio_20d_pct.toFixed(1)}%`
                      : "—"}
                  </strong>
                </span>
                <span>
                  区间异动{" "}
                  <strong>
                    涨停 {kitFeatures.limit_up_count} / 跌停 {kitFeatures.limit_down_count} / 放量{" "}
                    {kitFeatures.vol_spike_count}
                  </strong>
                </span>
              </div>
            </>
          ) : (
            <div className="quant-empty-note">等待行情数据加载后生成五维特征...</div>
          )}
        </div>
      </div>
    </section>
  );
}
