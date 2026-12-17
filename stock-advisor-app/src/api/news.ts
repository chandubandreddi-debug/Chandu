/**
 * Worldwide news via Google News RSS (aggregates Reuters, Bloomberg, ET, Mint, Moneycontrol,
 * Business Standard, CNBC, etc.). Two editions are queried: India and Global.
 */
import type { NewsItem } from '../analysis/types';
import { scoreText } from '../analysis/sentiment';
import { BROWSER_UA, cached, fetchWithTimeout } from './http';

const decode = (s: string) =>
  s
    .replace(/<!\[CDATA\[(.*?)\]\]>/gs, '$1')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/<[^>]+>/g, '')
    .trim();

const tag = (xml: string, name: string) => {
  const m = xml.match(new RegExp(`<${name}[^>]*>([\\s\\S]*?)</${name}>`));
  return m ? decode(m[1]) : '';
};

export function parseRss(xml: string): NewsItem[] {
  const items = xml.split('<item>').slice(1);
  return items.map((raw) => {
    const it = raw.split('</item>')[0];
    let title = tag(it, 'title');
    const source = tag(it, 'source');
    if (source && title.endsWith(` - ${source}`)) title = title.slice(0, -(source.length + 3));
    const published = Date.parse(tag(it, 'pubDate')) || Date.now();
    return { title, link: tag(it, 'link'), source: source || 'News', published, sentiment: scoreText(title) };
  });
}

async function feed(query: string, edition: 'IN' | 'US'): Promise<NewsItem[]> {
  const params = edition === 'IN' ? 'hl=en-IN&gl=IN&ceid=IN:en' : 'hl=en-US&gl=US&ceid=US:en';
  const url = `https://news.google.com/rss/search?q=${encodeURIComponent(query)}&${params}`;
  const res = await fetchWithTimeout(url, { headers: { 'User-Agent': BROWSER_UA } });
  if (!res.ok) throw new Error(`News ${res.status}`);
  return parseRss(await res.text());
}

const cleanName = (name: string) =>
  name.replace(/\b(limited|ltd\.?|corporation|corp\.?|company|co\.?|india|\(india\))\b/gi, '').replace(/\s+/g, ' ').trim();

export async function getNews(symbol: string, companyName: string): Promise<NewsItem[]> {
  return cached(`news:${symbol}`, 10 * 60 * 1000, async () => {
    const name = cleanName(companyName) || symbol;
    const results = await Promise.allSettled([
      feed(`"${name}" share price when:14d`, 'IN'),
      feed(`${symbol} NSE stock when:14d`, 'IN'),
      feed(`"${name}" when:30d`, 'US'),
    ]);
    const seen = new Set<string>();
    const all: NewsItem[] = [];
    for (const r of results) {
      if (r.status !== 'fulfilled') continue;
      for (const it of r.value) {
        const key = it.title.toLowerCase().slice(0, 70);
        if (seen.has(key)) continue;
        seen.add(key);
        all.push(it);
      }
    }
    return all.sort((a, b) => b.published - a.published).slice(0, 40);
  });
}
