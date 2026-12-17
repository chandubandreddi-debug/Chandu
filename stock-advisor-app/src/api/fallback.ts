/**
 * Backup source for NSE-listed prices (symbol.NS), used ONLY when nseindia.com is unreachable
 * (e.g. NSE's firewall blocks the network). The UI labels any data that came from here.
 */
import type { Candle, Quote } from '../analysis/types';
import { BROWSER_UA, fetchWithTimeout } from './http';

async function chart(ticker: string, range: string, interval: string) {
  const url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(ticker)}?range=${range}&interval=${interval}`;
  const res = await fetchWithTimeout(url, { headers: { 'User-Agent': BROWSER_UA } });
  if (!res.ok) throw new Error(`Backup feed ${res.status}`);
  const j = await res.json();
  const r = j?.chart?.result?.[0];
  if (!r) throw new Error('Symbol not found');
  const q = r.indicators?.quote?.[0] ?? {};
  const candles: Candle[] = (r.timestamp ?? [])
    .map((t: number, i: number) => ({ t: t * 1000, o: q.open?.[i], h: q.high?.[i], l: q.low?.[i], c: q.close?.[i], v: q.volume?.[i] ?? 0 }))
    .filter((c: Candle) => c.c != null && c.o != null && c.h != null && c.l != null);
  return { meta: r.meta, candles };
}

export async function fbHistory(symbol: string): Promise<Candle[]> {
  return (await chart(`${symbol.toUpperCase()}.NS`, '2y', '1d')).candles;
}

export async function fbIndex(): Promise<Candle[]> {
  return (await chart('^NSEI', '2y', '1d')).candles;
}

export async function fbIntraday(symbol: string): Promise<Candle[]> {
  return (await chart(`${symbol.toUpperCase()}.NS`, '1d', '1m')).candles;
}

export async function fbQuote(symbol: string): Promise<Quote> {
  const { meta, candles } = await chart(`${symbol.toUpperCase()}.NS`, '5d', '1d');
  const lastC = candles[candles.length - 1];
  const prev = meta.chartPreviousClose && candles.length < 2 ? meta.chartPreviousClose : candles[candles.length - 2]?.c ?? lastC.o;
  const price = meta.regularMarketPrice ?? lastC.c;
  return {
    symbol: symbol.toUpperCase(),
    name: meta.longName ?? meta.shortName ?? symbol.toUpperCase(),
    lastPrice: price,
    change: price - prev,
    pChange: ((price - prev) / prev) * 100,
    open: lastC.o,
    dayHigh: meta.regularMarketDayHigh ?? lastC.h,
    dayLow: meta.regularMarketDayLow ?? lastC.l,
    prevClose: prev,
    weekHigh52: meta.fiftyTwoWeekHigh,
    weekLow52: meta.fiftyTwoWeekLow,
    totalVolume: meta.regularMarketVolume ?? lastC.v,
    source: 'Fallback',
  };
}
