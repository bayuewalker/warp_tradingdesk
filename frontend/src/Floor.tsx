import { useEffect, useRef } from "react";
import type { Candle } from "./types";

export type FloorRole = {
  id: string;
  name: string;
  role: string;
  color: string;
  rx: number;
  ry: number;
  reported: boolean;
};

export function TradingFloor({
  roles,
  candles,
  symbol,
  selectedId,
  onSelect,
}: {
  roles: FloorRole[];
  candles: Candle[];
  symbol: string;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const rolesRef = useRef(roles);
  const candlesRef = useRef(candles);
  const symbolRef = useRef(symbol);
  const selectedRef = useRef(selectedId);
  rolesRef.current = roles;
  candlesRef.current = candles;
  symbolRef.current = symbol;
  selectedRef.current = selectedId;

  useEffect(() => {
    const node = canvas.current;
    if (!node) return;
    let frame = 0;
    let stop = false;
    const draw = () => {
      if (stop) return;
      frame += 1;
      paint(node, rolesRef.current, candlesRef.current, symbolRef.current, selectedRef.current, frame);
      window.requestAnimationFrame(draw);
    };
    draw();
    const onResize = () => paint(node, rolesRef.current, candlesRef.current, symbolRef.current, selectedRef.current, frame);
    window.addEventListener("resize", onResize);
    return () => {
      stop = true;
      window.removeEventListener("resize", onResize);
    };
  }, []);

  return (
    <canvas
      ref={canvas}
      className="floor-canvas"
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        const x = (event.clientX - rect.left) / rect.width;
        const y = (event.clientY - rect.top) / rect.height;
        let closest = "";
        let best = 0.14;
        for (const role of roles) {
          const dist = Math.hypot(role.rx - x, role.ry - y);
          if (dist < best) {
            best = dist;
            closest = role.id;
          }
        }
        if (closest) onSelect(closest);
      }}
    />
  );
}

function paint(
  node: HTMLCanvasElement,
  roles: FloorRole[],
  candles: Candle[],
  symbol: string,
  selectedId: string,
  frame: number,
) {
  const width = node.clientWidth || node.parentElement?.clientWidth || 640;
  const height = Math.round(width * (width < 640 ? 0.86 : 0.56));
  const scale = Math.max(0.75, Math.min(1.45, width / 560));
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (node.width !== Math.round(width * dpr) || node.height !== Math.round(height * dpr)) {
    node.width = Math.round(width * dpr);
    node.height = Math.round(height * dpr);
    node.style.height = `${height}px`;
  }
  const ctx = node.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const wall = height * 0.29;
  fill(ctx, 0, 0, width, wall, "#121629");
  fill(ctx, 0, wall, width, height - wall, "#0d101d");
  ctx.strokeStyle = "#151b30";
  ctx.lineWidth = 1;
  const tile = Math.round(26 * scale);
  for (let x = 0; x < width; x += tile) {
    ctx.beginPath();
    ctx.moveTo(x, wall);
    ctx.lineTo(x, height);
    ctx.stroke();
  }
  for (let y = wall; y < height; y += tile) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  fill(ctx, 0, wall - 2, width, 3, "#3b82f6");
  fill(ctx, 0, wall + 1, width, 1, "#00f0ff");
  banner(ctx, width * 0.19, wall, scale);
  banner(ctx, width * 0.81, wall, scale);
  screen(ctx, width, wall, scale, candles, symbol);
  plant(ctx, width * 0.08, wall + 10 * scale, scale);
  plant(ctx, width * 0.92, wall + 10 * scale, scale);
  sofa(ctx, width * 0.5, height * 0.87, scale);
  rack(ctx, width * 0.93, height * 0.76, scale, frame);

  const ordered = [...roles].sort((a, b) => a.ry - b.ry);
  ctx.save();
  ctx.strokeStyle = "rgba(56, 189, 248, 0.14)";
  ctx.lineWidth = 1.5;
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ordered.forEach((role, index) => {
    const x = role.rx * width;
    const y = role.ry * height + 6 * scale;
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.restore();

  for (const role of ordered) workstation(ctx, role, width, height, scale, frame, role.id === selectedId);
}

function fill(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, color: string) {
  ctx.fillStyle = color;
  ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
}

function stroke(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, color: string) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.2;
  ctx.strokeRect(Math.round(x) + 0.5, Math.round(y) + 0.5, Math.round(w), Math.round(h));
}

function banner(ctx: CanvasRenderingContext2D, x: number, wall: number, scale: number) {
  const w = 28 * scale;
  const h = wall * 0.68;
  const y = wall * 0.14;
  fill(ctx, x - w / 2, y, w, h, "#0b0f1d");
  stroke(ctx, x - w / 2, y, w, h, "#38bdf8");
  ctx.fillStyle = "#00f0ff";
  ctx.font = `700 ${Math.max(8, Math.round(9 * scale))}px "JetBrains Mono", monospace`;
  ctx.textAlign = "center";
  ctx.fillText("W+", x, y + h * 0.58);
}

function screen(
  ctx: CanvasRenderingContext2D,
  width: number,
  wall: number,
  scale: number,
  candles: Candle[],
  symbol: string,
) {
  const w = width * 0.44;
  const h = wall * 0.76;
  const x = (width - w) / 2;
  const y = wall * 0.11;
  fill(ctx, x, y, w, h, "#070a12");
  stroke(ctx, x, y, w, h, "#475569");
  ctx.fillStyle = "#94a3b8";
  ctx.font = `${Math.max(9, Math.round(10 * scale))}px "JetBrains Mono", monospace`;
  ctx.textAlign = "left";
  ctx.fillText(symbol || "NO SIGNAL", x + 8, y + 14);
  if (candles.length < 2) {
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "center";
    ctx.fillText("No candles", x + w / 2, y + h * 0.62);
    return;
  }
  const min = Math.min(...candles.map((candle) => candle.low));
  const max = Math.max(...candles.map((candle) => candle.high));
  const span = Math.max(max - min, 1e-9);
  const pad = 6 * scale;
  const slot = (w - pad * 2) / candles.length;
  candles.forEach((candle, index) => {
    const left = x + pad + index * slot;
    const yOf = (price: number) => y + pad + (h - pad * 2) * (1 - (price - min) / span);
    const up = candle.close >= candle.open;
    const color = up ? "#22c55e" : "#ef4444";
    fill(ctx, left + slot * 0.4, yOf(candle.high), Math.max(1, slot * 0.2), Math.max(1, yOf(candle.low) - yOf(candle.high)), color);
    const top = Math.min(yOf(candle.open), yOf(candle.close));
    fill(ctx, left + slot * 0.15, top, Math.max(2, slot * 0.7), Math.max(2, Math.abs(yOf(candle.close) - yOf(candle.open))), color);
  });
}

function plant(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number) {
  fill(ctx, x - 8 * scale, y, 16 * scale, 12 * scale, "#5c3a21");
  fill(ctx, x - 10 * scale, y - 2 * scale, 20 * scale, 3 * scale, "#7c4d2b");
  fill(ctx, x - 11 * scale, y - 12 * scale, 8 * scale, 10 * scale, "#15803d");
  fill(ctx, x + 3 * scale, y - 11 * scale, 8 * scale, 9 * scale, "#16a34a");
  fill(ctx, x - 5 * scale, y - 18 * scale, 10 * scale, 14 * scale, "#22c55e");
}

function sofa(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number) {
  fill(ctx, x - 42 * scale, y - 14 * scale, 84 * scale, 24 * scale, "#161e31");
  fill(ctx, x - 24 * scale, y - 2 * scale, 48 * scale, 10 * scale, "#5c3317");
  stroke(ctx, x - 24 * scale, y - 2 * scale, 48 * scale, 10 * scale, "#3b1d0c");
  fill(ctx, x - 16 * scale, y - 11 * scale, 32 * scale, 6 * scale, "#334155");
}

function rack(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number, frame: number) {
  fill(ctx, x - 11 * scale, y, 22 * scale, 34 * scale, "#0f172a");
  stroke(ctx, x - 11 * scale, y, 22 * scale, 34 * scale, "#334155");
  for (let row = 0; row < 5; row += 1) {
    const on = ((frame >> 3) + row) % 3 !== 0;
    fill(ctx, x - 7 * scale, y + (4 + row * 6) * scale, 4 * scale, 2 * scale, on ? "#22c55e" : "#1e293b");
    fill(ctx, x + 1 * scale, y + (4 + row * 6) * scale, 5 * scale, 2 * scale, "#00f0ff");
  }
}

function workstation(
  ctx: CanvasRenderingContext2D,
  role: FloorRole,
  width: number,
  height: number,
  scale: number,
  frame: number,
  selected: boolean,
) {
  const x = role.rx * width;
  const y = role.ry * height;
  const bob = Math.sin(frame * 0.14 + role.rx * 10) * (1.8 * scale);
  if (selected) {
    ctx.save();
    ctx.beginPath();
    ctx.ellipse(x, y + 16 * scale, 28 * scale, 12 * scale, 0, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(0, 240, 255, 0.22)";
    ctx.fill();
    ctx.strokeStyle = role.color;
    ctx.stroke();
    ctx.restore();
  }
  if (role.id === "commander") executive(ctx, x, y, scale, bob);
  else if (role.id === "sentinel") vault(ctx, x, y, scale, bob);
  else if (role.id === "oracle") crawler(ctx, x, y, scale, bob);
  else standard(ctx, role, x, y, scale, frame, bob);
  label(ctx, role, x, y, scale);
}

function executive(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number, bob: number) {
  fill(ctx, x - 11 * scale, y - 18 * scale + bob * 0.4, 22 * scale, 18 * scale, "#451a03");
  stroke(ctx, x - 11 * scale, y - 18 * scale + bob * 0.4, 22 * scale, 18 * scale, "#78350f");
  fill(ctx, x - 8 * scale, y - 14 * scale + bob, 16 * scale, 13 * scale, "#f8fafc");
  fill(ctx, x - 6 * scale, y - 10 * scale + bob, 12 * scale, 5 * scale, "#0f172a");
  fill(ctx, x - 4 * scale, y - 9 * scale + bob, 3 * scale, 3 * scale, "#fbbf24");
  fill(ctx, x + 1 * scale, y - 9 * scale + bob, 3 * scale, 3 * scale, "#fbbf24");
  fill(ctx, x - 32 * scale, y - 1 * scale, 64 * scale, 18 * scale, "#332219");
  fill(ctx, x - 32 * scale, y - 1 * scale, 64 * scale, 4 * scale, "#573b2c");
  fill(ctx, x + 18 * scale, y - 7 * scale, 6 * scale, 5 * scale, "#fbbf24");
  fill(ctx, x - 8 * scale, y + 2 * scale, 12 * scale, 7 * scale, "#e2e8f0");
}

function vault(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number, bob: number) {
  fill(ctx, x - 26 * scale, y - 2 * scale, 52 * scale, 16 * scale, "#1e293b");
  stroke(ctx, x - 26 * scale, y - 2 * scale, 52 * scale, 16 * scale, "#334155");
  fill(ctx, x - 22 * scale, y - 15 * scale, 16 * scale, 14 * scale, "#475569");
  stroke(ctx, x - 22 * scale, y - 15 * scale, 16 * scale, 14 * scale, "#94a3b8");
  fill(ctx, x - 16 * scale, y - 10 * scale, 4 * scale, 4 * scale, "#fb7185");
  fill(ctx, x + 2 * scale, y - 14 * scale + bob, 14 * scale, 12 * scale, "#fb923c");
  fill(ctx, x + 4 * scale, y - 10 * scale + bob, 10 * scale, 4 * scale, "#090b10");
  fill(ctx, x + 6 * scale, y - 9 * scale + bob, 2 * scale, 2 * scale, "#fef08a");
  fill(ctx, x + 10 * scale, y - 9 * scale + bob, 2 * scale, 2 * scale, "#fef08a");
}

function crawler(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number, bob: number) {
  fill(ctx, x - 16 * scale, y - 16 * scale, 12 * scale, 3 * scale, "#94a3b8");
  fill(ctx, x - 11 * scale, y - 13 * scale, 3 * scale, 11 * scale, "#64748b");
  fill(ctx, x + 14 * scale, y - 18 * scale, 6 * scale, 16 * scale, "#cbd5e1");
  fill(ctx, x + 15 * scale, y - 21 * scale, 4 * scale, 3 * scale, "#c084fc");
  fill(ctx, x - 6 * scale, y - 12 * scale + bob, 14 * scale, 12 * scale, "#a855f7");
  fill(ctx, x - 4 * scale, y - 8 * scale + bob, 10 * scale, 4 * scale, "#090b10");
  fill(ctx, x - 2 * scale, y - 7 * scale + bob, 2 * scale, 2 * scale, "#e9d5ff");
  fill(ctx, x + 2 * scale, y - 7 * scale + bob, 2 * scale, 2 * scale, "#e9d5ff");
}

function standard(
  ctx: CanvasRenderingContext2D,
  role: FloorRole,
  x: number,
  y: number,
  scale: number,
  frame: number,
  bob: number,
) {
  fill(ctx, x - 28 * scale, y - 4 * scale, 56 * scale, 16 * scale, "#1e2436");
  fill(ctx, x - 28 * scale, y - 4 * scale, 56 * scale, 3 * scale, "#334155");
  stroke(ctx, x - 28 * scale, y - 4 * scale, 56 * scale, 16 * scale, "#0f172a");
  [-22, -8, 8].forEach((offset, index) => {
    fill(ctx, x + offset * scale, y - 17 * scale, 14 * scale, 11 * scale, "#090d16");
    stroke(ctx, x + offset * scale, y - 17 * scale, 14 * scale, 11 * scale, "#475569");
    const wave = ((frame + index * 9) % 10) + 2;
    fill(ctx, x + (offset + 2) * scale, y - 13 * scale, wave * scale, 2 * scale, role.color);
    fill(ctx, x + (offset + 2) * scale, y - 10 * scale, (10 - wave * 0.5) * scale, 1.5 * scale, "#38bdf8");
  });
  fill(ctx, x - 8 * scale, y - 3 * scale + bob, 16 * scale, 13 * scale, role.color);
  stroke(ctx, x - 8 * scale, y - 3 * scale + bob, 16 * scale, 13 * scale, "#090b10");
  fill(ctx, x - 6 * scale, y + 1 * scale + bob, 12 * scale, 4 * scale, "#090b10");
  fill(ctx, x - 4 * scale, y + 2 * scale + bob, 2.5 * scale, 2 * scale, "#ffffff");
  fill(ctx, x + 1.5 * scale, y + 2 * scale + bob, 2.5 * scale, 2 * scale, "#ffffff");
  fill(ctx, x - 5 * scale, y + 11 * scale, 10 * scale, 4 * scale, "#0f172a");
}

function label(ctx: CanvasRenderingContext2D, role: FloorRole, x: number, y: number, scale: number) {
  ctx.font = `700 ${Math.max(8, Math.round(7.5 * scale))}px "JetBrains Mono", monospace`;
  ctx.textAlign = "center";
  const textW = ctx.measureText(role.name).width + 8;
  const labelY = y - 22 * scale;
  fill(ctx, x - textW / 2, labelY - 8 * scale, textW, 10 * scale, "rgba(9, 11, 16, 0.88)");
  ctx.fillStyle = role.color;
  ctx.fillText(role.name, x, labelY);
}
