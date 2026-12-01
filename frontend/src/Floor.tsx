import { useEffect, useRef } from "react";
import type { StationView } from "./model";
import type { Candle } from "./types";

export function TradingFloor({
  stations,
  candles,
  symbolLabel,
  caption,
  selectedId,
  onSelect,
}: {
  stations: StationView[];
  candles: Candle[];
  symbolLabel: string;
  caption: string;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const stationsRef = useRef(stations);
  const candlesRef = useRef(candles);
  const symbolRef = useRef(symbolLabel);
  const captionRef = useRef(caption);
  const selectedRef = useRef(selectedId);
  stationsRef.current = stations;
  candlesRef.current = candles;
  symbolRef.current = symbolLabel;
  captionRef.current = caption;
  selectedRef.current = selectedId;

  useEffect(() => {
    const node = canvas.current;
    if (!node) return;
    let frame = 0;
    let stop = false;
    const draw = () => {
      if (stop) return;
      frame += 1;
      paint(node, stationsRef.current, candlesRef.current, symbolRef.current, captionRef.current, selectedRef.current, frame);
      window.requestAnimationFrame(draw);
    };
    draw();
    return () => {
      stop = true;
    };
  }, []);

  return (
    <canvas
      ref={canvas}
      className="floor-canvas"
      aria-label="Trading floor"
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        const x = ((event.clientX - rect.left) / rect.width) * 120;
        const y = ((event.clientY - rect.top) / rect.height) * 112;
        let closest = "";
        let best = 18;
        for (const station of stations) {
          const dist = Math.hypot(station.x - x, station.y + 8 - y);
          if (dist < best) {
            best = dist;
            closest = station.id;
          }
        }
        if (closest) onSelect(closest);
      }}
    />
  );
}

function paint(
  node: HTMLCanvasElement,
  stations: StationView[],
  candles: Candle[],
  symbolLabel: string,
  caption: string,
  selectedId: string,
  frame: number,
) {
  const width = node.clientWidth || node.parentElement?.clientWidth || 640;
  if (width < 100) return;
  const unit = width / 120;
  const height = Math.round(112 * unit);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const nextWidth = Math.round(width * dpr);
  const nextHeight = Math.round(height * dpr);
  if (node.width !== nextWidth || node.height !== nextHeight) {
    node.width = nextWidth;
    node.height = nextHeight;
    node.style.height = `${height}px`;
  }
  const ctx = node.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.imageSmoothingEnabled = false;
  const fill = (x: number, y: number, w: number, h: number, color: string) => {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x * unit), Math.round(y * unit), Math.max(1, Math.ceil(w * unit)), Math.max(1, Math.ceil(h * unit)));
  };

  fill(0, 0, 120, 30, "#0c1226");
  for (let x = 0; x < 120; x += 8) fill(x, 0, 0.4, 30, "#141e3d");
  fill(0, 29, 120, 1.2, "#3b82f6");
  fill(0, 30.2, 120, 0.6, "#22d3ee");
  for (let y = 31; y < 112; y += 6) {
    for (let x = 0; x < 120; x += 6) fill(x, y, 6, 6, ((x + y) / 6) % 2 ? "#111833" : "#0e142b");
  }
  for (const x of [5, 104]) {
    fill(x, 4, 12, 20, "#151f42");
    fill(x, 4, 12, 1, "#3b82f6");
    fill(x + 3, 10, 6, 6, "#e2e8f0");
    fill(x + 4, 11, 4, 4, "#3b82f6");
  }
  fill(28, 3, 64, 22, "#070b14");
  fill(28, 3, 64, 0.8, "#22d3ee");
  wallCandles(fill, candles);
  if (candles.length < 2) {
    ctx.fillStyle = "#64748b";
    ctx.font = `${Math.max(9, Math.round(2.4 * unit))}px JetBrains Mono, ui-monospace, monospace`;
    ctx.textAlign = "center";
    ctx.fillText("NO CANDLES", 60 * unit, 16 * unit);
  }
  ctx.fillStyle = "#94a3b8";
  ctx.font = `${Math.max(9, Math.round(2.3 * unit))}px JetBrains Mono, ui-monospace, monospace`;
  ctx.textAlign = "left";
  ctx.fillText(symbolLabel || "NO SIGNAL", 30 * unit, 6 * unit);
  ctx.textAlign = "center";
  ctx.fillStyle = "#22d3ee";
  ctx.fillText(caption, 60 * unit, 27.8 * unit);
  plant(fill, 2, 24);
  plant(fill, 113, 24);
  plant(fill, 2, 100);
  plant(fill, 113, 100);

  for (const station of stations) {
    const running = station.status === "RUNNING";
    const bob = running ? Math.sin(frame / 12) * 0.8 : Math.sin(frame / 80 + station.x) * 0.25;
    const x = station.x - 16;
    const y = station.y;
    const blink = frame % 180 < 8;
    monitor(fill, ctx, x, y, station.color, unit);
    monitor(fill, ctx, x + 23, y, station.color, unit);
    fill(x + 10, y - 1, 12, 8, "#080d1a");
    fill(x + 10, y - 1, 12, 0.6, running ? station.color : "#334155");
    ctx.fillStyle = running ? station.color : "#94a3b8";
    ctx.font = `bold ${Math.max(8, Math.round(2.2 * unit))}px JetBrains Mono, ui-monospace, monospace`;
    ctx.textAlign = "center";
    ctx.fillText(station.name.split(" ")[0] ?? station.name, (x + 16) * unit, (y + 4.2) * unit);
    fill(x - 1, y + 8, 34, 6, "#1e293b");
    fill(x - 1, y + 8, 34, 0.8, "#334155");
    fill(x + 1, y + 14, 5, 6, "#172033");
    fill(x + 26, y + 14, 5, 6, "#172033");
    fill(x + 13, y + 16, 6, 3, "#131b2e");
    const led = ledColor(station.status);
    fill(x + 29, y + 9.4, 1.6, 1.6, led);
    if (station.id === selectedId) {
      ctx.strokeStyle = station.color;
      ctx.lineWidth = Math.max(1, unit * 0.35);
      ctx.strokeRect(Math.round((x - 2) * unit), Math.round((y - 2) * unit), Math.round(38 * unit), Math.round(24 * unit));
    }
    crew(fill, x + 11, y + 8.5 + bob, station, blink);
    if (running && station.text) bubble(fill, ctx, station, unit);
  }
}

function wallCandles(fill: (x: number, y: number, w: number, h: number, color: string) => void, candles: Candle[]) {
  const slice = candles.slice(-40);
  if (slice.length < 2) return;
  const low = Math.min(...slice.map((candle) => candle.low));
  const high = Math.max(...slice.map((candle) => candle.high));
  const span = high - low || 1;
  const yOf = (value: number) => 23 - ((value - low) / span) * 15;
  slice.forEach((candle, index) => {
    const x = 30 + index * (56 / slice.length);
    const color = candle.close >= candle.open ? "#10b981" : "#f43f5e";
    fill(x + 0.35, yOf(candle.high), 0.4, Math.max(0.4, yOf(candle.low) - yOf(candle.high)), color);
    fill(x, Math.min(yOf(candle.open), yOf(candle.close)), Math.max(0.7, 40 / slice.length), Math.max(0.6, Math.abs(yOf(candle.open) - yOf(candle.close))), color);
  });
}

function monitor(
  fill: (x: number, y: number, w: number, h: number, color: string) => void,
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  color: string,
  unit: number,
) {
  fill(x, y, 9, 7, "#080d1a");
  fill(x, y, 9, 0.5, color);
  ctx.strokeStyle = "#1e293b";
  ctx.lineWidth = Math.max(1, unit * 0.2);
  ctx.beginPath();
  ctx.moveTo((x + 1.2) * unit, (y + 5.2) * unit);
  ctx.lineTo((x + 7.4) * unit, (y + 5.2) * unit);
  ctx.stroke();
}

function plant(fill: (x: number, y: number, w: number, h: number, color: string) => void, x: number, y: number) {
  fill(x, y + 5, 5, 4, "#6b3f2a");
  fill(x + 1, y + 4, 3, 1, "#8a5a3c");
  fill(x + 1, y, 1, 5, "#10b981");
  fill(x + 3, y + 1, 1, 4, "#10b981");
  fill(x + 2, y - 1, 1, 5, "#34d399");
}

function crew(
  fill: (x: number, y: number, w: number, h: number, color: string) => void,
  x: number,
  y: number,
  station: StationView,
  blink: boolean,
) {
  fill(x + 1, y, 8, 1, station.color);
  fill(x, y + 1, 10, 7, station.color);
  fill(x + 1, y + 8, 8, 1, station.color);
  fill(x + 2, y + 3, 2.2, 2.4, "#fff");
  fill(x + 5.8, y + 3, 2.2, 2.4, "#fff");
  fill(x + 3, y + (blink ? 4.5 : 3.8), 1.2, blink ? 0.5 : 1.4, "#0f172a");
  fill(x + 6.6, y + (blink ? 4.5 : 3.8), 1.2, blink ? 0.5 : 1.4, "#0f172a");
  if (station.id === "atlas") fill(x + 1, y + 2.4, 8, 1.8, "#38bdf899");
  else if (station.id === "risk") {
    fill(x, y - 1.5, 10, 2, "#facc15");
    fill(x + 3, y - 2.5, 4, 1, "#facc15");
  } else if (station.id === "commander") fill(x + 3, y - 1.6, 4, 1.6, "#fbbf24");
  else if (station.id === "vantage") fill(x + 3, y - 2.6, 4, 2.6, station.color);
  else fill(x + 4, y - 1.5, 2, 1.5, "#fff");
}

function bubble(
  fill: (x: number, y: number, w: number, h: number, color: string) => void,
  ctx: CanvasRenderingContext2D,
  station: StationView,
  unit: number,
) {
  const message = station.text.slice(0, 24);
  ctx.font = `${Math.max(8, Math.round(2 * unit))}px Inter, sans-serif`;
  ctx.textAlign = "left";
  const width = ctx.measureText(message).width / unit + 3;
  const x = Math.min(118 - width, Math.max(2, station.x - width / 2));
  const y = station.y - 7;
  fill(x, y, width, 4.2, "#f1f5f9");
  fill(station.x - 0.6, y + 4.2, 1.2, 1.4, "#f1f5f9");
  ctx.fillStyle = "#060911";
  ctx.fillText(message, (x + 1.5) * unit, (y + 3) * unit);
}

function ledColor(status: string): string {
  if (status === "RUNNING") return "#f59e0b";
  if (status === "DONE" || status === "OPEN" || status === "TP1_HIT" || status.startsWith("CLOSED")) return "#10b981";
  if (status === "FAILED" || status === "REJECTED" || status === "INVALIDATED") return "#f43f5e";
  if (status === "NO NEWS" || status === "UNAVAILABLE" || status === "HELD" || status === "EXPIRED" || status === "LOADING") return "#f59e0b";
  return "#334155";
}
