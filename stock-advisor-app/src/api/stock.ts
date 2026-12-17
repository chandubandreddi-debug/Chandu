import { analyze } from '../analysis/engine';
import type { Announcement, Candle, NewsItem, Quote, Report } from '../analysis/types';
import { fbHistory, fbIndex, fbIntraday, fbQuote } from './fallback';
import { cached } from './http';
import { getAnnouncements, getHistory, getIndexHistory, getIntraday, getQuote } from './nse';
import { getNews } from './news';

export interface StockBundle {
  quote: Quote;
  daily: Candle[];
  intraday: Candle[];
  news: NewsItem[];
  announcements: Announcement[];
  report: Report;
  sources: string[];
}

async function withFallback<T>(primary: () => Promise<T>, backup: () => Promise<T>, ok: (v: T) => boolean = () => true) {
  try {
    const v = await primary();
    if (ok(v)) return { v, fromNse: true };
    throw new Error('empty');
  } catch {
    return { v: await backup(), fromNse: false };
  }
}

export async function loadStock(symbol: string, opts: { capital?: number; riskPct?: number; force?: boolean } = {}): Promise<StockBundle> {
  const sym = symbol.toUpperCase().trim();
  const ttl = opts.force ? 0 : 20 * 1000;

  const quoteP = cached(`q:${sym}`, ttl, () => withFallback(() => getQuote(sym), () => fbQuote(sym)));
  const histP = cached(`h:${sym}`, opts.force ? 0 : 30 * 60 * 1000, () =>
    withFallback(() => getHistory(sym), () => fbHistory(sym), (c) => c.length > 60),
  );
  const intraP = cached(`i:${sym}`, ttl, () => withFallback(() => getIntraday(sym), () => fbIntraday(sym), (c) => c.length > 0)).catch(() => ({ v: [] as Candle[], fromNse: false }));
  const idxP = cached('idx:nifty', 60 * 60 * 1000, () => withFallback(() => getIndexHistory(), () => fbIndex(), (c) => c.length > 60)).catch(() => ({ v: [] as Candle[], fromNse: false }));
  const annP = cached(`a:${sym}`, 15 * 60 * 1000, () => getAnnouncements(sym)).catch(() => [] as Announcement[]);

  const quote = await quoteP; // fail fast if the symbol is invalid
  const [hist, intra, idx, announcements] = await Promise.all([histP, intraP, idxP, annP]);
  const news = await getNews(sym, quote.v.name).catch(() => [] as NewsItem[]);

  const sources = [
    `Live quote: ${quote.fromNse ? 'NSE India' : 'backup feed (NSE unreachable)'}`,
    `Price history: ${hist.fromNse ? 'NSE India' : 'backup feed'} (${hist.v.length} sessions)`,
    `Intraday chart: ${intra.v.length ? (intra.fromNse ? 'NSE India' : 'backup feed') : 'not available (market closed?)'}`,
    `Exchange filings: ${announcements.length ? `NSE (${announcements.length})` : 'none / unavailable'}`,
    `News: ${news.length} articles from worldwide publishers (Google News)`,
  ];

  const report = analyze({
    quote: quote.v,
    daily: hist.v,
    intraday: intra.v,
    index: idx.v,
    news,
    announcements,
    capital: opts.capital,
    riskPct: opts.riskPct,
  });
  if (!quote.fromNse) report.dataNotes.unshift('NSE website could not be reached from your network, so a backup feed of NSE prices was used.');

  return { quote: quote.v, daily: hist.v, intraday: intra.v, news, announcements, report, sources };
}

/** Quick quote for list rows (NSE first, backup if NSE is unreachable). */
export function quickQuote(symbol: string): Promise<Quote> {
  const sym = symbol.toUpperCase();
  return cached(`q:${sym}`, 20 * 1000, () => withFallback(() => getQuote(sym), () => fbQuote(sym))).then((r) => r.v);
}
