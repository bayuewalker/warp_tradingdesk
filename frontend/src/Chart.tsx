import { useEffect, useRef } from "react";
import { ColorType, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import type { Candle, Signal } from "./types";

export function PriceChart({ signal, candles }: { signal: Signal; candles: Candle[] }) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = host.current;
    if (!node) return;
    const chart: IChartApi = createChart(node, {
      layout: { background: { type: ColorType.Solid, color: "#101317" }, textColor: "#c8cdd6" },
      grid: { vertLines: { color: "#1d2229" }, horzLines: { color: "#1d2229" } },
      rightPriceScale: { borderColor: "#2a313b" },
      timeScale: { borderColor: "#2a313b" },
      autoSize: true,
    });
    const precision = signal.entry.price >= 100 ? 2 : 5;
    const series: ISeriesApi<"Candlestick"> = chart.addCandlestickSeries({
      upColor: "#3ddc84",
      downColor: "#ff5d73",
      borderVisible: false,
      wickUpColor: "#3ddc84",
      wickDownColor: "#ff5d73",
      priceFormat: { type: "price", precision, minMove: precision === 2 ? 0.01 : 0.00001 },
    });
    if (candles.length) {
      series.setData(candles.map((candle) => ({ ...candle, time: candle.time as UTCTimestamp })));
    }
    const lines = [
      { price: signal.entry.price, color: "#7eb6ff", title: "Entry" },
      { price: signal.stop_loss, color: "#ff5d73", title: "SL" },
      ...signal.take_profit.map((target, index) => ({
        price: target.price,
        color: "#3ddc84",
        title: `TP${index + 1}`,
      })),
    ];
    for (const line of lines) {
      series.createPriceLine({ ...line, lineWidth: 2, lineStyle: 2, axisLabelVisible: true });
    }
    const count = candles.length;
    if (count > 24) chart.timeScale().setVisibleLogicalRange({ from: count - 24, to: count + 1 });
    else chart.timeScale().fitContent();
    return () => chart.remove();
  }, [signal, candles]);

  return <div className="chart" ref={host} />;
}
