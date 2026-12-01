import { useEffect, useRef } from "react";
import { formatPrice, formatR } from "./format";
import type { Candle } from "./types";

export type ChartLevel = { name: string; value: number; color: string };

export function EquityChart({ points }: { points: { equity_r: number }[] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const draw = () => paintEquity(canvas, points);
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas.parentElement ?? canvas);
    return () => observer.disconnect();
  }, [points]);
  return <canvas ref={ref} className="chart" role="img" aria-label="Paper equity in R" />;
}

export function CandleChart({ candles, levels }: { candles: Candle[]; levels: ChartLevel[] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const draw = () => paintCandles(canvas, candles, levels);
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas.parentElement ?? canvas);
    return () => observer.disconnect();
  }, [candles, levels]);
  return <canvas ref={ref} className="chart" role="img" aria-label="Stored candles with signal levels" />;
}

function fit(canvas: HTMLCanvasElement): { ctx: CanvasRenderingContext2D; width: number; height: number } | null {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width < 10 || height < 10) return null;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const nextWidth = Math.round(width * dpr);
  const nextHeight = Math.round(height * dpr);
  if (canvas.width !== nextWidth || canvas.height !== nextHeight) {
    canvas.width = nextWidth;
    canvas.height = nextHeight;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return { ctx, width, height };
}

function paintEquity(canvas: HTMLCanvasElement, points: { equity_r: number }[]) {
  const fitted = fit(canvas);
  if (!fitted || points.length === 0) return;
  const { ctx, width, height } = fitted;
  const values = points.map((point) => point.equity_r);
  const low = Math.min(...values, 0);
  const high = Math.max(...values, 0);
  const span = high - low || 1;
  const left = 14;
  const right = width - 14;
  const top = 22;
  const bottom = height - 16;
  const xOf = (index: number) => (points.length === 1 ? (left + right) / 2 : left + (index / (points.length - 1)) * (right - left));
  const yOf = (value: number) => bottom - ((value - low) / span) * (bottom - top);

  ctx.strokeStyle = "#141e33";
  ctx.lineWidth = 1;
  for (let row = 0; row < 4; row += 1) {
    const y = top + (row * (bottom - top)) / 3;
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
  }

  const gradient = ctx.createLinearGradient(0, top, 0, bottom);
  gradient.addColorStop(0, "rgba(59,130,246,0.28)");
  gradient.addColorStop(1, "rgba(59,130,246,0)");
  ctx.beginPath();
  values.forEach((value, index) => {
    const x = xOf(index);
    const y = yOf(value);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(xOf(values.length - 1), bottom);
  ctx.lineTo(xOf(0), bottom);
  ctx.closePath();
  ctx.fillStyle = gradient;
  ctx.fill();

  ctx.beginPath();
  ctx.strokeStyle = "#3b82f6";
  ctx.lineWidth = 2;
  values.forEach((value, index) => {
    const x = xOf(index);
    const y = yOf(value);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.fillStyle = "#94a3b8";
  ctx.font = "600 11px JetBrains Mono, ui-monospace, monospace";
  ctx.textAlign = "left";
  ctx.fillText(`EQUITY ${formatR(values[values.length - 1] ?? 0)}`, left, 14);
}

function paintCandles(canvas: HTMLCanvasElement, candles: Candle[], levels: ChartLevel[]) {
  const fitted = fit(canvas);
  if (!fitted || candles.length < 2) return;
  const { ctx, width, height } = fitted;
  const marks = levels.filter((level) => Number.isFinite(level.value));
  let low = Math.min(...candles.map((candle) => candle.low), ...marks.map((level) => level.value));
  let high = Math.max(...candles.map((candle) => candle.high), ...marks.map((level) => level.value));
  if (!Number.isFinite(low) || !Number.isFinite(high)) return;
  const pad = (high - low) * 0.08 || 1;
  low -= pad;
  high += pad;
  const span = high - low || 1;
  const plotRight = Math.max(40, width - 78);
  const top = 12;
  const bottom = height - 16;
  const yOf = (value: number) => bottom - ((value - low) / span) * (bottom - top);
  const slot = plotRight / candles.length;

  ctx.font = "10px JetBrains Mono, ui-monospace, monospace";
  ctx.textAlign = "left";
  for (let row = 0; row < 5; row += 1) {
    const value = low + (span * row) / 4;
    const y = yOf(value);
    ctx.strokeStyle = "#131c31";
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(plotRight, y);
    ctx.stroke();
    ctx.fillStyle = "#64748b";
    ctx.fillText(formatPrice(value), plotRight + 6, y + 3);
  }

  candles.forEach((candle, index) => {
    const x = index * slot + slot / 2;
    const up = candle.close >= candle.open;
    const color = up ? "#10b981" : "#f43f5e";
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(x, yOf(candle.high));
    ctx.lineTo(x, yOf(candle.low));
    ctx.stroke();
    const bodyTop = Math.min(yOf(candle.open), yOf(candle.close));
    ctx.fillRect(x - slot * 0.28, bodyTop, Math.max(1.5, slot * 0.56), Math.max(1.5, Math.abs(yOf(candle.open) - yOf(candle.close))));
  });

  for (const level of marks) {
    const y = yOf(level.value);
    ctx.strokeStyle = level.color;
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(plotRight, y);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = level.color;
    ctx.fillRect(plotRight, y - 7, width - plotRight, 14);
    ctx.fillStyle = "#060911";
    ctx.font = "bold 9px JetBrains Mono, ui-monospace, monospace";
    ctx.fillText(`${level.name} ${formatPrice(level.value)}`, plotRight + 4, y + 3);
  }
}
