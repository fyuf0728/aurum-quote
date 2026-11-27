import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  createChart,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type LineData,
  type Time,
} from "lightweight-charts";
import type { ChartMode, HistoryPoint, TimeRange } from "../types/stock";
import { formatChartTime, formatPrice } from "../utils/format";

interface StockChartProps {
  points: HistoryPoint[];
  range: TimeRange;
  mode: ChartMode;
  cnColorMode: boolean;
  loading: boolean;
  onRangeChange: (r: TimeRange) => void;
  onModeChange: (m: ChartMode) => void;
}

const RANGES: { key: TimeRange; label: string }[] = [
  { key: "1D", label: "分时 1D" },
  { key: "5D", label: "5D" },
  { key: "1M", label: "1M" },
  { key: "1Y", label: "1Y" },
];

export function StockChart({
  points,
  range,
  mode,
  cnColorMode,
  loading,
  onRangeChange,
  onModeChange,
}: StockChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [activePoint, setActivePoint] = useState<HistoryPoint | null>(null);

  useEffect(() => {
    if (points.length > 0) {
      setActivePoint(points[points.length - 1]);
    } else {
      setActivePoint(null);
    }
  }, [points]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || points.length === 0) return;

    const upColor = cnColorMode ? "#FF453A" : "#30D158";
    const downColor = cnColorMode ? "#30D158" : "#FF453A";
    const upVol = cnColorMode ? "rgba(255, 69, 58, 0.28)" : "rgba(48, 209, 88, 0.28)";
    const downVol = cnColorMode ? "rgba(48, 209, 88, 0.28)" : "rgba(255, 69, 58, 0.28)";

    const chart = createChart(el, {
      width: el.clientWidth,
      height: el.clientHeight,
      layout: {
        background: { type: ColorType.Solid, color: "#040406" },
        textColor: "#8E8E93",
        fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
        fontSize: 11,
      },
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
        scaleMargins: { top: 0.1, bottom: 0.24 },
      },
      timeScale: {
        borderColor: "rgba(255, 255, 255, 0.10)",
        timeVisible: range === "1D" || range === "5D",
        secondsVisible: false,
      },
    });
    chartRef.current = chart;

    const pointMap = new Map<string, HistoryPoint>();
    for (const p of points) {
      pointMap.set(String(p.time), p);
    }

    // Volume histogram at bottom
    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });
    const volData: HistogramData<Time>[] = points.map((p) => ({
      time: p.time as Time,
      value: p.volume,
      color: p.close >= p.open ? upVol : downVol,
    }));
    volSeries.setData(volData);

    // Main price series
    if (mode === "area") {
      const areaSeries = chart.addAreaSeries({
        lineColor: "#D4AF6A",
        topColor: "rgba(212, 175, 106, 0.28)",
        bottomColor: "rgba(212, 175, 106, 0.0)",
        lineWidth: 2,
        priceLineColor: "#D4AF6A",
      });
      const lineData: LineData<Time>[] = points.map((p) => ({
        time: p.time as Time,
        value: p.close,
      }));
      areaSeries.setData(lineData);
    } else {
      const candleSeries = chart.addCandlestickSeries({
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
    }

    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setActivePoint(points[points.length - 1] ?? null);
        return;
      }
      const key =
        typeof param.time === "object"
          ? `${param.time.year}-${String(param.time.month).padStart(2, "0")}-${String(param.time.day).padStart(2, "0")}`
          : String(param.time);
      const found = pointMap.get(key);
      if (found) setActivePoint(found);
    });

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect;
        if (width > 0 && height > 0) {
          chart.applyOptions({ width: Math.floor(width), height: Math.floor(height) });
        }
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [points, range, mode, cnColorMode]);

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
              className={`seg-btn ${mode === "area" ? "active" : ""}`}
              onClick={() => onModeChange("area")}
            >
              面积线
            </button>
            <button
              type="button"
              className={`seg-btn ${mode === "candle" ? "active" : ""}`}
              onClick={() => onModeChange("candle")}
            >
              K线
            </button>
          </div>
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
        </div>
      </div>

      <div className="chart-container" ref={containerRef}>
        {loading && points.length === 0 && (
          <div className="skeleton" style={{ width: "100%", height: "100%" }} />
        )}
      </div>
    </section>
  );
}
