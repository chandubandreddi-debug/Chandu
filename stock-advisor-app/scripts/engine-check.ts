// Sanity check of the analysis engine on real NSE prices (via the backup feed, since NSE blocks cloud servers).
// Usage: npm run test:engine -- RELIANCE TCS
import { analyze } from '../src/analysis/engine';
import { fbHistory, fbIndex, fbQuote } from '../src/api/fallback';
import { getNews } from '../src/api/news';

async function main() {
  const syms = process.argv.slice(2).length ? process.argv.slice(2) : ['RELIANCE', 'TATAMOTORS', 'INFY'];
  const index = await fbIndex();
  for (const s of syms) {
    const [quote, daily] = await Promise.all([fbQuote(s), fbHistory(s)]);
    const news = await getNews(s, quote.name).catch(() => []);
    const r = analyze({ quote, daily, index, news });
    const bad = JSON.stringify(r).match(/NaN|Infinity/g);
    console.log(`\n=== ${s} ${quote.name} ₹${quote.lastPrice} | ${daily.length} bars | ${news.length} news ===`);
    console.log(r.verdict, r.verdictConfidence + '%', '|', r.oneLine);
    console.log('scores', Object.fromEntries(Object.entries(r.scores).map(([k, v]) => [k, Math.round(v)])));
    for (const st of [r.longTerm, r.shortTerm, r.intraday, r.aiStrategy])
      console.log(`- ${st.horizon}: ${st.action} (${st.confidence}%) entry=${st.entry} SL=${st.stopLoss} T=${st.targets} RR=${st.riskReward}`);
    for (const p of r.predictions) console.log(`  ${p.horizon}: ${p.expected} [${p.low}-${p.high}] ${p.changePct.toFixed(2)}% up=${p.probabilityUp}%`);
    console.log('news sample:', news.slice(0, 3).map((n) => `${n.sentiment.toFixed(2)} ${n.title}`));
    if (bad) console.log('!! non-finite values in report:', bad.length);
  }
}
main().catch((e) => { console.error(e); process.exit(1); });
