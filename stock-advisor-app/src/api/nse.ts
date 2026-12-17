/**
 * NSE India live data client (public website JSON endpoints — no broker / Kite login).
 *
 * NSE protects its API with session cookies. We "warm up" by loading the home page once,
 * which makes the native HTTP stack (OkHttp on Android, NSURLSession on iOS) store the
 * cookies; every API call afterwards sends them automatically. On 401/403 we warm up again.
 */
import type { Announcement, Candle, Quote } from '../analysis/types';
import { scoreText } from '../analysis/sentiment';
import { BROWSER_UA, cached, fetchWithTimeout } from './http';

const BASE = 'https://www.nseindia.com';

const HEADERS: Record<string, string> = {
  'User-Agent': BROWSER_UA,
  Accept: 'application/json, text/plain, */*',
  'Accept-Language': 'en-IN,en;q=0.9',
  Referer: `${BASE}/get-quotes/equity`,
};

let warmedAt = 0;
async function warmUp(force = false) {
  if (!force && Date.now() - warmedAt < 4 * 60 * 1000) return;
  try {
    await fetchWithTimeout(BASE + '/', { headers: { ...HEADERS, Accept: 'text/html' }, credentials: 'include' }, 10000);
    await fetchWithTimeout(`${BASE}/get-quotes/equity?symbol=SBIN`, { headers: { ...HEADERS, Accept: 'text/html' }, credentials: 'include' }, 10000).catch(() => undefined);
    warmedAt = Date.now();
  } catch {
    // ignore; the API call below will surface the real error
  }
}

export class NseError extends Error {
  constructor(message: string, public status?: number) {
    super(message);
  }
}

export async function nseGet<T = any>(path: string, attempt = 0): Promise<T> {
  await warmUp(attempt > 0);
  const res = await fetchWithTimeout(BASE + path, { headers: HEADERS, credentials: 'include' });
  if ((res.status === 401 || res.status === 403) && attempt < 2) return nseGet<T>(path, attempt + 1);
  if (!res.ok) throw new NseError(`NSE responded ${res.status}`, res.status);
  const text = await res.text();
  try {
    return JSON.parse(text) as T;
  } catch {
    if (attempt < 2) return nseGet<T>(path, attempt + 1);
    throw new NseError('NSE returned an unexpected (non-JSON) page');
  }
}

const n = (v: unknown): number | undefined => {
  if (v === null || v === undefined || v === '' || v === '-') return undefined;
  const x = typeof v === 'number' ? v : parseFloat(String(v).replace(/,/g, ''));
  return Number.isFinite(x) ? x : undefined;
};

// ---------------------------------------------------------------- Search
export interface SearchHit {
  symbol: string;
  name: string;
}

export async function searchSymbols(q: string): Promise<SearchHit[]> {
  if (!q.trim()) return [];
  return cached(`search:${q.toLowerCase()}`, 10 * 60 * 1000, async () => {
    const j = await nseGet<any>(`/api/search/autocomplete?q=${encodeURIComponent(q.trim())}`);
    const list: any[] = j?.symbols ?? [];
    return list
      .filter((s) => (s.result_sub_type ?? 'equity') === 'equity' && s.symbol)
      .map((s) => ({ symbol: String(s.symbol), name: String(s.symbol_info ?? s.symbol) }))
      .slice(0, 12);
  });
}

// ---------------------------------------------------------------- Quote
export async function getQuote(symbol: string): Promise<Quote> {
  const sym = encodeURIComponent(symbol.toUpperCase());
  const [q, t] = await Promise.all([
    nseGet<any>(`/api/quote-equity?symbol=${sym}`),
    nseGet<any>(`/api/quote-equity?symbol=${sym}&section=trade_info`).catch(() => null),
  ]);
  if (!q?.priceInfo) throw new NseError(`Symbol ${symbol} not found on NSE`);
  const p = q.priceInfo;
  const ti = t?.marketDeptOrderBook?.tradeInfo ?? {};
  const dp = t?.securityWiseDP ?? {};
  const volLakhs = n(ti.totalTradedVolume);
  return {
    symbol: q.info?.symbol ?? symbol.toUpperCase(),
    name: q.info?.companyName ?? symbol,
    industry: q.industryInfo?.industry ?? q.info?.industry ?? q.metadata?.industry,
    sector: q.industryInfo?.sector ?? q.industryInfo?.macro,
    isin: q.info?.isin,
    lastPrice: n(p.lastPrice) ?? 0,
    change: n(p.change) ?? 0,
    pChange: n(p.pChange) ?? 0,
    open: n(p.open) ?? 0,
    dayHigh: n(p.intraDayHighLow?.max) ?? 0,
    dayLow: n(p.intraDayHighLow?.min) ?? 0,
    prevClose: n(p.previousClose) ?? 0,
    vwap: n(p.vwap),
    weekHigh52: n(p.weekHighLow?.max),
    weekLow52: n(p.weekHighLow?.min),
    upperCircuit: n(p.upperCP),
    lowerCircuit: n(p.lowerCP),
    totalVolume: volLakhs !== undefined ? volLakhs * 1e5 : n(dp.quantityTraded),
    deliveryPct: n(dp.deliveryToTradedQuantity),
    marketCapCr: n(ti.totalMarketCap) !== undefined ? (n(ti.totalMarketCap) as number) / 100 : undefined,
    pe: n(q.metadata?.pdSymbolPe),
    sectorPe: n(q.metadata?.pdSectorPe),
    faceValue: n(q.securityInfo?.faceValue),
    listingDate: q.info?.listingDate ?? q.metadata?.listingDate,
    lastUpdate: q.metadata?.lastUpdateTime,
    source: 'NSE',
  };
}

// ---------------------------------------------------------------- Intraday (today, 1-min)
export async function getIntraday(symbol: string): Promise<Candle[]> {
  const id = `${symbol.toUpperCase()}EQN`;
  let points: [number, number][] = [];
  try {
    const j = await nseGet<any>(`/api/chart-databyindex?index=${encodeURIComponent(id)}`);
    points = j?.grapthData ?? j?.graphData ?? [];
  } catch {
    const j = await nseGet<any>(`/api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolChartData&symbol=${encodeURIComponent(id)}&days=1D`);
    points = j?.grapthData ?? j?.data?.grapthData ?? [];
  }
  // NSE timestamps are IST wall-clock encoded as UTC → shift to real epoch.
  const IST = 5.5 * 3600 * 1000;
  // Bucket ticks into 1-minute OHLC candles (NSE gives price only, no volume).
  const out: Candle[] = [];
  for (const [ts, price] of points) {
    const t = Math.floor((ts - IST) / 60000) * 60000;
    const lastC = out[out.length - 1];
    if (lastC && lastC.t === t) {
      lastC.h = Math.max(lastC.h, price);
      lastC.l = Math.min(lastC.l, price);
      lastC.c = price;
    } else out.push({ t, o: price, h: price, l: price, c: price, v: 0 });
  }
  return out;
}

// ---------------------------------------------------------------- Historical daily
const fmt = (d: Date) => `${String(d.getDate()).padStart(2, '0')}-${String(d.getMonth() + 1).padStart(2, '0')}-${d.getFullYear()}`;

function parseHistRows(rows: any[]): Candle[] {
  return rows
    .map((r) => {
      const ds = r.CH_TIMESTAMP ?? r.mTIMESTAMP ?? r.TIMESTAMP ?? r.date;
      const t = Date.parse(ds);
      return {
        t: Number.isFinite(t) ? t : 0,
        o: n(r.CH_OPENING_PRICE ?? r.OPEN_PRICE ?? r.open) ?? 0,
        h: n(r.CH_TRADE_HIGH_PRICE ?? r.HIGH_PRICE ?? r.high) ?? 0,
        l: n(r.CH_TRADE_LOW_PRICE ?? r.LOW_PRICE ?? r.low) ?? 0,
        c: n(r.CH_CLOSING_PRICE ?? r.CLOSE_PRICE ?? r.close) ?? 0,
        v: n(r.CH_TOT_TRADED_QTY ?? r.TOTAL_TRADED_QUANTITY ?? r.volume) ?? 0,
      } as Candle;
    })
    .filter((c) => c.t && c.c > 0);
}

async function histChunk(symbol: string, from: Date, to: Date): Promise<Candle[]> {
  const sym = encodeURIComponent(symbol.toUpperCase());
  try {
    const j = await nseGet<any>(`/api/historical/cm/equity?symbol=${sym}&series=[%22EQ%22]&from=${fmt(from)}&to=${fmt(to)}`);
    const rows = parseHistRows(j?.data ?? []);
    if (rows.length) return rows;
  } catch {
    /* try the newer endpoint */
  }
  const j = await nseGet<any>(
    `/api/historicalOR/generateSecurityWiseHistoricalData?from=${fmt(from)}&to=${fmt(to)}&symbol=${sym}&type=priceVolumeDeliverable&series=EQ`,
  );
  return parseHistRows(j?.data ?? []);
}

/** ~15 months of daily candles, fetched as parallel 3-month chunks. */
export async function getHistory(symbol: string, months = 15): Promise<Candle[]> {
  const now = new Date();
  const ranges: [Date, Date][] = [];
  for (let i = 0; i < months; i += 3) {
    const to = new Date(now);
    to.setMonth(now.getMonth() - i);
    const from = new Date(now);
    from.setMonth(now.getMonth() - i - 3);
    from.setDate(from.getDate() + 1);
    ranges.push([from, to]);
  }
  const parts = await Promise.all(ranges.map(([f, t]) => histChunk(symbol, f, t).catch(() => [] as Candle[])));
  const byDay = new Map<string, Candle>();
  for (const c of parts.flat()) byDay.set(new Date(c.t).toDateString(), c);
  return [...byDay.values()].sort((a, b) => a.t - b.t);
}

export async function getIndexHistory(index = 'NIFTY 50', months = 15): Promise<Candle[]> {
  const to = new Date();
  const from = new Date();
  from.setMonth(to.getMonth() - months);
  const j = await nseGet<any>(`/api/historical/indicesHistory?indexType=${encodeURIComponent(index)}&from=${fmt(from)}&to=${fmt(to)}`);
  const rows: any[] = j?.data?.indexCloseOnlineRecords ?? j?.data ?? [];
  return rows
    .map((r) => ({
      t: Date.parse(r.EOD_TIMESTAMP ?? r.TIMESTAMP),
      o: n(r.EOD_OPEN_INDEX_VAL) ?? 0,
      h: n(r.EOD_HIGH_INDEX_VAL) ?? 0,
      l: n(r.EOD_LOW_INDEX_VAL) ?? 0,
      c: n(r.EOD_CLOSE_INDEX_VAL) ?? 0,
      v: 0,
    }))
    .filter((c) => Number.isFinite(c.t) && c.c > 0)
    .sort((a, b) => a.t - b.t);
}

// ---------------------------------------------------------------- Corporate filings
export async function getAnnouncements(symbol: string): Promise<Announcement[]> {
  const j = await nseGet<any[]>(`/api/corporate-announcements?index=equities&symbol=${encodeURIComponent(symbol.toUpperCase())}`);
  return (Array.isArray(j) ? j : [])
    .slice(0, 15)
    .map((a) => {
      const subject = String(a.desc ?? a.subject ?? '');
      const detail = String(a.attchmntText ?? a.details ?? '');
      return {
        subject,
        detail,
        date: String(a.an_dt ?? a.sort_date ?? ''),
        attachment: a.attchmntFile,
        sentiment: scoreText(`${subject} ${detail}`) * 0.7,
      };
    });
}

// ---------------------------------------------------------------- Market overview
export interface IndexSnap {
  name: string;
  last: number;
  change: number;
  pChange: number;
}

export async function getMarketOverview(): Promise<{ status: string; tradeDate?: string; indices: IndexSnap[] }> {
  const [st, all] = await Promise.all([
    nseGet<any>('/api/marketStatus').catch(() => null),
    nseGet<any>('/api/allIndices'),
  ]);
  const cm = (st?.marketState ?? []).find((m: any) => m.market === 'Capital Market');
  const want = ['NIFTY 50', 'NIFTY BANK', 'NIFTY NEXT 50', 'NIFTY MIDCAP 100', 'NIFTY IT', 'INDIA VIX'];
  const indices: IndexSnap[] = (all?.data ?? [])
    .filter((d: any) => want.includes(d.index ?? d.indexSymbol))
    .map((d: any) => ({ name: d.index ?? d.indexSymbol, last: n(d.last) ?? 0, change: n(d.variation) ?? 0, pChange: n(d.percentChange) ?? 0 }))
    .sort((a: IndexSnap, b: IndexSnap) => want.indexOf(a.name) - want.indexOf(b.name));
  return { status: cm?.marketStatus ?? 'Unknown', tradeDate: cm?.tradeDate, indices };
}
