import type { Candle } from './types';

const last = <T,>(a: T[]): T => a[a.length - 1];

export function sma(values: number[], period: number): number[] {
  const out: number[] = new Array(values.length).fill(NaN);
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= period) sum -= values[i - period];
    if (i >= period - 1) out[i] = sum / period;
  }
  return out;
}

export function ema(values: number[], period: number): number[] {
  const out: number[] = new Array(values.length).fill(NaN);
  if (values.length < period) return out;
  const k = 2 / (period + 1);
  let prev = values.slice(0, period).reduce((a, b) => a + b, 0) / period;
  out[period - 1] = prev;
  for (let i = period; i < values.length; i++) {
    prev = values[i] * k + prev * (1 - k);
    out[i] = prev;
  }
  return out;
}

/** Wilder's RSI */
export function rsi(closes: number[], period = 14): number[] {
  const out: number[] = new Array(closes.length).fill(NaN);
  if (closes.length <= period) return out;
  let gain = 0;
  let loss = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    if (d >= 0) gain += d;
    else loss -= d;
  }
  gain /= period;
  loss /= period;
  out[period] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
  for (let i = period + 1; i < closes.length; i++) {
    const d = closes[i] - closes[i - 1];
    gain = (gain * (period - 1) + Math.max(d, 0)) / period;
    loss = (loss * (period - 1) + Math.max(-d, 0)) / period;
    out[i] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
  }
  return out;
}

export function macd(closes: number[], fast = 12, slow = 26, signal = 9) {
  const ef = ema(closes, fast);
  const es = ema(closes, slow);
  const line = closes.map((_, i) => ef[i] - es[i]);
  const start = line.findIndex((v) => !Number.isNaN(v));
  const sig: number[] = new Array(closes.length).fill(NaN);
  if (start >= 0) {
    const e = ema(line.slice(start), signal);
    e.forEach((v, i) => (sig[start + i] = v));
  }
  const hist = line.map((v, i) => v - sig[i]);
  return { line, signal: sig, hist };
}

export function bollinger(closes: number[], period = 20, mult = 2) {
  const mid = sma(closes, period);
  const upper: number[] = [];
  const lower: number[] = [];
  for (let i = 0; i < closes.length; i++) {
    if (i < period - 1) {
      upper.push(NaN);
      lower.push(NaN);
      continue;
    }
    const slice = closes.slice(i - period + 1, i + 1);
    const sd = stdev(slice);
    upper.push(mid[i] + mult * sd);
    lower.push(mid[i] - mult * sd);
  }
  return { mid, upper, lower };
}

export function trueRange(c: Candle[]): number[] {
  return c.map((k, i) =>
    i === 0 ? k.h - k.l : Math.max(k.h - k.l, Math.abs(k.h - c[i - 1].c), Math.abs(k.l - c[i - 1].c)),
  );
}

/** Wilder's ATR */
export function atr(c: Candle[], period = 14): number[] {
  const tr = trueRange(c);
  const out: number[] = new Array(c.length).fill(NaN);
  if (c.length < period) return out;
  let prev = tr.slice(0, period).reduce((a, b) => a + b, 0) / period;
  out[period - 1] = prev;
  for (let i = period; i < c.length; i++) {
    prev = (prev * (period - 1) + tr[i]) / period;
    out[i] = prev;
  }
  return out;
}

export function stochastic(c: Candle[], period = 14, smooth = 3) {
  const k: number[] = c.map((_, i) => {
    if (i < period - 1) return NaN;
    const win = c.slice(i - period + 1, i + 1);
    const hh = Math.max(...win.map((x) => x.h));
    const ll = Math.min(...win.map((x) => x.l));
    return hh === ll ? 50 : ((c[i].c - ll) / (hh - ll)) * 100;
  });
  const d = sma(k.map((v) => (Number.isNaN(v) ? 0 : v)), smooth).map((v, i) => (i < period + smooth - 2 ? NaN : v));
  return { k, d };
}

/** ADX with +DI / -DI (Wilder) */
export function adx(c: Candle[], period = 14) {
  const n = c.length;
  const plusDI: number[] = new Array(n).fill(NaN);
  const minusDI: number[] = new Array(n).fill(NaN);
  const adxOut: number[] = new Array(n).fill(NaN);
  if (n < period * 2 + 1) return { adx: adxOut, plusDI, minusDI };
  const tr = trueRange(c);
  const pdm: number[] = [0];
  const mdm: number[] = [0];
  for (let i = 1; i < n; i++) {
    const up = c[i].h - c[i - 1].h;
    const down = c[i - 1].l - c[i].l;
    pdm.push(up > down && up > 0 ? up : 0);
    mdm.push(down > up && down > 0 ? down : 0);
  }
  let trS = 0, pS = 0, mS = 0;
  for (let i = 1; i <= period; i++) {
    trS += tr[i];
    pS += pdm[i];
    mS += mdm[i];
  }
  const dx: number[] = new Array(n).fill(NaN);
  for (let i = period; i < n; i++) {
    if (i > period) {
      trS = trS - trS / period + tr[i];
      pS = pS - pS / period + pdm[i];
      mS = mS - mS / period + mdm[i];
    }
    const p = trS === 0 ? 0 : (100 * pS) / trS;
    const m = trS === 0 ? 0 : (100 * mS) / trS;
    plusDI[i] = p;
    minusDI[i] = m;
    dx[i] = p + m === 0 ? 0 : (100 * Math.abs(p - m)) / (p + m);
  }
  let a = 0;
  for (let i = period; i < period * 2; i++) a += dx[i];
  a /= period;
  adxOut[period * 2 - 1] = a;
  for (let i = period * 2; i < n; i++) {
    a = (a * (period - 1) + dx[i]) / period;
    adxOut[i] = a;
  }
  return { adx: adxOut, plusDI, minusDI };
}

export function obv(c: Candle[]): number[] {
  const out = [0];
  for (let i = 1; i < c.length; i++) {
    const prev = out[i - 1];
    out.push(c[i].c > c[i - 1].c ? prev + c[i].v : c[i].c < c[i - 1].c ? prev - c[i].v : prev);
  }
  return out;
}

export function mfi(c: Candle[], period = 14): number {
  if (c.length <= period) return NaN;
  let pos = 0, neg = 0;
  for (let i = c.length - period; i < c.length; i++) {
    const tp = (c[i].h + c[i].l + c[i].c) / 3;
    const ptp = (c[i - 1].h + c[i - 1].l + c[i - 1].c) / 3;
    if (tp > ptp) pos += tp * c[i].v;
    else if (tp < ptp) neg += tp * c[i].v;
  }
  return neg === 0 ? 100 : 100 - 100 / (1 + pos / neg);
}

export function stdev(a: number[]): number {
  if (a.length < 2) return 0;
  const m = a.reduce((x, y) => x + y, 0) / a.length;
  return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1));
}

export function logReturns(closes: number[]): number[] {
  const r: number[] = [];
  for (let i = 1; i < closes.length; i++) if (closes[i - 1] > 0) r.push(Math.log(closes[i] / closes[i - 1]));
  return r;
}

/** Least-squares slope of ln(price) over the last `n` points: returns daily drift and r² */
export function logRegression(closes: number[], n: number) {
  const y = closes.slice(-n).map((v) => Math.log(v));
  const len = y.length;
  const xs = y.map((_, i) => i);
  const mx = (len - 1) / 2;
  const my = y.reduce((a, b) => a + b, 0) / len;
  let sxy = 0, sxx = 0, syy = 0;
  for (let i = 0; i < len; i++) {
    sxy += (xs[i] - mx) * (y[i] - my);
    sxx += (xs[i] - mx) ** 2;
    syy += (y[i] - my) ** 2;
  }
  const slope = sxx === 0 ? 0 : sxy / sxx;
  const r2 = sxx === 0 || syy === 0 ? 0 : (sxy * sxy) / (sxx * syy);
  return { slope, r2 };
}

/** Classic floor pivots + CPR from the previous session */
export function pivots(prevH: number, prevL: number, prevC: number) {
  const p = (prevH + prevL + prevC) / 3;
  const bc = (prevH + prevL) / 2;
  const tc = 2 * p - bc;
  const range = prevH - prevL;
  return {
    pivot: p,
    tc: Math.max(tc, bc),
    bc: Math.min(tc, bc),
    r1: 2 * p - prevL,
    s1: 2 * p - prevH,
    r2: p + range,
    s2: p - range,
    r3: prevH + 2 * (p - prevL),
    s3: prevL - 2 * (prevH - p),
  };
}

/** Swing-point support/resistance clustering */
export function supportResistance(c: Candle[], price: number, lookback = 120, wing = 3) {
  const win = c.slice(-lookback);
  const highs: number[] = [];
  const lows: number[] = [];
  for (let i = wing; i < win.length - wing; i++) {
    const seg = win.slice(i - wing, i + wing + 1);
    if (win[i].h === Math.max(...seg.map((x) => x.h))) highs.push(win[i].h);
    if (win[i].l === Math.min(...seg.map((x) => x.l))) lows.push(win[i].l);
  }
  const cluster = (pts: number[]) => {
    const sorted = [...pts].sort((a, b) => a - b);
    const groups: { level: number; touches: number }[] = [];
    for (const p of sorted) {
      const g = groups[groups.length - 1];
      if (g && Math.abs(p - g.level) / g.level < 0.015) {
        g.level = (g.level * g.touches + p) / (g.touches + 1);
        g.touches++;
      } else groups.push({ level: p, touches: 1 });
    }
    return groups;
  };
  const all = cluster([...highs, ...lows]);
  const supports = all.filter((g) => g.level < price).sort((a, b) => b.level - a.level);
  const resistances = all.filter((g) => g.level > price).sort((a, b) => a.level - b.level);
  return { supports: supports.slice(0, 3), resistances: resistances.slice(0, 3) };
}

/** Standard normal CDF */
export function normCdf(x: number): number {
  const t = 1 / (1 + 0.2316419 * Math.abs(x));
  const d = 0.3989423 * Math.exp((-x * x) / 2);
  const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
  return x > 0 ? 1 - p : p;
}

export { last };
