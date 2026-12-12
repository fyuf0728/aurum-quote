import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type LineData,
  type LogicalRange,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import type {
  BenchmarkComparison,
  ChartMarker,
  ChartMode,
  CompareBenchmark,
  HistoryPoint,
  IndicatorSummary,
  SubIndicatorMode,
  TimeRange,
} from "../types/stock";
import {
  formatBeijingAxisTick,
  formatChartTime,
  formatIndicator,
  formatPrice,
  formatVolume,
} from "../utils/format";

interface StockChartProps {
  symbol: string;
  stockName?: string;
  points: HistoryPoint[];
  indicators?: IndicatorSummary | null;
  markers?: ChartMarker[];
  benchmark?: BenchmarkComparison | null;
  compare: CompareBenchmark;
  market: string;
  range: TimeRange;
  mode: ChartMode;
  cnColorMode: boolean;
  loading: boolean;
  onRangeChange: (r: TimeRange) => void;
  onModeChange: (m: ChartMode) => void;
  onCompareChange: (c: CompareBenchmark) => void;
}

const RANGES: { key: TimeRange; label: string }[] = [
  { key: "1D", label: "分时 1D" },
  { key: "5D", label: "5D" },
  { key: "1M", label: "1M" },
  { key: "3M", label: "3M" },
  { key: "1Y", label: "1Y" },
];

const SUB_TABS: { key: SubIndicatorMode; label: string }[] = [
  { key: "MACD", label: "MACD" },
  { key: "RSI", label: "RSI" },
  { key: "NONE", label: "隐藏副图" },
];

const COMPARE_OPTIONS: { key: CompareBenchmark; label: string }[] = [
  { key: "none", label: "对比: 关闭" },
  { key: "SH000300", label: "沪深300" },
  { key: "SH000001", label: "上证指数" },
];

const COLORS = {
  ma5: "#F5C451",
  ma10: "#5AC8FA",
  ma20: "#BF5AF2",
  ma60: "#FF9F0A",
  bollUpper: "#FF7F6B",
  bollMid: "#D4AF6A",
  bollLower: "#5AC8FA",
  dif: "#F5C451",
  dea: "#5AC8FA",
  rsi6: "#F5C451",
  rsi12: "#5AC8FA",
  rsi24: "#BF5AF2",
  benchmark: "#5AC8FA",
};

function toLineData(
  points: HistoryPoint[],
  getter: (p: HistoryPoint) => number | null | undefined
): LineData<Time>[] {
  const out: LineData<Time>[] = [];
  for (const p of points) {
    const val = getter(p);
    if (val !== null && val !== undefined && !Number.isNaN(val)) {
      out.push({ time: p.time as Time, value: val });
    }
  }
  return out;
}

function timeToKey(time: Time): string {
  if (typeof time === "object" && "year" in time) {
    return `${time.year}-${String(time.month).padStart(2, "0")}-${String(time.day).padStart(2, "0")}`;
  }
  return String(time);
}

function toSeriesMarkers(markers: ChartMarker[], cnColorMode: boolean): SeriesMarker<Time>[] {
  const upColor = cnColorMode ? "#FF453A" : "#30D158";
  const downColor = cnColorMode ? "#30D158" : "#FF453A";

  return markers.map((m) => {
    const isUp = m.kind === "limit_up" || m.kind === "limit_up_vol";
    const isDown = m.kind === "limit_down" || m.kind === "limit_down_vol";
    return {
      time: m.time as Time,
      position: m.position,
      color: isUp ? upColor : isDown ? downColor : "#D4AF6A",
      shape: isUp ? "arrowUp" : isDown ? "arrowDown" : "circle",
      text: m.label,
    };
  });
}

export function StockChart({
  symbol,
  stockName,
  points,
  indicators,
  markers = [],
  benchmark,
  compare,
  market,
  range,
  mode,
  cnColorMode,
  loading,
  onRangeChange,
  onModeChange,
  onCompareChange,
}: StockChartProps) {
  const mainContainerRef = useRef<HTMLDivElement>(null);
  const subContainerRef = useRef<HTMLDivElement>(null);
  const mainChartRef = useRef<IChartApi | null>(null);
  const subChartRef = useRef<IChartApi | null>(null);

  const [showMA, setShowMA] = useState(true);
  const [showBOLL, setShowBOLL] = useState(false);
  const [showMarkers, setShowMarkers] = useState(true);
  const [subMode, setSubMode] = useState<SubIndicatorMode>("MACD");
  const [activePoint, setActivePoint] = useState<HistoryPoint | null>(null);

  const isDaily = range === "1M" || range === "3M" || range === "1Y";
  const isCompareView = isDaily && compare !== "none" && Boolean(benchmark && benchmark.points.length >= 2);

  useEffect(() => {
    if (points.length > 0) {
      setActivePoint(points[points.length - 1]);
    } else {
      setActivePoint(null);
    }
  }, [points]);

  useEffect(() => {
    const mainEl = mainContainerRef.current;
    if (!mainEl || points.length === 0) return;

    const isIntraday = range === "1D" || range === "5D";
    const upColor = cnColorMode ? "#FF453A" : "#30D158";
    const downColor = cnColorMode ? "#30D158" : "#FF453A";
    const upVol = cnColorMode ? "rgba(255, 69, 58, 0.28)" : "rgba(48, 209, 88, 0.28)";
    const downVol = cnColorMode ? "rgba(48, 209, 88, 0.28)" : "rgba(255, 69, 58, 0.28)";

    const sharedTimeScaleOptions = {
      borderColor: "rgba(255, 255, 255, 0.10)",
      timeVisible: isIntraday,
      secondsVisible: false,
      tickMarkFormatter: isIntraday
        ? (t: Time) =>
            typeof t === "number" ? formatBeijingAxisTick(t, range === "5D") : String(t)
        : undefined,
    };

    const sharedLocalization = {
      timeFormatter: (t: Time) =>
        typeof t === "number" ? formatBeijingAxisTick(t, true) : timeToKey(t),
    };

    const mainChart = createChart(mainEl, {
      width: mainEl.clientWidth,
      height: mainEl.clientHeight,
      layout: {
        background: { type: ColorType.Solid, color: "#040406" },
        textColor: "#8E8E93",
        fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
        fontSize: 11,
      },
      localization: sharedLocalization,
      grid: {
        vertLines: { color: "rgba(255, 255, 255, 0.05)" },
        horzLines: { color: "rgba(255, 255, 255, 0.07)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "rgba(212, 175, 106, 0.55)",
          labelBackgroundColor: "#D4AF6A",
        },
        horzLine: {
          color: "rgba(212, 175, 106, 0.55)",
          labelBackgroundColor: "#D4AF6A",
        },
      },
      rightPriceScale: {
        borderColor: "rgba(255, 255, 255, 0.10)",
        scaleMargins: isCompareView ? { top: 0.10, bottom: 0.12 } : { top: 0.08, bottom: 0.24 },
      },
      timeScale: {
        ...sharedTimeScaleOptions,
        visible: subMode === "NONE" || isCompareView,
      },
    });
    mainChartRef.current = mainChart;

    const pointMap = new Map<string, HistoryPoint>();
    for (const p of points) {
      pointMap.set(String(p.time), p);
    }

    if (isCompareView && benchmark) {
      // Normalized % Return Comparison Mode (Stock vs Benchmark Index)
      const pctFormat = {
        type: "custom" as const,
        formatter: (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`,
      };

      const stockLine = mainChart.addLineSeries({
        color: "#D4AF6A",
        lineWidth: 2,
        priceFormat: pctFormat,
        title: stockName || symbol,
      });
      stockLine.setData(
        benchmark.points.map((bp) => ({ time: bp.time as Time, value: bp.stock_pct }))
      );

      const benchLine = mainChart.addLineSeries({
        color: COLORS.benchmark,
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        priceFormat: pctFormat,
        title: benchmark.benchmark_name,
      });
      benchLine.setData(
        benchmark.points.map((bp) => ({ time: bp.time as Time, value: bp.benchmark_pct }))
      );

      stockLine.createPriceLine({
        price: 0,
        color: "rgba(255, 255, 255, 0.22)",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "0%",
      });
    } else {
      // Bottom Volume Histogram
      const volSeries = mainChart.addHistogramSeries({
        priceFormat: { type: "volume" },
        priceScaleId: "",
        lastValueVisible: false,
        priceLineVisible: false,
      });
      volSeries.priceScale().applyOptions({
        scaleMargins: { top: 0.80, bottom: 0 },
      });
      const volData: HistogramData<Time>[] = points.map((p) => ({
        time: p.time as Time,
        value: p.volume,
        color: p.close >= p.open ? upVol : downVol,
      }));
      volSeries.setData(volData);

      // Main Price Series (Candlestick or Area)
      const seriesMarkers = showMarkers && markers.length > 0 ? toSeriesMarkers(markers, cnColorMode) : [];

      if (mode === "area") {
        const areaSeries = mainChart.addAreaSeries({
          lineColor: "#D4AF6A",
          topColor: "rgba(212, 175, 106, 0.26)",
          bottomColor: "rgba(212, 175, 106, 0.0)",
          lineWidth: 2,
          priceLineColor: "#D4AF6A",
        });
        areaSeries.setData(
          points.map((p) => ({
            time: p.time as Time,
            value: p.close,
          }))
        );
        if (seriesMarkers.length > 0) {
          areaSeries.setMarkers(seriesMarkers);
        }
      } else {
        const candleSeries = mainChart.addCandlestickSeries({
          upColor,
          downColor,
          borderUpColor: upColor,
          borderDownColor: downColor,
          wickUpColor: upColor,
          wickDownColor: downColor,
        });
        const candleData: CandlestickData<Time>[] = points.map((p) => ({
          time: p.time as Time,
          open: p.open,
          high: p.high,
          low: p.low,
          close: p.close,
        }));
        candleSeries.setData(candleData);
        if (seriesMarkers.length > 0) {
          candleSeries.setMarkers(seriesMarkers);
        }
      }

      // Overlay 1: Moving Averages (MA5 / MA10 / MA20 / MA60)
      if (showMA) {
        const maSpecs: { key: keyof HistoryPoint; color: string }[] = [
          { key: "ma5", color: COLORS.ma5 },
          { key: "ma10", color: COLORS.ma10 },
          { key: "ma20", color: COLORS.ma20 },
          { key: "ma60", color: COLORS.ma60 },
        ];
        for (const spec of maSpecs) {
          const seriesData = toLineData(points, (p) => p[spec.key] as number | null | undefined);
          if (seriesData.length > 0) {
            const line = mainChart.addLineSeries({
              color: spec.color,
              lineWidth: 1,
              priceLineVisible: false,
              lastValueVisible: false,
              crosshairMarkerVisible: false,
            });
            line.setData(seriesData);
          }
        }
      }

      // Overlay 2: Bollinger Bands (BOLL 20, 2)
      if (showBOLL) {
        const bollSpecs: {
          getter: (p: HistoryPoint) => number | null | undefined;
          color: string;
          style: LineStyle;
        }[] = [
          { getter: (p) => p.boll_upper, color: COLORS.bollUpper, style: LineStyle.Dashed },
          { getter: (p) => p.boll_mid, color: COLORS.bollMid, style: LineStyle.Dotted },
          { getter: (p) => p.boll_lower, color: COLORS.bollLower, style: LineStyle.Dashed },
        ];
        for (const spec of bollSpecs) {
          const seriesData = toLineData(points, spec.getter);
          if (seriesData.length > 0) {
            const line = mainChart.addLineSeries({
              color: spec.color,
              lineWidth: 1,
              lineStyle: spec.style,
              priceLineVisible: false,
              lastValueVisible: false,
              crosshairMarkerVisible: false,
            });
            line.setData(seriesData);
          }
        }
      }
    }

    mainChart.timeScale().fitContent();

    // Synchronized Sub-Chart Pane (MACD or RSI) — shown when not in comparison mode
    let subChart: IChartApi | null = null;
    const subEl = subContainerRef.current;

    if (!isCompareView && subMode !== "NONE" && subEl) {
      subChart = createChart(subEl, {
        width: subEl.clientWidth,
        height: subEl.clientHeight,
        layout: {
          background: { type: ColorType.Solid, color: "#040406" },
          textColor: "#8E8E93",
          fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
          fontSize: 11,
        },
        localization: sharedLocalization,
        grid: {
          vertLines: { color: "rgba(255, 255, 255, 0.04)" },
          horzLines: { color: "rgba(255, 255, 255, 0.06)" },
        },
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: {
            color: "rgba(212, 175, 106, 0.55)",
            labelBackgroundColor: "#D4AF6A",
          },
          horzLine: {
            color: "rgba(212, 175, 106, 0.45)",
            labelBackgroundColor: "#D4AF6A",
          },
        },
        rightPriceScale: {
          borderColor: "rgba(255, 255, 255, 0.10)",
          scaleMargins: { top: 0.14, bottom: 0.12 },
        },
        timeScale: sharedTimeScaleOptions,
      });
      subChartRef.current = subChart;

      if (subMode === "MACD") {
        const histSeries = subChart.addHistogramSeries({
          priceLineVisible: false,
          lastValueVisible: false,
        });
        const histData: HistogramData<Time>[] = [];
        for (const p of points) {
          if (p.macd_hist !== null && p.macd_hist !== undefined) {
            histData.push({
              time: p.time as Time,
              value: p.macd_hist,
              color:
                p.macd_hist >= 0
                  ? cnColorMode
                    ? "rgba(255, 69, 58, 0.65)"
                    : "rgba(48, 209, 88, 0.65)"
                  : cnColorMode
                    ? "rgba(48, 209, 88, 0.65)"
                    : "rgba(255, 69, 58, 0.65)",
            });
          }
        }
        histSeries.setData(histData);

        const difSeries = subChart.addLineSeries({
          color: COLORS.dif,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        });
        difSeries.setData(toLineData(points, (p) => p.macd_dif));

        const deaSeries = subChart.addLineSeries({
          color: COLORS.dea,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        });
        deaSeries.setData(toLineData(points, (p) => p.macd_dea));
      } else if (subMode === "RSI") {
        const rsiSpecs: {
          getter: (p: HistoryPoint) => number | null | undefined;
          color: string;
        }[] = [
          { getter: (p) => p.rsi6, color: COLORS.rsi6 },
          { getter: (p) => p.rsi12, color: COLORS.rsi12 },
          { getter: (p) => p.rsi24, color: COLORS.rsi24 },
        ];
        let firstSeries: ReturnType<IChartApi["addLineSeries"]> | null = null;
        for (const spec of rsiSpecs) {
          const data = toLineData(points, spec.getter);
          if (data.length > 0) {
            const line = subChart.addLineSeries({
              color: spec.color,
              lineWidth: 1,
              priceLineVisible: false,
              lastValueVisible: false,
              crosshairMarkerVisible: false,
            });
            line.setData(data);
            if (!firstSeries) firstSeries = line;
          }
        }
        if (firstSeries) {
          firstSeries.createPriceLine({
            price: 70,
            color: "rgba(255, 69, 58, 0.45)",
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "70",
          });
          firstSeries.createPriceLine({
            price: 30,
            color: "rgba(48, 209, 88, 0.45)",
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "30",
          });
        }
      }

      subChart.timeScale().fitContent();

      let syncing = false;
      const syncRange = (target: IChartApi, lr: LogicalRange | null) => {
        if (syncing || !lr) return;
        syncing = true;
        try {
          target.timeScale().setVisibleLogicalRange(lr);
        } finally {
          syncing = false;
        }
      };

      const capturedSub = subChart;
      mainChart.timeScale().subscribeVisibleLogicalRangeChange((lr) => syncRange(capturedSub, lr));
      capturedSub.timeScale().subscribeVisibleLogicalRangeChange((lr) => syncRange(mainChart, lr));

      capturedSub.subscribeCrosshairMove((param) => {
        if (!param.time) {
          setActivePoint(points[points.length - 1] ?? null);
          return;
        }
        const found = pointMap.get(timeToKey(param.time));
        if (found) setActivePoint(found);
      });
    }

    mainChart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setActivePoint(points[points.length - 1] ?? null);
        return;
      }
      const found = pointMap.get(timeToKey(param.time));
      if (found) setActivePoint(found);
    });

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect;
        if (width <= 0 || height <= 0) continue;
        if (entry.target === mainEl) {
          mainChart.applyOptions({ width: Math.floor(width), height: Math.floor(height) });
        } else if (subEl && entry.target === subEl && subChart) {
          subChart.applyOptions({ width: Math.floor(width), height: Math.floor(height) });
        }
      }
    });
    ro.observe(mainEl);
    if (subEl) ro.observe(subEl);

    return () => {
      ro.disconnect();
      mainChart.remove();
      mainChartRef.current = null;
      if (subChart) {
        subChart.remove();
        subChartRef.current = null;
      }
    };
  }, [
    points,
    range,
    mode,
    cnColorMode,
    showMA,
    showBOLL,
    showMarkers,
    markers,
    subMode,
    isCompareView,
    benchmark,
    symbol,
    stockName,
  ]);

  const upColorCss = cnColorMode ? "var(--au-red)" : "var(--au-green)";
  const downColorCss = cnColorMode ? "var(--au-green)" : "var(--au-red)";

  return (
    <section className="chart-section">
      <div className="chart-toolbar">
        <div className="seg-wrap">
          <div className="seg-group" role="tablist" aria-label="时间周期">
            {RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                className={`seg-btn ${range === r.key ? "active" : ""}`}
                onClick={() => onRangeChange(r.key)}
              >
                {r.label}
              </button>
            ))}
          </div>

          <div className="seg-group" role="tablist" aria-label="图表模式">
            <button
              type="button"
              className={`seg-btn ${!isCompareView && mode === "area" ? "active" : ""}`}
              onClick={() => {
                if (compare !== "none") onCompareChange("none");
                onModeChange("area");
              }}
            >
              面积线
            </button>
            <button
              type="button"
              className={`seg-btn ${!isCompareView && mode === "candle" ? "active" : ""}`}
              onClick={() => {
                if (compare !== "none") onCompareChange("none");
                onModeChange("candle");
              }}
            >
              K线
            </button>
          </div>

          <div className="seg-group" role="group" aria-label="主图叠加指标">
            <button
              type="button"
              className={`seg-btn ${showMA && !isCompareView ? "active" : ""}`}
              onClick={() => setShowMA((v) => !v)}
              disabled={isCompareView}
            >
              MA
            </button>
            <button
              type="button"
              className={`seg-btn ${showBOLL && !isCompareView ? "active" : ""}`}
              onClick={() => setShowBOLL((v) => !v)}
              disabled={isCompareView}
            >
              BOLL
            </button>
            <button
              type="button"
              className={`seg-btn ${showMarkers && !isCompareView ? "active" : ""}`}
              onClick={() => setShowMarkers((v) => !v)}
              disabled={isCompareView}
              title="自动标注涨停、跌停与异常放量（成交量 ≥ 2×MA20）"
            >
              异动{markers.length > 0 ? `(${markers.length})` : ""}
            </button>
          </div>

          <div className="seg-group" role="tablist" aria-label="副图技术指标">
            {SUB_TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                className={`seg-btn ${!isCompareView && subMode === t.key ? "active" : ""}`}
                onClick={() => setSubMode(t.key)}
                disabled={isCompareView}
              >
                {t.label}
              </button>
            ))}
          </div>

          {isDaily && (
            <div className="seg-group" role="tablist" aria-label="大盘对比">
              {COMPARE_OPTIONS.map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  className={`seg-btn ${compare === opt.key ? "active" : ""}`}
                  onClick={() => onCompareChange(opt.key)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="ohlc-readout">
          <span>
            时间<strong>{activePoint ? formatChartTime(activePoint.time) : "—"}</strong>
          </span>
          <span>
            开<strong>{formatPrice(activePoint?.open)}</strong>
          </span>
          <span>
            高<strong>{formatPrice(activePoint?.high)}</strong>
          </span>
          <span>
            低<strong>{formatPrice(activePoint?.low)}</strong>
          </span>
          <span>
            收<strong>{formatPrice(activePoint?.close)}</strong>
          </span>
          <span>
            量<strong>{formatVolume(activePoint?.volume, market)}</strong>
          </span>
        </div>
      </div>

      {/* Benchmark Comparison Summary Strip OR Indicator Legend Strip */}
      {isCompareView && benchmark ? (
        <div className="indicator-legend-bar compare-banner">
          <div className="indicator-legend-values">
            <span className="ind-val" style={{ color: "#D4AF6A" }}>
              ■ {stockName || symbol}{" "}
              {benchmark.stock_return_pct >= 0 ? "+" : ""}
              {benchmark.stock_return_pct.toFixed(2)}%
            </span>
            <span className="ind-val" style={{ color: COLORS.benchmark }}>
              ┅ {benchmark.benchmark_name} ({benchmark.benchmark_symbol}){" "}
              {benchmark.benchmark_return_pct >= 0 ? "+" : ""}
              {benchmark.benchmark_return_pct.toFixed(2)}%
            </span>
          </div>
          <div className="indicator-signals">
            <span
              className="ind-signal-chip"
              style={{
                color: benchmark.excess_return_pct >= 0 ? upColorCss : downColorCss,
                borderColor: "var(--au-hairline-gold)",
              }}
            >
              区间超额 Alpha: {benchmark.excess_return_pct >= 0 ? "+" : ""}
              {benchmark.excess_return_pct.toFixed(2)}%
            </span>
          </div>
        </div>
      ) : (
        (showMA || showBOLL || indicators) && (
          <div className="indicator-legend-bar">
            <div className="indicator-legend-values">
              {showMA && (
                <>
                  <span className="ind-val" style={{ color: COLORS.ma5 }}>
                    MA5 {formatIndicator(activePoint?.ma5)}
                  </span>
                  <span className="ind-val" style={{ color: COLORS.ma10 }}>
                    MA10 {formatIndicator(activePoint?.ma10)}
                  </span>
                  <span className="ind-val" style={{ color: COLORS.ma20 }}>
                    MA20 {formatIndicator(activePoint?.ma20)}
                  </span>
                  <span className="ind-val" style={{ color: COLORS.ma60 }}>
                    MA60 {formatIndicator(activePoint?.ma60)}
                  </span>
                </>
              )}
              {showBOLL && (
                <>
                  <span className="ind-val" style={{ color: COLORS.bollUpper }}>
                    BOLL上 {formatIndicator(activePoint?.boll_upper)}
                  </span>
                  <span className="ind-val" style={{ color: COLORS.bollMid }}>
                    中 {formatIndicator(activePoint?.boll_mid)}
                  </span>
                  <span className="ind-val" style={{ color: COLORS.bollLower }}>
                    下 {formatIndicator(activePoint?.boll_lower)}
                  </span>
                </>
              )}
            </div>

            {indicators && (
              <div className="indicator-signals">
                <span className="ind-signal-chip">均线: {indicators.ma_signal}</span>
                <span className="ind-signal-chip">MACD: {indicators.macd_signal}</span>
                <span className="ind-signal-chip">RSI: {indicators.rsi_signal}</span>
              </div>
            )}
          </div>
        )
      )}

      {/* Main Price + Volume Chart (or Benchmark Comparison) */}
      <div
        className={`chart-container ${!isCompareView && subMode !== "NONE" ? "has-subpane" : ""}`}
        ref={mainContainerRef}
      >
        {loading && points.length === 0 && (
          <div className="skeleton" style={{ width: "100%", height: "100%" }} />
        )}
      </div>

      {/* Synchronized Sub-Chart Pane (MACD / RSI) */}
      {!isCompareView && subMode !== "NONE" && (
        <div className="subchart-wrap">
          <div className="subchart-header">
            {subMode === "MACD" ? (
              <>
                <span className="subchart-title">MACD(12,26,9)</span>
                <span className="ind-val" style={{ color: COLORS.dif }}>
                  DIF {formatIndicator(activePoint?.macd_dif, 3)}
                </span>
                <span className="ind-val" style={{ color: COLORS.dea }}>
                  DEA {formatIndicator(activePoint?.macd_dea, 3)}
                </span>
                <span
                  className="ind-val"
                  style={{
                    color:
                      (activePoint?.macd_hist ?? 0) >= 0 ? upColorCss : downColorCss,
                  }}
                >
                  柱 {formatIndicator(activePoint?.macd_hist, 3)}
                </span>
              </>
            ) : (
              <>
                <span className="subchart-title">RSI(6,12,24)</span>
                <span className="ind-val" style={{ color: COLORS.rsi6 }}>
                  RSI6 {formatIndicator(activePoint?.rsi6)}
                </span>
                <span className="ind-val" style={{ color: COLORS.rsi12 }}>
                  RSI12 {formatIndicator(activePoint?.rsi12)}
                </span>
                <span className="ind-val" style={{ color: COLORS.rsi24 }}>
                  RSI24 {formatIndicator(activePoint?.rsi24)}
                </span>
              </>
            )}
          </div>
          <div className="subchart-container" ref={subContainerRef} />
        </div>
      )}
    </section>
  );
}
