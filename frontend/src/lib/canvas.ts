// Canvas renderers ported from the prototype (drawEq, drawCh, drawFloor). They only draw data passed in.
import { f } from "./format";

type Ctx = CanvasRenderingContext2D;

function draw(c: HTMLCanvasElement | null, fn: (g: Ctx, w: number, h: number) => void) {
  if (!c) return;
  const g = c.getContext("2d");
  if (!g) return;
  const d = window.devicePixelRatio || 1,
    w = c.clientWidth,
    h = c.clientHeight;
  c.width = w * d;
  c.height = h * d;
  g.scale(d, d);
  fn(g, w, h);
}

function empty(g: Ctx, w: number, h: number, msg: string) {
  g.fillStyle = "#64748b";
  g.font = "600 11px JetBrains Mono,monospace";
  g.textAlign = "center";
  g.fillText(msg, w / 2, h / 2);
  g.textAlign = "left";
}

/** Area series (prototype equity-curve style) for real counts / R:R values. */
export function drawSeries(c: HTMLCanvasElement | null, pts: number[], label: string, emptyMsg: string, ref?: number) {
  draw(c, (g, w, h) => {
    if (pts.length < 2) return empty(g, w, h, emptyMsg);
    const all = ref === undefined ? pts : [...pts, ref];
    const span = Math.max(...all) - Math.min(...all) || 1;
    const lo = Math.min(...all) - span * 0.12,
      hi = Math.max(...all) + span * 0.12;
    const X = (i: number) => 14 + (i / (pts.length - 1)) * (w - 28);
    const Y = (v: number) => h - 18 - ((v - lo) / (hi - lo)) * (h - 36);
    g.strokeStyle = "#141e33";
    g.lineWidth = 1;
    for (let i = 0; i < 4; i++) {
      const y = 18 + (i * (h - 36)) / 3;
      g.beginPath();
      g.moveTo(14, y);
      g.lineTo(w - 14, y);
      g.stroke();
    }
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "rgba(59,130,246,0.28)");
    grad.addColorStop(1, "rgba(59,130,246,0.0)");
    g.fillStyle = grad;
    g.beginPath();
    pts.forEach((v, i) => (i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))));
    g.lineTo(X(pts.length - 1), h - 18);
    g.lineTo(X(0), h - 18);
    g.closePath();
    g.fill();
    if (ref !== undefined) {
      g.strokeStyle = "#f59e0b";
      g.setLineDash([5, 4]);
      g.beginPath();
      g.moveTo(14, Y(ref));
      g.lineTo(w - 14, Y(ref));
      g.stroke();
      g.setLineDash([]);
    }
    g.strokeStyle = "#3b82f6";
    g.lineWidth = 2.2;
    g.shadowColor = "#3b82f6";
    g.shadowBlur = 10;
    g.beginPath();
    pts.forEach((v, i) => (i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))));
    g.stroke();
    g.shadowBlur = 0;
    g.fillStyle = "#94a3b8";
    g.font = "600 11px JetBrains Mono,monospace";
    g.fillText(label, 14, 14);
  });
}

export interface Level {
  t: string;
  v: number;
  k: string;
}

/** Candles + horizontal levels (LAST / ENTRY / SL / TP) like the prototype's drawCh. */
export function drawCandles(c: HTMLCanvasElement | null, bars: number[][], levels: Level[], dp: number) {
  draw(c, (g, w, h) => {
    if (!bars.length) return empty(g, w, h, "No candles stored yet for this symbol");
    const lv = levels.map((l) => l.v);
    let lo = Math.min(...bars.map((a) => a[2]), ...lv),
      hi = Math.max(...bars.map((a) => a[1]), ...lv);
    const pd = (hi - lo) * 0.08;
    lo -= pd;
    hi += pd;
    const Y = (v: number) => h - 16 - ((v - lo) / (hi - lo || 1)) * (h - 32),
      cw = (w - 72) / bars.length;
    g.font = "10px JetBrains Mono,monospace";
    for (let i = 0; i < 5; i++) {
      const v = lo + ((hi - lo) * i) / 4,
        y = Y(v);
      g.strokeStyle = "#131c31";
      g.beginPath();
      g.moveTo(0, y);
      g.lineTo(w - 68, y);
      g.stroke();
      g.fillStyle = "#64748b";
      g.fillText(f(v, dp), w - 65, y + 3);
    }
    bars.forEach((a, i) => {
      const X = i * cw + cw / 2,
        k = a[3] >= a[0] ? "#10b981" : "#f43f5e";
      g.strokeStyle = g.fillStyle = k;
      g.beginPath();
      g.moveTo(X, Y(a[1]));
      g.lineTo(X, Y(a[2]));
      g.stroke();
      g.fillRect(X - cw * 0.34, Math.min(Y(a[0]), Y(a[3])), cw * 0.68, Math.max(1.5, Math.abs(Y(a[0]) - Y(a[3]))));
    });
    levels.forEach(({ t, v, k }) => {
      const y = Y(v);
      g.strokeStyle = k;
      g.setLineDash([5, 4]);
      g.beginPath();
      g.moveTo(0, y);
      g.lineTo(w - 68, y);
      g.stroke();
      g.setLineDash([]);
      g.fillStyle = k;
      g.fillRect(w - 68, y - 7, 66, 14);
      g.fillStyle = "#060911";
      g.font = "bold 9px JetBrains Mono,monospace";
      g.fillText(`${t} ${f(v, dp)}`, w - 65, y + 3);
    });
  });
}

export interface Station {
  n: string;
  tag: string;
  role: string;
  c: string;
  x: number;
  y: number;
  ag?: boolean;
  s: string;
}

export interface StationState {
  st: string;
  txt: string;
  at?: number;
}

function plant(r: (x: number, y: number, w: number, h: number, k: string) => void, x: number, y: number) {
  r(x, y + 5, 5, 4, "#6b3f2a");
  r(x + 1, y + 4, 3, 1, "#8a5a3c");
  r(x + 1, y, 1, 5, "#10b981");
  r(x + 3, y + 1, 1, 4, "#10b981");
  r(x + 2, y - 1, 1, 5, "#34d399");
  r(x - 1, y + 2, 2, 1, "#34d399");
  r(x + 4, y + 2, 2, 1, "#34d399");
}

export interface FloorData {
  sym: string;
  bars: Record<string, number[][]>;
  symbols: string[];
  stations: Station[];
  state: (s: Station) => StationState;
  headline: string;
}

/** The pixel trading floor from the prototype; monitors draw real stored candles, LEDs real agent states. */
export function drawFloor(c: HTMLCanvasElement | null, d: FloorData, t: number) {
  if (!c || !c.parentElement) return;
  const W = c.parentElement.clientWidth - 28;
  if (W < 100) return;
  const dpr = window.devicePixelRatio || 1,
    u = W / 120,
    H = Math.round(112 * u);
  if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) {
    c.width = Math.round(W * dpr);
    c.height = Math.round(H * dpr);
    c.style.width = W + "px";
    c.style.height = H + "px";
  }
  const g = c.getContext("2d");
  if (!g) return;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.imageSmoothingEnabled = false;
  const r = (x: number, y: number, w: number, h: number, k: string) => {
    g.fillStyle = k;
    g.fillRect(Math.round(x * u), Math.round(y * u), Math.ceil(w * u), Math.ceil(h * u));
  };
  const fs = (n: number) => Math.round(n * u) + "px ";

  r(0, 0, 120, 30, "#0c1226");
  for (let i = 0; i < 120; i += 8) r(i, 0, 0.4, 30, "#141e3d");
  r(0, 29, 120, 1.2, "#3b82f6");
  r(0, 30.2, 120, 0.6, "#22d3ee");
  for (let y = 31; y < 112; y += 6) for (let x = 0; x < 120; x += 6) r(x, y, 6, 6, ((x + y) / 6) % 2 ? "#111833" : "#0e142b");
  [5, 104].forEach((x) => {
    r(x, 4, 12, 20, "#151f42");
    r(x, 4, 12, 1, "#3b82f6");
    r(x + 3, 10, 6, 6, "#e2e8f0");
    r(x + 4, 11, 4, 4, "#3b82f6");
  });

  r(28, 3, 64, 22, "#070b14");
  r(28, 3, 64, 0.8, "#22d3ee");
  const Hs = (d.bars[d.sym] ?? []).slice(-40);
  if (Hs.length) {
    const lo = Math.min(...Hs.map((a) => a[2])),
      hi = Math.max(...Hs.map((a) => a[1])),
      Y = (v: number) => 23 - ((v - lo) / (hi - lo || 1)) * 15;
    Hs.forEach((a, i) => {
      const x = 30 + i * 1.5,
        k = a[3] >= a[0] ? "#10b981" : "#f43f5e";
      r(x + 0.4, Y(a[1]), 0.4, Math.max(0.4, Y(a[2]) - Y(a[1])), k);
      r(x, Math.min(Y(a[0]), Y(a[3])), 1, Math.max(0.6, Math.abs(Y(a[0]) - Y(a[3]))), k);
    });
  }
  g.fillStyle = "#94a3b8";
  g.font = fs(2.3) + "JetBrains Mono,monospace";
  g.textAlign = "left";
  g.fillText(d.sym + " H1 · LIVE", 30 * u, 6 * u);
  g.textAlign = "center";
  g.fillStyle = "#22d3ee";
  g.fillText(d.headline, 60 * u, 27.8 * u);

  plant(r, 2, 24);
  plant(r, 113, 24);
  plant(r, 2, 100);
  plant(r, 113, 100);

  d.stations.forEach((s) => {
    const z = d.state(s),
      run = z.st === "RUNNING",
      bob = run ? Math.sin(t / 110) * 0.8 : Math.sin(t / 700 + s.x) * 0.25,
      x = s.x - 16,
      y = s.y;
    const mon = (mx: number, sy: string) => {
      r(mx, y, 9, 7, "#080d1a");
      r(mx, y, 9, 0.5, s.c);
      const A2 = (d.bars[sy] ?? []).slice(-14);
      if (A2.length < 2) return;
      const l = Math.min(...A2.map((a) => a[3])),
        h = Math.max(...A2.map((a) => a[3]));
      g.strokeStyle = run ? s.c : "#3b82f6";
      g.lineWidth = Math.max(1, u * 0.35);
      g.beginPath();
      A2.forEach((a, i) => {
        const X = (mx + 1 + (i * 7) / 13) * u,
          Yy = (y + 5.8 - ((a[3] - l) / (h - l || 1)) * 4) * u;
        if (i) g.lineTo(X, Yy);
        else g.moveTo(X, Yy);
      });
      g.stroke();
    };
    mon(x, s.s);
    const n = d.symbols.length || 1;
    mon(x + 23, d.symbols[(d.symbols.indexOf(s.s) + 2) % n] ?? s.s);
    r(x + 10, y - 1, 12, 8, "#080d1a");
    r(x + 10, y - 1, 12, 0.6, run ? s.c : "#334155");
    if (run) {
      g.shadowColor = s.c;
      g.shadowBlur = u * 3;
    }
    g.fillStyle = run ? s.c : "#94a3b8";
    g.font = "bold " + fs(2.2) + "JetBrains Mono,monospace";
    g.textAlign = "center";
    g.fillText(s.n.split(" ")[0], (x + 16) * u, (y + 4.2) * u);
    g.shadowBlur = 0;

    r(x - 1, y + 8, 34, 6, "#1e293b");
    r(x - 1, y + 8, 34, 0.8, "#334155");
    r(x + 1, y + 14, 5, 6, "#172033");
    r(x + 26, y + 14, 5, 6, "#172033");
    r(x + 13, y + 16, 6, 3, "#131b2e");
    r(x + 15, y + 19, 2, 3, "#131b2e");
    r(x + 11, y + 22, 10, 1, "#131b2e");
    r(x + 29, y + 9.4, 1.6, 1.6, z.st === "RUNNING" ? "#f59e0b" : z.st === "DONE" ? "#10b981" : z.st === "FAILED" ? "#f43f5e" : "#334155");

    const sx = x + 11,
      sy = y + 8.5 + bob,
      bl = t % 3000 < 150;
    r(sx + 1, sy, 8, 1, s.c);
    r(sx, sy + 1, 10, 7, s.c);
    r(sx + 1, sy + 8, 8, 1, s.c);
    r(sx + 2, sy + 3, 2.2, 2.4, "#fff");
    r(sx + 5.8, sy + 3, 2.2, 2.4, "#fff");
    r(sx + 3, sy + (bl ? 4.5 : 3.8), 1.2, bl ? 0.5 : 1.4, "#0f172a");
    r(sx + 6.6, sy + (bl ? 4.5 : 3.8), 1.2, bl ? 0.5 : 1.4, "#0f172a");

    if (s.n === "ATLAS") r(sx + 1, sy + 2.4, 8, 1.8, "#38bdf899");
    else if (s.n === "RISK ENGINE") {
      r(sx, sy - 1.5, 10, 2, "#facc15");
      r(sx + 3, sy - 2.5, 4, 1, "#facc15");
    } else if (s.n === "COMMANDER") r(sx + 3, sy - 1.6, 4, 1.6, "#fbbf24");
    else if (s.n === "VANTAGE") r(sx + 3, sy - 2.6, 4, 2.6, s.c);
    else r(sx + 4, sy - 1.5, 2, 1.5, "#fff");

    if (run || (z.at && Date.now() - z.at < 5000)) {
      const m = run ? "analyzing…" : (z.txt || "").slice(0, 24);
      g.font = fs(2.0) + "Inter,sans-serif";
      g.textAlign = "left";
      const w2 = g.measureText(m).width / u + 3,
        bx = Math.min(118 - w2, Math.max(2, s.x - w2 / 2)),
        by = y - 7;
      r(bx, by, w2, 4.2, "#f1f5f9");
      r(s.x - 0.6, by + 4.2, 1.2, 1.4, "#f1f5f9");
      g.fillStyle = "#060911";
      g.fillText(m, (bx + 1.5) * u, (by + 3) * u);
    }
  });

  const cm = d.stations[2];
  d.stations.forEach((s) => {
    if (s !== cm && s.ag && d.state(s).st === "RUNNING") {
      const k = (t / 700 + s.x / 50) % 1;
      r(cm.x + (s.x - cm.x) * k, cm.y + 10 + (s.y - cm.y) * k, 1.6, 1.6, s.c);
    }
  });
}
