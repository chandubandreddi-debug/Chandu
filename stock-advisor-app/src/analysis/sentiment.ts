// Lightweight finance-tuned lexicon sentiment scorer for news headlines.
// Returns a score in [-1, 1].

const POS: Record<string, number> = {
  surge: 2, surges: 2, soar: 2, soars: 2, jump: 1.5, jumps: 1.5, rally: 1.5, rallies: 1.5, gain: 1, gains: 1,
  rise: 1, rises: 1, climbs: 1, up: 0.5, high: 0.5, record: 1.5, beat: 1.5, beats: 1.5, outperform: 1.5,
  upgrade: 2, upgrades: 2, upgraded: 2, buy: 1, bullish: 2, strong: 1, robust: 1, growth: 1, profit: 1,
  profits: 1, 'profit rises': 2, expansion: 1, expands: 1, wins: 1.5, win: 1, order: 1, orders: 1, contract: 1,
  approval: 1.5, approved: 1.5, dividend: 1, bonus: 1.5, buyback: 1.5, acquisition: 0.5, acquires: 0.5,
  partnership: 1, launch: 0.5, launches: 0.5, target: 0.3, raised: 1, raises: 1, positive: 1, optimistic: 1,
  recovery: 1, rebound: 1.5, rebounds: 1.5, breakout: 1.5, 'all-time high': 2, inflows: 1, stake: 0.5,
  accumulate: 1, overweight: 1.5, margin: 0.3, improves: 1, improved: 1, boost: 1, boosts: 1,
};

const NEG: Record<string, number> = {
  fall: 1.5, falls: 1.5, drop: 1.5, drops: 1.5, plunge: 2, plunges: 2, crash: 2.5, slump: 2, slumps: 2,
  decline: 1, declines: 1, down: 0.5, low: 0.5, loss: 1.5, losses: 1.5, miss: 1.5, misses: 1.5, weak: 1,
  downgrade: 2, downgrades: 2, downgraded: 2, sell: 1, bearish: 2, underperform: 1.5, underweight: 1.5,
  fraud: 3, probe: 2, raid: 2, penalty: 1.5, fine: 1, fined: 1.5, ban: 2, default: 2.5, debt: 0.5,
  lawsuit: 1.5, resigns: 1.5, resignation: 1.5, pledge: 1, pledged: 1, slowdown: 1.5, cut: 1, cuts: 1,
  concern: 1, concerns: 1, risk: 0.5, warning: 1.5, outflows: 1, selloff: 2, 'sell-off': 2, tumbles: 2,
  tumble: 2, sinks: 2, sink: 1.5, slides: 1.5, slide: 1, lower: 0.5, sebi: 0.5, notice: 0.5, halt: 1.5,
  strike: 1, layoffs: 1, 'block deal': 0.5, negative: 1, pressure: 1, volatile: 0.5,
};

const NEGATORS = new Set(['not', 'no', 'never', "isn't", "doesn't", 'without', 'fails', 'failed']);

export function scoreText(text: string): number {
  const lower = text.toLowerCase();
  const words = lower.replace(/[^a-z0-9\-\s']/g, ' ').split(/\s+/).filter(Boolean);
  let score = 0;
  let hits = 0;
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const negated = i > 0 && NEGATORS.has(words[i - 1]);
    const p = POS[w] ?? 0;
    const n = NEG[w] ?? 0;
    if (p || n) {
      const s = p - n;
      score += negated ? -s : s;
      hits++;
    }
  }
  for (const phrase of ['all-time high', 'profit rises', 'sell-off', 'block deal']) {
    if (lower.includes(phrase)) {
      score += (POS[phrase] ?? 0) - (NEG[phrase] ?? 0);
      hits++;
    }
  }
  if (!hits) return 0;
  return Math.max(-1, Math.min(1, score / (hits + 2)));
}

/** Recency-weighted average sentiment (half-life ~3 days) */
export function aggregateSentiment(items: { sentiment: number; published: number }[], now = Date.now()) {
  if (!items.length) return { score: 0, positive: 0, negative: 0, neutral: 0 };
  let w = 0, s = 0, positive = 0, negative = 0, neutral = 0;
  for (const it of items) {
    const ageDays = Math.max(0, (now - it.published) / 86400000);
    const weight = Math.pow(0.5, ageDays / 3);
    w += weight;
    s += it.sentiment * weight;
    if (it.sentiment > 0.1) positive++;
    else if (it.sentiment < -0.1) negative++;
    else neutral++;
  }
  return { score: w ? s / w : 0, positive, negative, neutral };
}
