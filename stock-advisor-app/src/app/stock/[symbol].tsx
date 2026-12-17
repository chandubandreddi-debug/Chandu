import * as Haptics from 'expo-haptics';
import { Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Linking, Platform, Pressable, RefreshControl, ScrollView, Share, Text, View } from 'react-native';
import { loadStock, StockBundle } from '../../api/stock';
import { PriceChart } from '../../components/PriceChart';
import { PredictionRow, StrategyCard } from '../../components/StrategyCard';
import { Badge, Bullets, Card, KVGrid, Reasons, Row, ScoreBar, Segmented } from '../../components/ui';
import { inr, num, pct, timeAgo } from '../../lib/format';
import { useSettings, useWatchlist } from '../../lib/storage';
import { actionColors, useTheme } from '../../lib/theme';

type Tab = 'Summary' | 'Strategy' | 'Predict' | 'News' | 'Data';

export default function StockScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol: string }>();
  const symbol = String(raw ?? '').toUpperCase();
  const { settings } = useSettings();
  const watch = useWatchlist();
  const [data, setData] = useState<StockBundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [tab, setTab] = useState<Tab>('Summary');
  const [updated, setUpdated] = useState(0);
  const [, force] = useState(0);
  const active = useRef(true);

  const load = useCallback(
    async (forceFresh = false) => {
      try {
        const b = await loadStock(symbol, { capital: settings.capital, riskPct: settings.riskPct, force: forceFresh });
        if (!active.current) return;
        setData(b);
        setError(null);
        setUpdated(Date.now());
      } catch (e: any) {
        if (active.current) setError(e?.message ?? 'Could not load data');
      } finally {
        if (active.current) setLoading(false);
      }
    },
    [symbol, settings.capital, settings.riskPct],
  );

  useEffect(() => {
    active.current = true;
    // Data fetch on mount: state is only set after the network calls resolve.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
    return () => {
      active.current = false;
    };
  }, [load]);

  // Live auto-refresh while the screen is in the foreground.
  useEffect(() => {
    if (!settings.autoRefreshSec) return;
    const id = setInterval(() => {
      if (AppState.currentState === 'active') load();
      force((x) => x + 1);
    }, settings.autoRefreshSec * 1000);
    return () => clearInterval(id);
  }, [load, settings.autoRefreshSec]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load(true);
    setRefreshing(false);
  };

  const share = () => {
    if (!data) return;
    const r = data.report;
    Share.share({
      message:
        `${data.quote.name} (${symbol}) ${inr(data.quote.lastPrice)} — ${r.verdict} (${r.verdictConfidence}%)\n` +
        `Long term: ${r.longTerm.action} • Swing: ${r.shortTerm.action} • Intraday: ${r.intraday.action}\n` +
        `Next day est. ${inr(r.predictions[0].expected)} (${inr(r.predictions[0].low)}–${inr(r.predictions[0].high)})\n` +
        `via StockSense NSE — educational, not investment advice.`,
    });
  };

  const header = (
    <Stack.Screen
      options={{
        title: symbol,
        headerRight: () => (
          <View style={{ flexDirection: 'row', gap: 18 }}>
            <Pressable onPress={share} hitSlop={10} accessibilityLabel="Share">
              <Text style={{ color: t.text, fontSize: 18 }}>⤴︎</Text>
            </Pressable>
            <Pressable
              hitSlop={10}
              accessibilityLabel="Toggle watchlist"
              onPress={() => {
                if (Platform.OS !== 'web') Haptics.selectionAsync();
                watch.toggle(symbol);
              }}
            >
              <Text style={{ color: watch.has(symbol) ? t.amber : t.text, fontSize: 20 }}>{watch.has(symbol) ? '★' : '☆'}</Text>
            </Pressable>
          </View>
        ),
      }}
    />
  );

  if (loading && !data) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: t.bg, padding: 24 }}>
        {header}
        <ActivityIndicator size="large" color={t.accent} />
        <Text style={{ color: t.sub, marginTop: 14, textAlign: 'center' }}>
          Fetching live NSE quote, 15 months of history,{'\n'}exchange filings and worldwide news…
        </Text>
      </View>
    );
  }

  if (error && !data) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: t.bg, padding: 24 }}>
        {header}
        <Text style={{ color: t.text, fontSize: 18, fontWeight: '700', marginBottom: 8 }}>Couldn’t analyse {symbol}</Text>
        <Text style={{ color: t.sub, textAlign: 'center', marginBottom: 18 }}>
          {error}. Check the NSE symbol (e.g. TATASTEEL, not “Tata Steel”) and your internet connection.
        </Text>
        <Pressable onPress={() => { setLoading(true); load(true); }} style={{ backgroundColor: t.accent, paddingHorizontal: 22, paddingVertical: 12, borderRadius: 12 }}>
          <Text style={{ color: '#fff', fontWeight: '700' }}>Try again</Text>
        </Pressable>
      </View>
    );
  }

  if (!data) return null;
  const { quote: q, report: r } = data;
  const up = q.change >= 0;
  const vc = actionColors(t, r.verdict);

  return (
    <ScrollView
      style={{ backgroundColor: t.bg }}
      contentContainerStyle={{ padding: 16, paddingBottom: 48 }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={t.sub} />}
    >
      {header}
      {/* Price header */}
      <Text style={{ color: t.sub, fontSize: 14 }} numberOfLines={1}>
        {q.name}{q.industry ? ` • ${q.industry}` : ''}
      </Text>
      <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 10, marginTop: 4 }}>
        <Text style={{ color: t.text, fontSize: 34, fontWeight: '800' }}>{inr(q.lastPrice)}</Text>
        <Text style={{ color: up ? t.green : t.red, fontSize: 16, fontWeight: '700' }}>
          {up ? '+' : ''}{num(q.change)} ({pct(q.pChange)})
        </Text>
      </View>
      <Text style={{ color: t.faint, fontSize: 12, marginBottom: 12 }}>
        {q.source === 'NSE' ? '● NSE live' : '● Backup feed'} • updated {timeAgo(updated)}{q.lastUpdate ? ` • NSE time ${q.lastUpdate}` : ''}
      </Text>

      {/* Verdict hero */}
      <View style={{ backgroundColor: vc.bg, borderRadius: 18, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: vc.fg + '55' }}>
        <Text style={{ color: t.sub, fontSize: 12, fontWeight: '700', letterSpacing: 0.6 }}>OVERALL VERDICT</Text>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 6 }}>
          <Text style={{ color: vc.fg, fontSize: 30, fontWeight: '900' }}>{r.verdict}</Text>
          <View style={{ alignItems: 'flex-end' }}>
            <Text style={{ color: t.text, fontSize: 22, fontWeight: '800' }}>{r.verdictConfidence}%</Text>
            <Text style={{ color: t.sub, fontSize: 11 }}>confidence</Text>
          </View>
        </View>
        <Text style={{ color: t.text, fontSize: 14, lineHeight: 20, marginTop: 8 }}>{r.oneLine}</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
          {[
            ['Long term', r.longTerm.action],
            ['Swing', r.shortTerm.action],
            ['Intraday', r.intraday.action],
            ['StockSense', r.aiStrategy.action],
          ].map(([k, v]) => (
            <View key={k} style={{ backgroundColor: t.card, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 6, flexDirection: 'row', alignItems: 'center', gap: 6 }}>
              <Text style={{ color: t.sub, fontSize: 12 }}>{k}</Text>
              <Text style={{ color: actionColors(t, v).fg, fontSize: 12, fontWeight: '800' }}>{v}</Text>
            </View>
          ))}
        </View>
      </View>

      <Segmented options={['Summary', 'Strategy', 'Predict', 'News', 'Data'] as Tab[]} value={tab} onChange={setTab} />

      {tab === 'Summary' && (
        <>
          <Card>
            <PriceChart daily={data.daily} intraday={data.intraday} prevClose={q.prevClose} levels={r.levels} />
          </Card>
          <Card title="Key values">
            <KVGrid items={r.keyValues} />
          </Card>
          <Card title="Why this decision?">
            <Reasons items={r.why} />
          </Card>
          <Card title="Score card" right={<Text style={{ color: t.faint, fontSize: 12 }}>−100 bearish … +100 bullish</Text>}>
            <ScoreBar label="Overall" value={r.scores.overall} />
            <ScoreBar label="Trend" value={r.scores.trend} />
            <ScoreBar label="Momentum" value={r.scores.momentum} />
            <ScoreBar label="Volume / delivery" value={r.scores.volume} />
            <ScoreBar label="Valuation" value={r.scores.valuation} />
            <ScoreBar label="News sentiment" value={r.scores.sentiment} />
          </Card>
          <Card title="⚠︎ Risks to watch">
            <Bullets items={r.risks} color={t.amber} />
          </Card>
        </>
      )}

      {tab === 'Strategy' && (
        <>
          <StrategyCard s={r.longTerm} icon="🏦" />
          <StrategyCard s={r.shortTerm} icon="📈" />
          <StrategyCard s={r.intraday} icon="⚡" />
          <StrategyCard s={r.aiStrategy} icon="🤖" />
          <Card title="Key levels">
            {r.levels.map((l) => (
              <Row key={l.label} label={l.label} value={inr(l.value)} color={/Resist|R1|TC/.test(l.label) ? t.red : /Support|S1|BC/.test(l.label) ? t.green : t.text} />
            ))}
          </Card>
        </>
      )}

      {tab === 'Predict' && (
        <>
          <Card title="Price outlook">
            <Text style={{ color: t.sub, fontSize: 13, lineHeight: 19, marginBottom: 4 }}>
              Expected price with the likely range (≈68% probability) for each horizon. Built from trend, momentum,
              composite score and the stock’s own volatility.
            </Text>
            {r.predictions.map((p) => (
              <PredictionRow key={p.horizon} p={p} price={q.lastPrice} />
            ))}
          </Card>
          <Card title="How to read this">
            <Bullets
              items={[
                'Expected = most likely price; Low/High = the range the price stays in about 2 out of 3 times.',
                '“Chance of rise” is the model’s probability that price ends higher than today.',
                'Short horizons are close to a coin-flip for every stock — use levels and stop losses, not predictions alone.',
                'Long-term outlook leans on the market’s historic ~11% yearly return, adjusted by this stock’s trend and score.',
              ]}
            />
          </Card>
        </>
      )}

      {tab === 'News' && (
        <>
          {data.announcements.length ? (
            <Card title="NSE exchange filings">
              {data.announcements.slice(0, 8).map((a, i) => (
                <Pressable
                  key={i}
                  onPress={() => a.attachment && Linking.openURL(a.attachment)}
                  style={{ paddingVertical: 10, borderBottomWidth: 1, borderColor: t.border }}
                >
                  <Text style={{ color: t.text, fontWeight: '600' }}>{a.subject}</Text>
                  {a.detail ? <Text style={{ color: t.sub, fontSize: 13, marginTop: 2 }} numberOfLines={3}>{a.detail}</Text> : null}
                  <Text style={{ color: t.faint, fontSize: 11, marginTop: 4 }}>{a.date}</Text>
                </Pressable>
              ))}
            </Card>
          ) : null}
          <Card title={`Worldwide news (${data.news.length})`}>
            {data.news.length === 0 ? <Text style={{ color: t.sub }}>No recent news found.</Text> : null}
            {data.news.map((n, i) => (
              <Pressable key={i} onPress={() => Linking.openURL(n.link)} style={{ paddingVertical: 10, borderBottomWidth: 1, borderColor: t.border, flexDirection: 'row', gap: 10 }}>
                <View style={{ width: 4, borderRadius: 2, backgroundColor: n.sentiment > 0.1 ? t.green : n.sentiment < -0.1 ? t.red : t.faint }} />
                <View style={{ flex: 1 }}>
                  <Text style={{ color: t.text, fontSize: 14, lineHeight: 19 }}>{n.title}</Text>
                  <Text style={{ color: t.faint, fontSize: 11, marginTop: 4 }}>
                    {n.source} • {timeAgo(n.published)} • {n.sentiment > 0.1 ? 'Positive' : n.sentiment < -0.1 ? 'Negative' : 'Neutral'}
                  </Text>
                </View>
              </Pressable>
            ))}
          </Card>
        </>
      )}

      {tab === 'Data' && (
        <>
          <Card title="Technical indicators">
            <KVGrid items={r.technicals} />
          </Card>
          <Card title="Data sources">
            <Bullets items={data.sources} />
            {r.dataNotes.length ? (
              <View style={{ marginTop: 10 }}>
                <Bullets items={r.dataNotes} color={t.amber} />
              </View>
            ) : null}
          </Card>
          <Card title="Company">
            <Row label="Symbol" value={q.symbol} />
            {q.isin ? <Row label="ISIN" value={q.isin} /> : null}
            {q.sector ? <Row label="Sector" value={q.sector} /> : null}
            {q.industry ? <Row label="Industry" value={q.industry} /> : null}
            {q.listingDate ? <Row label="Listed" value={q.listingDate} /> : null}
            {q.faceValue ? <Row label="Face value" value={inr(q.faceValue)} /> : null}
            {q.upperCircuit ? <Row label="Circuit band" value={`${inr(q.lowerCircuit)} – ${inr(q.upperCircuit)}`} /> : null}
          </Card>
        </>
      )}

      <View style={{ alignItems: 'center', marginTop: 4 }}>
        <Badge label="EDUCATIONAL — NOT ADVICE" />
        <Text style={{ color: t.faint, fontSize: 11, textAlign: 'center', marginTop: 8, lineHeight: 16 }}>
          Automated model output. Not a SEBI-registered recommendation. Verify prices with your broker and consult a
          registered adviser before investing.
        </Text>
      </View>
    </ScrollView>
  );
}
