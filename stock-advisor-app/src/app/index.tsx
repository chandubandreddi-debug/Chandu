import { router } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { Quote } from '../analysis/types';
import { getMarketOverview, IndexSnap, searchSymbols, SearchHit } from '../api/nse';
import { quickQuote } from '../api/stock';
import { Card } from '../components/ui';
import { inr, num, pct } from '../lib/format';
import { POPULAR } from '../lib/popular';
import { useRecent, useWatchlist } from '../lib/storage';
import { useTheme } from '../lib/theme';

/** Fallback when NSE's status endpoint is unreachable: NSE hours 9:15–15:30 IST, Mon–Fri (holidays not known). */
function clockStatus() {
  const ist = new Date(Date.now() + (330 + new Date().getTimezoneOffset()) * 60000);
  const m = ist.getHours() * 60 + ist.getMinutes();
  const wk = ist.getDay() >= 1 && ist.getDay() <= 5;
  return wk && m >= 555 && m <= 930 ? 'Open' : 'Closed';
}

function open(symbol: string) {
  router.push({ pathname: '/stock/[symbol]', params: { symbol: symbol.toUpperCase() } });
}

function WatchRow({ symbol, tick }: { symbol: string; tick: number }) {
  const t = useTheme();
  const [q, setQ] = useState<Quote | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    let alive = true;
    quickQuote(symbol)
      .then((v) => alive && (setQ(v), setErr(false)))
      .catch(() => alive && setErr(true));
    return () => {
      alive = false;
    };
  }, [symbol, tick]);
  const up = (q?.change ?? 0) >= 0;
  return (
    <Pressable onPress={() => open(symbol)} style={{ flexDirection: 'row', alignItems: 'center', paddingVertical: 12, borderBottomWidth: 1, borderColor: t.border }}>
      <View style={{ flex: 1 }}>
        <Text style={{ color: t.text, fontWeight: '700', fontSize: 15 }}>{symbol}</Text>
        <Text style={{ color: t.sub, fontSize: 12 }} numberOfLines={1}>{q?.name ?? (err ? 'Could not load' : 'Loading…')}</Text>
      </View>
      {q ? (
        <View style={{ alignItems: 'flex-end' }}>
          <Text style={{ color: t.text, fontWeight: '700', fontSize: 15 }}>{inr(q.lastPrice)}</Text>
          <Text style={{ color: up ? t.green : t.red, fontSize: 12, fontWeight: '600' }}>
            {up ? '+' : ''}{num(q.change)} ({pct(q.pChange)})
          </Text>
        </View>
      ) : err ? null : (
        <ActivityIndicator color={t.sub} />
      )}
    </Pressable>
  );
}

export default function Home() {
  const t = useTheme();
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [market, setMarket] = useState<{ status: string; indices: IndexSnap[] } | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [tick, setTick] = useState(0);
  const { list } = useWatchlist();
  const recent = useRecent();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadMarket = useCallback(() => getMarketOverview().then(setMarket).catch(() => setMarket(null)), []);
  useEffect(() => {
    loadMarket();
    const id = setInterval(() => {
      loadMarket();
      setTick((x) => x + 1);
    }, 60000);
    return () => clearInterval(id);
  }, [loadMarket]);

  const local = useMemo(() => {
    const q = query.trim().toUpperCase();
    if (!q) return [];
    return POPULAR.filter((p) => p.symbol.startsWith(q) || p.name.toUpperCase().split(/[\s&./()-]+/).some((w) => w.startsWith(q))).slice(0, 6);
  }, [query]);

  const onQuery = (text: string) => {
    setQuery(text);
    if (timer.current) clearTimeout(timer.current);
    if (text.trim().length < 2) {
      setHits([]);
      setSearching(false);
      return;
    }
    setSearching(true);
    timer.current = setTimeout(() => {
      searchSymbols(text)
        .then(setHits)
        .catch(() => setHits([]))
        .finally(() => setSearching(false));
    }, 300);
  };

  const results = useMemo(() => {
    const seen = new Set<string>();
    return [...hits, ...local].filter((h) => (seen.has(h.symbol) ? false : (seen.add(h.symbol), true))).slice(0, 10);
  }, [hits, local]);

  const choose = (h: SearchHit) => {
    recent.push(h);
    onQuery('');
    open(h.symbol);
  };

  const submit = () => {
    const q = query.trim();
    if (!q) return;
    choose(results[0] ?? { symbol: q.toUpperCase().replace(/\s+/g, ''), name: q });
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: t.bg }} edges={['top']}>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            tintColor={t.sub}
            onRefresh={async () => {
              setRefreshing(true);
              await loadMarket();
              setTick((x) => x + 1);
              setRefreshing(false);
            }}
          />
        }
      >
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
          <View>
            <Text style={{ color: t.text, fontSize: 26, fontWeight: '800' }}>StockSense</Text>
            <Text style={{ color: t.sub, fontSize: 13 }}>
              NSE live •{' '}
              <Text style={{ color: (market?.status ?? clockStatus()) === 'Open' ? t.green : t.amber, fontWeight: '700' }}>
                Market {market?.status ?? clockStatus()}
              </Text>
            </Text>
          </View>
          <Pressable onPress={() => router.push('/settings')} hitSlop={12} accessibilityLabel="Settings">
            <Text style={{ color: t.sub, fontSize: 24 }}>⚙︎</Text>
          </Pressable>
        </View>

        <View style={{ marginTop: 14, marginBottom: 14 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', backgroundColor: t.card, borderColor: t.border, borderWidth: 1, borderRadius: 14, paddingHorizontal: 14 }}>
            <Text style={{ color: t.faint, fontSize: 16 }}>⌕</Text>
            <TextInput
              value={query}
              onChangeText={onQuery}
              onSubmitEditing={submit}
              placeholder="Search any NSE stock (e.g. Tata Steel, INFY)"
              placeholderTextColor={t.faint}
              autoCapitalize="characters"
              autoCorrect={false}
              returnKeyType="search"
              style={{ flex: 1, color: t.text, fontSize: 16, paddingVertical: 14, paddingHorizontal: 10 }}
            />
            {searching ? <ActivityIndicator color={t.sub} /> : null}
          </View>
          {query.trim().length > 0 ? (
            <View style={{ backgroundColor: t.card, borderColor: t.border, borderWidth: 1, borderRadius: 14, marginTop: 6, overflow: 'hidden' }}>
              {results.map((h) => (
                <Pressable key={h.symbol} onPress={() => choose(h)} style={{ padding: 14, borderBottomWidth: 1, borderColor: t.border }}>
                  <Text style={{ color: t.text, fontWeight: '700' }}>{h.symbol}</Text>
                  <Text style={{ color: t.sub, fontSize: 12 }}>{h.name}</Text>
                </Pressable>
              ))}
              <Pressable onPress={submit} style={{ padding: 14 }}>
                <Text style={{ color: t.accent, fontWeight: '600' }}>Analyse “{query.trim().toUpperCase()}” →</Text>
              </Pressable>
            </View>
          ) : null}
        </View>

        {market?.indices?.length ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: 14, marginHorizontal: -16 }} contentContainerStyle={{ paddingHorizontal: 16, gap: 10 }}>
            {market.indices.map((i) => (
              <View key={i.name} style={{ backgroundColor: t.card, borderColor: t.border, borderWidth: 1, borderRadius: 14, padding: 12, minWidth: 140 }}>
                <Text style={{ color: t.sub, fontSize: 12 }}>{i.name}</Text>
                <Text style={{ color: t.text, fontSize: 16, fontWeight: '700', marginTop: 2 }}>{num(i.last)}</Text>
                <Text style={{ color: i.change >= 0 ? t.green : t.red, fontSize: 12, fontWeight: '600' }}>{pct(i.pChange)}</Text>
              </View>
            ))}
          </ScrollView>
        ) : null}

        <Card title="★ Watchlist" right={<Text style={{ color: t.faint, fontSize: 12 }}>Tap to analyse</Text>}>
          {list.length ? list.map((s) => <WatchRow key={s} symbol={s} tick={tick} />) : (
            <Text style={{ color: t.sub }}>Search a stock and tap ☆ to add it here.</Text>
          )}
        </Card>

        {recent.list.length ? (
          <Card title="Recently viewed">
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
              {recent.list.map((r) => (
                <Pressable key={r.symbol} onPress={() => open(r.symbol)} style={{ backgroundColor: t.card2, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 7 }}>
                  <Text style={{ color: t.text, fontWeight: '600', fontSize: 13 }}>{r.symbol}</Text>
                </Pressable>
              ))}
            </View>
          </Card>
        ) : null}

        <Text style={{ color: t.faint, fontSize: 11, textAlign: 'center', marginTop: 8, lineHeight: 16 }}>
          For education only — not investment advice. Not SEBI-registered.{'\n'}Data: NSE India public website & worldwide news feeds.
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
}
