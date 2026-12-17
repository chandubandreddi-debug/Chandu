import {
  adx, atr, bollinger, ema, last, logRegression, logReturns, macd, mfi, normCdf, obv, pivots, rsi, sma,
  stdev, stochastic, supportResistance,
} from './indicators';
import { aggregateSentiment } from './sentiment';
import type {
  Announcement, Candle, KeyValue, NewsItem, Prediction, Quote, Reason, Report, ScoreCard, Strategy, Verdict,
} from './types';
import { compact, inr, num, pct, tick } from '../lib/format';

export interface EngineInput {
  quote: Quote;
  daily: Candle[]; // oldest → newest, ideally ≥ 250 sessions
  intraday?: Candle[]; // today's minute candles (optional)
  index?: Candle[]; // NIFTY 50 daily, same period (optional, for beta / relative strength)
  news?: NewsItem[];
  announcements?: Announcement[];
  capital?: number; // for position sizing, default ₹1,00,000
  riskPct?: number; // risk per trade, default 1%
}

const clamp = (v: number, lo = -100, hi = 100) => Math.max(lo, Math.min(hi, v));
const ret = (c: number[], n: number) => (c.length > n ? (last(c) / c[c.length - 1 - n] - 1) * 100 : NaN);
const fin = (v: number) => Number.isFinite(v);

export function analyze(input: EngineInput): Report {
  const { quote, news = [], announcements = [] } = input;
  const capital = input.capital ?? 100000;
  const riskPct = input.riskPct ?? 1;
  const dataNotes: string[] = [];

  // Make sure today's live price is the last close so indicators are live.
  const daily = [...input.daily];
  const price = quote.lastPrice || last(daily)?.c;
  const today = new Date();
  const lastBar = last(daily);
  if (lastBar && new Date(lastBar.t).toDateString() === today.toDateString()) {
    daily[daily.length - 1] = {
      ...lastBar,
      c: price,
      h: Math.max(lastBar.h, quote.dayHigh || price),
      l: Math.min(lastBar.l, quote.dayLow || price),
    };
  } else if (quote.open && quote.dayHigh && quote.dayLow && lastBar && quote.prevClose) {
    daily.push({ t: today.getTime(), o: quote.open, h: quote.dayHigh, l: quote.dayLow, c: price, v: quote.totalVolume ?? 0 });
  }
  if (daily.length < 60) dataNotes.push(`Only ${daily.length} sessions of history were available; long-term signals are less reliable.`);

  const closes = daily.map((d) => d.c);
  const vols = daily.map((d) => d.v);
  const n = closes.length;

  // ---------- Indicators ----------
  const s20 = last(sma(closes, 20));
  const s50 = last(sma(closes, 50));
  const s200 = last(sma(closes, 200));
  const e9 = last(ema(closes, 9));
  const e21 = last(ema(closes, 21));
  const r = rsi(closes, 14);
  const rsiNow = last(r);
  const rsiPrev = r[n - 6];
  const m = macd(closes);
  const macdNow = last(m.line), sigNow = last(m.signal), histNow = last(m.hist), histPrev = m.hist[n - 2];
  const bb = bollinger(closes);
  const bbU = last(bb.upper), bbL = last(bb.lower), bbM = last(bb.mid);
  const bbPos = fin(bbU) && bbU !== bbL ? (price - bbL) / (bbU - bbL) : 0.5;
  const atrArr = atr(daily, 14);
  const atrNow = fin(last(atrArr)) ? last(atrArr) : price * 0.02;
  const atrPct = (atrNow / price) * 100;
  const st = stochastic(daily);
  const stK = last(st.k), stD = last(st.d);
  const dmi = adx(daily);
  const adxNow = last(dmi.adx), pdi = last(dmi.plusDI), mdi = last(dmi.minusDI);
  const obvArr = obv(daily);
  const obvSlope = n > 21 ? (last(obvArr) - obvArr[n - 21]) / (Math.abs(obvArr[n - 21]) + 1e-9) : 0;
  const mfiNow = mfi(daily);
  const avgVol20 = vols.slice(-21, -1).reduce((a, b) => a + b, 0) / Math.max(1, Math.min(20, n - 1));
  const volRatio = avgVol20 ? (quote.totalVolume ?? last(vols)) / avgVol20 : 1;

  const rets = logReturns(closes);
  const sigmaD = stdev(rets.slice(-120)) || 0.02;
  const sigmaShort = stdev(rets.slice(-20)) || sigmaD;
  const annVol = sigmaD * Math.sqrt(250) * 100;
  const reg60 = logRegression(closes, Math.min(60, n));

  const r1w = ret(closes, 5), r1m = ret(closes, 21), r3m = ret(closes, 63), r6m = ret(closes, 126), r1y = ret(closes, 250);

  // Max drawdown over 1y
  let peak = -Infinity, mdd = 0;
  for (const c of closes.slice(-250)) {
    peak = Math.max(peak, c);
    mdd = Math.min(mdd, (c / peak - 1) * 100);
  }

  // Beta & relative strength vs NIFTY
  let beta = NaN, rsVsNifty = NaN;
  if (input.index && input.index.length > 60) {
    const idxMap = new Map(input.index.map((k) => [new Date(k.t).toDateString(), k.c]));
    const pairs: [number, number][] = [];
    for (let i = Math.max(1, n - 250); i < n; i++) {
      const a = idxMap.get(new Date(daily[i].t).toDateString());
      const b = idxMap.get(new Date(daily[i - 1].t).toDateString());
      if (a && b) pairs.push([Math.log(closes[i] / closes[i - 1]), Math.log(a / b)]);
    }
    if (pairs.length > 40) {
      const mx = pairs.reduce((s, p) => s + p[1], 0) / pairs.length;
      const my = pairs.reduce((s, p) => s + p[0], 0) / pairs.length;
      let cov = 0, vx = 0;
      for (const [y, x] of pairs) {
        cov += (x - mx) * (y - my);
        vx += (x - mx) ** 2;
      }
      beta = vx ? cov / vx : NaN;
    }
    const ic = input.index.map((k) => k.c);
    const idx3m = ret(ic, 63);
    if (fin(idx3m) && fin(r3m)) rsVsNifty = r3m - idx3m;
  }

  const hi52 = quote.weekHigh52 ?? Math.max(...daily.slice(-250).map((d) => d.h));
  const lo52 = quote.weekLow52 ?? Math.min(...daily.slice(-250).map((d) => d.l));
  const fromHigh = (price / hi52 - 1) * 100;
  const fromLow = (price / lo52 - 1) * 100;

  // ---------- Scores ----------
  const why: Reason[] = [];
  const add = (text: string, impact: Reason['impact']) => why.push({ text, impact });

  // Trend
  let trend = 0;
  if (fin(s200)) {
    trend += price > s200 ? 30 : -30;
    add(`Price ${price > s200 ? 'above' : 'below'} 200-day average (${inr(s200)}) → long-term ${price > s200 ? 'uptrend' : 'downtrend'}`, price > s200 ? 'positive' : 'negative');
  }
  if (fin(s50)) trend += price > s50 ? 20 : -20;
  if (fin(s50) && fin(s200)) {
    trend += s50 > s200 ? 15 : -15;
    if (s50 > s200) add('50-DMA above 200-DMA (golden-cross structure)', 'positive');
    else add('50-DMA below 200-DMA (death-cross structure)', 'negative');
  }
  if (fin(s20)) trend += price > s20 ? 10 : -10;
  trend += clamp(reg60.slope * 250 * 100 * reg60.r2, -25, 25);
  if (fin(adxNow) && adxNow > 25) {
    trend += pdi > mdi ? 10 : -10;
    add(`ADX ${num(adxNow, 1)} shows a strong ${pdi > mdi ? 'up' : 'down'}-trend`, pdi > mdi ? 'positive' : 'negative');
  } else if (fin(adxNow)) add(`ADX ${num(adxNow, 1)} → weak / sideways trend`, 'neutral');
  trend = clamp(trend);

  // Momentum
  let momentum = 0;
  if (fin(rsiNow)) {
    if (rsiNow > 70) { momentum += 5; add(`RSI ${num(rsiNow, 1)} is overbought — strong but stretched`, 'neutral'); }
    else if (rsiNow > 55) { momentum += 25; add(`RSI ${num(rsiNow, 1)} in bullish zone`, 'positive'); }
    else if (rsiNow >= 45) momentum += 0;
    else if (rsiNow >= 30) { momentum -= 25; add(`RSI ${num(rsiNow, 1)} in bearish zone`, 'negative'); }
    else { momentum -= 5; add(`RSI ${num(rsiNow, 1)} is oversold — bounce possible`, 'neutral'); }
    if (fin(rsiPrev)) momentum += clamp((rsiNow - rsiPrev) * 1.2, -10, 10);
  }
  if (fin(histNow)) {
    momentum += macdNow > sigNow ? 20 : -20;
    if (fin(histPrev) && Math.sign(histNow) !== Math.sign(histPrev)) {
      add(`Fresh MACD ${histNow > 0 ? 'bullish' : 'bearish'} crossover`, histNow > 0 ? 'positive' : 'negative');
      momentum += histNow > 0 ? 10 : -10;
    } else add(`MACD ${macdNow > sigNow ? 'above' : 'below'} signal line`, macdNow > sigNow ? 'positive' : 'negative');
  }
  if (fin(stK)) momentum += stK > stD ? 8 : -8;
  if (fin(r1m)) momentum += clamp(r1m * 1.5, -20, 20);
  if (fin(rsVsNifty)) {
    momentum += clamp(rsVsNifty, -15, 15);
    add(`3-month return ${pct(r3m)} vs NIFTY → ${rsVsNifty >= 0 ? 'outperforming' : 'underperforming'} by ${pct(Math.abs(rsVsNifty), 1, false)}`, rsVsNifty >= 0 ? 'positive' : 'negative');
  }
  momentum = clamp(momentum);

  // Volume / participation
  let volume = 0;
  volume += clamp(obvSlope * 100, -25, 25);
  if (fin(mfiNow)) volume += clamp((mfiNow - 50) * 0.8, -25, 25);
  const upDay = quote.change >= 0;
  if (volRatio > 1.5) {
    volume += upDay ? 25 : -25;
    add(`Volume ${num(volRatio, 1)}× the 20-day average on a ${upDay ? 'rising' : 'falling'} day → ${upDay ? 'buying' : 'selling'} pressure`, upDay ? 'positive' : 'negative');
  }
  if (quote.deliveryPct !== undefined) {
    if (quote.deliveryPct >= 55) { volume += upDay ? 20 : -10; add(`High delivery ${pct(quote.deliveryPct, 1, false)} → genuine investor ${upDay ? 'buying' : 'activity'}`, upDay ? 'positive' : 'neutral'); }
    else if (quote.deliveryPct < 30) { volume -= 5; add(`Low delivery ${pct(quote.deliveryPct, 1, false)} → mostly speculative/intraday trades`, 'neutral'); }
  }
  volume = clamp(volume);

  // Valuation (relative)
  let valuation = 0;
  if (quote.pe && quote.pe > 0 && quote.sectorPe && quote.sectorPe > 0) {
    const rel = quote.pe / quote.sectorPe;
    valuation += clamp((1 - rel) * 60, -40, 40);
    add(`P/E ${num(quote.pe, 1)} vs sector P/E ${num(quote.sectorPe, 1)} → ${rel < 0.85 ? 'cheaper than peers' : rel > 1.2 ? 'premium to peers' : 'in line with peers'}`, rel < 0.85 ? 'positive' : rel > 1.2 ? 'negative' : 'neutral');
  } else if (quote.pe !== undefined && quote.pe <= 0) {
    valuation -= 30;
    add('Negative earnings (loss-making) → valuation risk', 'negative');
  } else dataNotes.push('P/E data not available; valuation score uses price position only.');
  if (fin(fromHigh)) {
    if (fromHigh > -5) valuation -= 10;
    else if (fromHigh < -30) valuation += 15;
    add(`${pct(fromHigh, 1)} from 52-week high (${inr(hi52)}), ${pct(fromLow, 1)} above 52-week low (${inr(lo52)})`, 'neutral');
  }
  valuation = clamp(valuation);

  // Sentiment (news + exchange filings)
  const agg = aggregateSentiment([...news, ...announcements.map((a) => ({ sentiment: a.sentiment, published: Date.parse(a.date) || Date.now() }))]);
  let sentiment = clamp(agg.score * 160);
  if (news.length) {
    add(`News flow: ${agg.positive} positive, ${agg.negative} negative, ${agg.neutral} neutral headlines (${agg.score >= 0.08 ? 'positive' : agg.score <= -0.08 ? 'negative' : 'mixed'} tone)`, agg.score >= 0.08 ? 'positive' : agg.score <= -0.08 ? 'negative' : 'neutral');
  } else {
    dataNotes.push('No recent news found; sentiment treated as neutral.');
    sentiment = 0;
  }

  const technical = clamp(trend * 0.45 + momentum * 0.4 + volume * 0.15);
  const overall = clamp(trend * 0.3 + momentum * 0.25 + volume * 0.1 + valuation * 0.15 + sentiment * 0.2);
  const scores: ScoreCard = { technical, momentum, trend, valuation, sentiment, volume, overall };

  const verdict: Verdict = overall >= 45 ? 'STRONG BUY' : overall >= 15 ? 'BUY' : overall > -15 ? 'HOLD' : overall > -45 ? 'SELL' : 'STRONG SELL';
  const agree = [trend, momentum, volume, valuation, sentiment].filter((s) => Math.sign(s) === Math.sign(overall) && Math.abs(s) > 10).length;
  const verdictConfidence = Math.round(clamp(40 + Math.abs(overall) * 0.5 + agree * 5, 35, 92));

  // ---------- Levels ----------
  // IST clock: during market hours the intraday plan uses yesterday's bar; after the close it plans the NEXT session.
  const ist = new Date(Date.now() + (5.5 * 60 + new Date().getTimezoneOffset()) * 60000);
  const mins = ist.getHours() * 60 + ist.getMinutes();
  const marketOpen = ist.getDay() >= 1 && ist.getDay() <= 5 && mins >= 9 * 60 + 15 && mins <= 15 * 60 + 30;
  const cur = last(daily);
  const prev = marketOpen && daily.length >= 2 ? daily[daily.length - 2] : cur;
  const pv = pivots(prev.h, prev.l, prev.c);
  const pvNext = pivots(cur.h, cur.l, cur.c);
  if (!marketOpen) dataNotes.push('Market is closed — intraday levels are for the next trading session.');
  const sr = supportResistance(daily, price);
  const sup1 = sr.supports[0]?.level ?? Math.min(bbL || price * 0.95, price - 1.5 * atrNow);
  const sup2 = sr.supports[1]?.level ?? sup1 - atrNow * 1.5;
  const res1 = sr.resistances[0]?.level ?? Math.max(bbU || price * 1.05, price + 1.5 * atrNow);
  const res2 = sr.resistances[1]?.level ?? res1 + atrNow * 1.5;

  // Intraday context
  let vwapNow = quote.vwap;
  let orHigh = NaN, orLow = NaN;
  if (input.intraday && input.intraday.length > 5) {
    const ic = input.intraday;
    let pv2 = 0, vv = 0;
    for (const k of ic) {
      const tp = (k.h + k.l + k.c) / 3;
      pv2 += tp * (k.v || 1);
      vv += k.v || 1;
    }
    if (!vwapNow) vwapNow = pv2 / vv;
    const start = ic[0].t;
    const or = ic.filter((k) => k.t < start + 15 * 60000);
    if (or.length) {
      orHigh = Math.max(...or.map((k) => k.h));
      orLow = Math.min(...or.map((k) => k.l));
    }
  }

  const levels = [
    { label: 'Resistance 2', value: res2 },
    { label: 'Resistance 1', value: res1 },
    { label: 'Pivot R1 (today)', value: pv.r1 },
    { label: 'CPR Top (TC)', value: pv.tc },
    { label: 'Pivot', value: pv.pivot },
    { label: 'CPR Bottom (BC)', value: pv.bc },
    { label: 'Pivot S1 (today)', value: pv.s1 },
    { label: 'Support 1', value: sup1 },
    { label: 'Support 2', value: sup2 },
  ].map((l) => ({ ...l, value: tick(l.value) }));

  const qty = (entry: number, sl: number) => {
    const risk = Math.abs(entry - sl);
    return risk > 0 ? Math.max(1, Math.floor((capital * riskPct) / 100 / risk)) : 0;
  };

  // ---------- Long term ----------
  const ltScore = clamp(trend * 0.35 + valuation * 0.3 + sentiment * 0.15 + clamp(fin(r1y) ? r1y : 0, -40, 40) * 0.5);
  const ltReasons: Reason[] = [];
  if (fin(s200)) ltReasons.push({ text: `Long-term trend ${price > s200 ? 'intact (above 200-DMA)' : 'broken (below 200-DMA)'}`, impact: price > s200 ? 'positive' : 'negative' });
  if (fin(r1y)) ltReasons.push({ text: `1-year return ${pct(r1y, 1)}, max drawdown ${pct(mdd, 1)}`, impact: r1y > 10 ? 'positive' : r1y < -10 ? 'negative' : 'neutral' });
  if (quote.pe) ltReasons.push({ text: `P/E ${num(quote.pe, 1)}${quote.sectorPe ? ` (sector ${num(quote.sectorPe, 1)})` : ''}`, impact: valuation > 10 ? 'positive' : valuation < -10 ? 'negative' : 'neutral' });
  ltReasons.push({ text: `Annual volatility ${num(annVol, 1)}% — ${annVol > 40 ? 'high risk, size small' : annVol > 25 ? 'moderate risk' : 'relatively stable'}`, impact: annVol > 40 ? 'negative' : 'neutral' });
  if (news.length) ltReasons.push({ text: `News tone ${agg.score >= 0.08 ? 'supportive' : agg.score <= -0.08 ? 'negative' : 'neutral'}`, impact: agg.score >= 0.08 ? 'positive' : agg.score <= -0.08 ? 'negative' : 'neutral' });
  const ltAction = ltScore >= 30 ? 'BUY' : ltScore >= 5 ? 'ACCUMULATE' : ltScore > -20 ? 'HOLD' : 'AVOID';
  const ltSL = tick(fin(s200) ? Math.min(s200 * 0.95, price * 0.85) : price * 0.82);
  const pLong = project(price, closes, sigmaD, overall, 250, momentum);
  const longTerm: Strategy = {
    horizon: 'Long term (1–3 years)',
    action: ltAction,
    confidence: Math.round(clamp(45 + Math.abs(ltScore) * 0.5, 35, 88)),
    summary:
      ltAction === 'BUY' ? 'Fundamentally and technically strong. Build a position in 2–3 tranches.'
        : ltAction === 'ACCUMULATE' ? 'Decent long-term setup. Accumulate slowly on dips (SIP-style), not in one go.'
          : ltAction === 'HOLD' ? 'Mixed picture. Existing holders can hold; fresh buyers wait for trend to improve.'
            : 'Long-term trend and/or valuation unfavourable. Avoid fresh investment for now.',
    entry: ltAction === 'AVOID' ? `Re-check when price closes above 200-DMA ${inr(s200)}` : `Tranche 1 now near ${inr(price)}, tranche 2 near ${inr(tick(Math.min(fin(s50) ? s50 : sup1, sup1)))}, tranche 3 near ${inr(tick(fin(s200) ? Math.min(s200, sup2) : sup2))}`,
    stopLoss: ltSL,
    targets: ltAction === 'AVOID' ? undefined : [tick(Math.max(Math.min(hi52, pLong.high), pLong.expected)), tick(pLong.high)],
    holding: '12–36 months; review every quarter after results',
    rules: [
      'Use a closing-basis stop loss (weekly close), not intraday',
      'Never put more than 5–10% of your portfolio in one stock',
      'Re-evaluate after every quarterly result and major announcement',
      'Add more only if the stock stays above its 200-DMA',
    ],
    reasons: ltReasons,
  };

  // ---------- Short term (swing 1–4 weeks) ----------
  const swScore = clamp(momentum * 0.4 + trend * 0.3 + volume * 0.15 + sentiment * 0.15);
  let swing: Strategy;
  if (swScore >= 15) {
    const pullback = tick(Math.max(e21 || s20 || price, sup1));
    const breakout = tick(Math.max(...daily.slice(-10).map((d) => d.h)) * 1.002);
    const entry = price - pullback < atrNow * 0.6 ? price : pullback;
    const sl = tick(Math.min(entry - 1.5 * atrNow, sup1 * 0.99));
    const risk = entry - sl;
    const t1 = tick(Math.max(entry + risk * 1.5, res1 < entry + risk * 3 ? res1 : entry + risk * 1.5));
    const t2 = tick(entry + risk * 2.5);
    swing = {
      horizon: 'Short term / swing (1–4 weeks)', action: 'BUY', confidence: Math.round(clamp(45 + swScore * 0.5, 40, 85)),
      summary: 'Momentum is positive. Buy on a dip towards the 21-EMA or on a breakout above the 10-day high.',
      entry: `Buy ${entry === price ? `now around ${inr(price)}` : `on dip near ${inr(entry)}`} OR on close above ${inr(breakout)}`,
      stopLoss: sl, targets: [t1, t2], riskReward: +((t2 - entry) / risk).toFixed(2), holding: '5–20 trading days',
      rules: [
        `Position size: ~${qty(entry, sl)} shares (risking ${riskPct}% of ₹${(capital / 1000).toFixed(0)}K capital)`,
        'Book 50% at Target 1 and move stop loss to entry (cost)',
        'Trail the rest with the 21-EMA on a closing basis',
        'Exit if RSI falls below 45 or MACD turns negative',
      ],
      reasons: why.filter((w) => w.impact !== 'neutral').slice(0, 5),
    };
  } else if (swScore <= -15) {
    const entry = price;
    const sl = tick(Math.max(entry + 1.5 * atrNow, res1 * 1.01));
    const risk = sl - entry;
    const t1 = tick(Math.min(entry - risk * 1.5, sup1 > entry - risk * 3 ? sup1 : entry - risk * 1.5));
    const t2 = tick(entry - risk * 2.5);
    swing = {
      horizon: 'Short term / swing (1–4 weeks)', action: 'SELL', confidence: Math.round(clamp(45 + -swScore * 0.5, 40, 85)),
      summary: 'Momentum is negative. Holders should exit/reduce on bounces; traders may short via futures only with strict stops.',
      entry: `Sell / exit near ${inr(entry)} or on a bounce to ${inr(tick(Math.min(e21 || res1, res1)))}`,
      stopLoss: sl, targets: [t1, t2], riskReward: +((entry - t2) / risk).toFixed(2), holding: '5–20 trading days',
      rules: [
        'Delivery (cash) shares cannot be short-sold overnight — use F&O only if you understand it',
        `Exit shorts if price closes above ${inr(sl)}`,
        'Do not average a losing short',
        'Fresh buying only after price reclaims 21-EMA with volume',
      ],
      reasons: why.filter((w) => w.impact !== 'neutral').slice(0, 5),
    };
  } else {
    swing = {
      horizon: 'Short term / swing (1–4 weeks)', action: 'WAIT', confidence: Math.round(clamp(50 + (15 - Math.abs(swScore)), 40, 70)),
      summary: 'No clear edge right now — the stock is range-bound. Trade only the breakout or breakdown.',
      entry: `Buy above ${inr(tick(res1))} (breakout) • Sell below ${inr(tick(sup1))} (breakdown)`,
      stopLoss: tick(res1 - 1.2 * atrNow), targets: [tick(res1 + 2 * atrNow), tick(res1 + 3.5 * atrNow)],
      riskReward: 1.67, holding: 'Wait for trigger (stop & targets are for the breakout buy)',
      rules: [
        'Range trading: buy near support, sell near resistance with tight stops',
        'A breakout needs volume ≥ 1.5× average to be trusted',
        'Avoid trading in the middle of the range',
      ],
      reasons: why.slice(0, 5),
    };
  }

  // ---------- Intraday ----------
  const cprWidth = ((pv.tc - pv.bc) / pv.pivot) * 100;
  let idBias = 0;
  idBias += marketOpen ? (price > pv.tc ? 30 : price < pv.bc ? -30 : 0) : (cur.c > (cur.h + cur.l) / 2 ? 15 : -15);
  if (vwapNow) idBias += price > vwapNow ? 25 : -25;
  idBias += momentum * 0.2 + sentiment * 0.1;
  if (fin(orHigh)) idBias += price > orHigh ? 15 : price < orLow ? -15 : 0;
  idBias = clamp(idBias);
  const longTrig = tick(Math.max(pv.tc, fin(orHigh) ? orHigh : pv.tc) * 1.001);
  const shortTrig = tick(Math.min(pv.bc, fin(orLow) ? orLow : pv.bc) * 0.999);
  const idStopL = tick(Math.max(pv.bc, longTrig - atrNow * 0.35));
  const idStopS = tick(Math.min(pv.tc, shortTrig + atrNow * 0.35));
  const rL = Math.max(longTrig - idStopL, atrNow * 0.15);
  const rS = Math.max(idStopS - shortTrig, atrNow * 0.15);
  const idTL = [tick(Math.max(pv.r1, longTrig + 1.5 * rL)), tick(Math.max(pv.r2, longTrig + 2.5 * rL))];
  const idTS = [tick(Math.min(pv.s1, shortTrig - 1.5 * rS)), tick(Math.min(pv.s2, shortTrig - 2.5 * rS))];
  const idReasons: Reason[] = [
    { text: `Price ${price > pv.tc ? 'above' : price < pv.bc ? 'below' : 'inside'} today's CPR (${inr(tick(pv.bc))}–${inr(tick(pv.tc))})`, impact: price > pv.tc ? 'positive' : price < pv.bc ? 'negative' : 'neutral' },
    { text: `CPR width ${num(cprWidth, 2)}% → ${cprWidth < 0.25 ? 'narrow CPR: trending day likely' : cprWidth > 0.6 ? 'wide CPR: sideways day likely' : 'normal range day'}`, impact: 'neutral' },
  ];
  if (vwapNow) idReasons.push({ text: `Price ${price > vwapNow ? 'above' : 'below'} VWAP ${inr(vwapNow)} → ${price > vwapNow ? 'buyers' : 'sellers'} in control`, impact: price > vwapNow ? 'positive' : 'negative' });
  if (fin(orHigh)) idReasons.push({ text: `15-min opening range ${inr(orLow)}–${inr(orHigh)}`, impact: 'neutral' });
  idReasons.push({ text: `Expected day range ≈ ±${inr(atrNow * 0.7)} (0.7 × ATR)`, impact: 'neutral' });
  const idAction = idBias >= 20 ? 'BUY' : idBias <= -20 ? 'SELL' : 'WAIT';
  const intraday: Strategy = {
    horizon: 'Intraday (same day)',
    action: idAction,
    confidence: Math.round(clamp(45 + Math.abs(idBias) * 0.4, 40, 80)),
    summary:
      idAction === 'BUY' ? 'Bullish intraday bias. Buy on a 5-min candle close above the long trigger, ideally above VWAP.'
        : idAction === 'SELL' ? 'Bearish intraday bias. Sell/short on a 5-min close below the short trigger, ideally below VWAP.'
          : 'No clear bias. Trade only the side that breaks first, after the first 15 minutes.',
    entry: `LONG above ${inr(longTrig)} • SHORT below ${inr(shortTrig)}`,
    stopLoss: idAction === 'SELL' ? idStopS : idStopL,
    targets: idAction === 'SELL' ? idTS : idTL,
    riskReward: idAction === 'SELL' ? +((shortTrig - idTS[0]) / rS).toFixed(2) : +((idTL[0] - longTrig) / rL).toFixed(2),
    holding: marketOpen ? 'Exit all positions by 3:15 PM' : 'Plan for next session • exit by 3:15 PM',
    rules: [
      `Long above ${inr(longTrig)}: SL ${inr(idStopL)}, targets ${inr(idTL[0])} / ${inr(idTL[1])}`,
      `Short below ${inr(shortTrig)}: SL ${inr(idStopS)}, targets ${inr(idTS[0])} / ${inr(idTS[1])}`,
      'Skip the first 15 minutes (9:15–9:30) — let the opening range form',
      `Size: ~${qty(longTrig, idStopL)} shares for ${riskPct}% risk; stop after 2 losing trades in a day`,
      'No fresh entries after 2:30 PM',
    ],
    reasons: idReasons,
  };

  // ---------- AI's own strategy: regime-adaptive ----------
  const trending = fin(adxNow) && adxNow >= 22;
  const zone = (a: number, b: number) => {
    let lo = Math.min(a, b), hi = Math.max(a, b);
    if (hi - lo < atrNow * 0.25) { lo -= atrNow * 0.15; hi += atrNow * 0.15; }
    return `${inr(tick(lo))} – ${inr(tick(hi))}`;
  };
  const bullRegime = fin(s200) ? price > s200 && (fin(s50) ? s50 > s200 * 0.98 : true) : trend > 0;
  let ai: Strategy;
  const aiReasons: Reason[] = [
    { text: `Market regime: ${trending ? 'TRENDING' : 'RANGE-BOUND'} (ADX ${num(adxNow, 1)}), ${bullRegime ? 'BULLISH' : 'BEARISH'} bias (200-DMA filter)`, impact: bullRegime ? 'positive' : 'negative' },
    { text: `Composite score ${overall.toFixed(0)}/100 from trend, momentum, volume, valuation and news`, impact: overall > 0 ? 'positive' : overall < 0 ? 'negative' : 'neutral' },
  ];
  if (trending && bullRegime && momentum > 0) {
    const entry = tick(Math.max(e21 || price, price - atrNow * 0.5));
    const sl = tick(entry - 2 * atrNow);
    ai = {
      horizon: 'StockSense strategy — Trend-Pullback', action: 'BUY', confidence: Math.round(clamp(55 + overall * 0.35, 45, 88)),
      summary: 'Strong uptrend confirmed. Buy pullbacks into the 9/21-EMA zone, ride the trend with a 2×ATR trailing stop.',
      entry: `Limit buy zone ${zone(entry, price)}`,
      stopLoss: sl, targets: [tick(entry + 3 * atrNow), tick(entry + 5 * atrNow)], riskReward: 2.5, holding: '2–8 weeks (trail)',
      rules: ['Trail stop = highest close − 2×ATR', 'Add on each new 20-day high with volume', 'Exit fully on close below 50-DMA'],
      reasons: aiReasons,
    };
  } else if (trending && !bullRegime && momentum < 0) {
    const entry = tick(Math.min(e21 || price, price + atrNow * 0.5));
    const sl = tick(entry + 2 * atrNow);
    ai = {
      horizon: 'StockSense strategy — Trend-Short / Exit', action: 'SELL', confidence: Math.round(clamp(55 + -overall * 0.35, 45, 88)),
      summary: 'Strong downtrend. Exit long positions on rallies; experienced traders short rallies into the 21-EMA.',
      entry: `Sell zone ${zone(entry, price)}`,
      stopLoss: sl, targets: [tick(entry - 3 * atrNow), tick(entry - 5 * atrNow)], riskReward: 2.5, holding: '1–6 weeks',
      rules: ['Never buy a falling knife without a reversal candle + volume', 'Cover shorts on close above 21-EMA', 'Re-enter longs only after a higher low forms'],
      reasons: aiReasons,
    };
  } else if (!trending && fin(bbL)) {
    const nearLow = bbPos < 0.25 && (rsiNow < 42 || stK < 25);
    const nearHigh = bbPos > 0.8 && (rsiNow > 62 || stK > 80);
    ai = {
      horizon: 'StockSense strategy — Range Mean-Reversion',
      action: nearLow && bullRegime ? 'BUY' : nearHigh ? 'SELL' : 'WAIT',
      confidence: Math.round(nearLow || nearHigh ? 62 : 50),
      summary: nearLow ? 'Price is at the bottom of its range and oversold — buy near the lower band for a move back to the mean.'
        : nearHigh ? 'Price is at the top of its range and overbought — book profits / avoid fresh buying.'
          : 'Price is mid-range. Wait for it to reach the lower band (buy) or upper band (sell).',
      entry: `Buy zone ${inr(tick(bbL))} – ${inr(tick(bbL + (bbM - bbL) * 0.3))} • Sell zone ${inr(tick(bbU - (bbU - bbM) * 0.3))} – ${inr(tick(bbU))}`,
      stopLoss: tick(bbL - atrNow), targets: [tick(bbM), tick(bbU)],
      riskReward: +((bbM - bbL) / Math.max(atrNow, 1e-9)).toFixed(2), holding: '3–10 trading days',
      rules: ['Only buy at lower band if a bullish candle confirms', 'Exit half at the 20-DMA (middle band)', 'A close outside the band with big volume = breakout, stop mean-reversion'],
      reasons: [...aiReasons, { text: `Bollinger position ${(bbPos * 100).toFixed(0)}% (0 = lower band, 100 = upper band)`, impact: 'neutral' }],
    };
  } else {
    ai = {
      horizon: 'StockSense strategy — Wait for confirmation', action: 'WAIT', confidence: 50,
      summary: 'Signals conflict (trend vs momentum). Best edge now is patience: wait for both to align.',
      entry: `Bullish trigger: close above ${inr(tick(res1))} • Bearish trigger: close below ${inr(tick(sup1))}`,
      stopLoss: tick(sup1 - atrNow), targets: [tick(res1 + atrNow * 2)], holding: '—',
      rules: ['Do nothing is also a position', 'Set price alerts at both triggers'],
      reasons: aiReasons,
    };
  }

  // ---------- Predictions ----------
  const predictions: Prediction[] = [
    predict('Next trading day', 1, price, closes, sigmaShort, overall, momentum),
    predict('1 week', 5, price, closes, sigmaD, overall, momentum),
    predict('1 month (short term)', 21, price, closes, sigmaD, overall, momentum),
    predict('3 months', 63, price, closes, sigmaD, overall, momentum),
    predict('1 year (long term)', 250, price, closes, sigmaD, overall, momentum),
  ];
  // Next-day: use next-session pivots for tighter realism
  predictions[0].low = tick(Math.max(predictions[0].low, pvNext.s2));
  predictions[0].high = tick(Math.min(predictions[0].high, pvNext.r2));

  // ---------- Key values ----------
  const tone = (v: number) => (v > 0 ? 'positive' : v < 0 ? 'negative' : 'neutral') as KeyValue['tone'];
  const keyValues: KeyValue[] = [
    { label: 'Last price', value: inr(price) },
    { label: 'Change', value: `${inr(quote.change)} (${pct(quote.pChange)})`, tone: tone(quote.change) },
    { label: 'Day range', value: `${inr(quote.dayLow)} – ${inr(quote.dayHigh)}` },
    { label: '52-week range', value: `${inr(lo52)} – ${inr(hi52)}` },
    { label: 'P/E (Sector P/E)', value: `${num(quote.pe, 1)} (${num(quote.sectorPe, 1)})` },
    { label: 'Market cap', value: quote.marketCapCr ? `₹${compact(quote.marketCapCr * 1e7)}` : '—' },
    { label: 'Volume (vs 20D avg)', value: `${compact(quote.totalVolume ?? last(vols))} (${num(volRatio, 1)}×)` },
    { label: 'Delivery %', value: pct(quote.deliveryPct, 1, false) },
    { label: 'VWAP', value: inr(vwapNow) },
    { label: '1W / 1M return', value: `${pct(r1w, 1)} / ${pct(r1m, 1)}`, tone: tone(r1m) },
    { label: '3M / 6M return', value: `${pct(r3m, 1)} / ${pct(r6m, 1)}`, tone: tone(r6m) },
    { label: '1Y return', value: pct(r1y, 1), tone: tone(r1y) },
    { label: 'Volatility (annual)', value: `${num(annVol, 1)}%` },
    { label: 'Beta vs NIFTY', value: num(beta, 2) },
    { label: 'Max drawdown (1Y)', value: pct(mdd, 1), tone: 'negative' },
  ];
  const technicals: KeyValue[] = [
    { label: 'RSI (14)', value: num(rsiNow, 1), tone: rsiNow > 55 ? 'positive' : rsiNow < 45 ? 'negative' : 'neutral' },
    { label: 'MACD / Signal', value: `${num(macdNow, 2)} / ${num(sigNow, 2)}`, tone: tone(histNow) },
    { label: 'Stochastic %K / %D', value: `${num(stK, 1)} / ${num(stD, 1)}`, tone: tone(stK - stD) },
    { label: 'ADX (+DI / −DI)', value: `${num(adxNow, 1)} (${num(pdi, 1)} / ${num(mdi, 1)})`, tone: tone(pdi - mdi) },
    { label: 'MFI (14)', value: num(mfiNow, 1), tone: tone(mfiNow - 50) },
    { label: 'ATR (14)', value: `${inr(atrNow)} (${num(atrPct, 2)}%)` },
    { label: '9 EMA / 21 EMA', value: `${inr(e9)} / ${inr(e21)}`, tone: tone(e9 - e21) },
    { label: '20 / 50 SMA', value: `${inr(s20)} / ${inr(s50)}`, tone: tone(price - s50) },
    { label: '200 SMA', value: inr(s200), tone: tone(price - s200) },
    { label: 'Bollinger (L / M / U)', value: `${num(bbL, 1)} / ${num(bbM, 1)} / ${num(bbU, 1)}` },
    { label: 'Trend slope (60D, annualised)', value: pct(reg60.slope * 250 * 100, 1), tone: tone(reg60.slope) },
    { label: 'Trend fit R² (60D)', value: num(reg60.r2, 2) },
    { label: 'Relative strength vs NIFTY (3M)', value: pct(rsVsNifty, 1), tone: tone(rsVsNifty) },
  ];

  const risks: string[] = [];
  if (annVol > 40) risks.push('Very volatile stock — daily swings can be large; use smaller position sizes.');
  if (fin(rsiNow) && rsiNow > 72) risks.push('RSI overbought — a short-term pullback is common from these levels.');
  if (fin(rsiNow) && rsiNow < 28) risks.push('RSI oversold — trend is weak, but sharp short-covering bounces are possible.');
  if (quote.upperCircuit && price >= quote.upperCircuit * 0.995) risks.push('Trading near upper circuit — liquidity may disappear.');
  if (quote.lowerCircuit && price <= quote.lowerCircuit * 1.005) risks.push('Trading near lower circuit — you may not be able to exit.');
  if (fin(beta) && beta > 1.3) risks.push(`High beta (${num(beta, 2)}) — falls harder than NIFTY in market corrections.`);
  if (agg.negative > agg.positive && news.length >= 4) risks.push('More negative than positive headlines recently — check news before acting.');
  if (quote.pe && quote.sectorPe && quote.pe > quote.sectorPe * 1.5) risks.push('Valuation far above sector average — vulnerable to de-rating on weak results.');
  risks.push('Results, global cues, FII/DII flows and RBI/US Fed decisions can invalidate any technical setup.');

  const top = why.filter((w) => w.impact === (overall >= 0 ? 'positive' : 'negative')).slice(0, 2).map((w) => w.text.toLowerCase());
  const oneLine = `${verdict} with ${verdictConfidence}% confidence${top.length ? ` — ${top.join('; ')}` : ''}.`;

  return {
    symbol: quote.symbol,
    generatedAt: Date.now(),
    verdict,
    verdictConfidence,
    oneLine,
    scores,
    keyValues,
    technicals,
    levels,
    longTerm,
    shortTerm: swing,
    intraday,
    aiStrategy: ai,
    predictions,
    why,
    risks,
    dataNotes,
  };
}

/**
 * Probabilistic price projection.
 * Short horizons: recent 20-day trend (decaying) + momentum/score tilt.
 * Long horizons: shrunk 1-year trend + long-run market prior (~11%/yr for Indian equities) + score tilt.
 * The two drifts are blended smoothly by horizon. Range = ±1σ (≈68% probability) from historical volatility.
 */
function project(price: number, closes: number[], sigmaD: number, overall: number, days: number, momentum = overall) {
  const n = closes.length;
  const regL = logRegression(closes, Math.min(250, n));
  const histDrift = clamp(regL.slope, -0.003, 0.003) * regL.r2;
  const prior = Math.log(1.11) / 250;
  const muLong = 0.35 * histDrift + 0.4 * prior + (overall / 100) * (Math.log(1.12) / 250);
  const regS = logRegression(closes, Math.min(20, n));
  const muShort = clamp(regS.slope, -0.01, 0.01) * Math.max(0.2, regS.r2) * 0.25 + ((overall * 0.6 + momentum * 0.4) / 100) * sigmaD * 0.12;
  const w = Math.min(1, Math.sqrt(days / 250));
  // Short-term drift fades over time: total short contribution saturates after ~10 sessions.
  const drift = (1 - w) * muShort * Math.min(days, 10) + w * muLong * days;
  const sig = sigmaD * Math.sqrt(days);
  const exp = price * Math.exp(drift);
  const pUp = normCdf(drift / sig) * 100;
  return {
    days,
    expected: tick(exp),
    low: tick(price * Math.exp(drift - sig)),
    high: tick(price * Math.exp(drift + sig)),
    changePct: (exp / price - 1) * 100,
    probabilityUp: Math.round(days <= 21 ? clamp(pUp, 30, 70) : clamp(pUp, 15, 85)),
    basis:
      days <= 21
        ? `Recent 20-day trend + momentum (${momentum.toFixed(0)}) + composite score (${overall.toFixed(0)}); ±1σ from ${(sigmaD * 100).toFixed(2)}% daily volatility`
        : `1-yr trend ${(histDrift * 250 * 100).toFixed(1)}%/yr (shrunk), market prior 11%/yr, score ${overall.toFixed(0)}; volatility ${(sigmaD * Math.sqrt(250) * 100).toFixed(1)}%/yr`,
  };
}

function predict(horizon: string, days: number, price: number, closes: number[], sigmaD: number, overall: number, momentum: number): Prediction {
  return { horizon, ...project(price, closes, sigmaD, overall, days, momentum) };
}
