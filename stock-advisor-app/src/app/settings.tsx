import Constants from 'expo-constants';
import { useState } from 'react';
import { ScrollView, Text, TextInput, View } from 'react-native';
import { clearCache } from '../api/http';
import { Bullets, Card, Segmented } from '../components/ui';
import { DISCLAIMER, PRIVACY } from '../lib/legal';
import { useSettings } from '../lib/storage';
import { useTheme } from '../lib/theme';

function CapitalInput({ initial, onCommit }: { initial: number; onCommit: (v: number) => void }) {
  const t = useTheme();
  const [capital, setCapital] = useState(String(initial));
  const commit = () => {
    const v = Math.max(1000, Math.round(Number(capital.replace(/[^0-9]/g, '')) || initial));
    setCapital(String(v));
    onCommit(v);
  };
  return (
    <TextInput
      value={capital}
      onChangeText={setCapital}
      onEndEditing={commit}
      onSubmitEditing={commit}
      keyboardType="number-pad"
      style={{ color: t.text, backgroundColor: t.card2, borderRadius: 10, padding: 12, fontSize: 16, marginBottom: 14 }}
    />
  );
}

export default function Settings() {
  const t = useTheme();
  const { settings, save } = useSettings();

  return (
    <ScrollView style={{ backgroundColor: t.bg }} contentContainerStyle={{ padding: 16, paddingBottom: 48 }}>
      <Card title="Position sizing">
        <Text style={{ color: t.sub, fontSize: 13, marginBottom: 6 }}>Trading capital (₹) — used to suggest quantity</Text>
        <CapitalInput
          key={settings.capital}
          initial={settings.capital}
          onCommit={(v) => {
            save({ ...settings, capital: v });
            clearCache();
          }}
        />
        <Text style={{ color: t.sub, fontSize: 13, marginBottom: 6 }}>Risk per trade</Text>
        <Segmented
          options={['0.5%', '1%', '2%']}
          value={`${settings.riskPct}%`}
          onChange={(v) => {
            save({ ...settings, riskPct: parseFloat(v) });
            clearCache();
          }}
        />
        <Text style={{ color: t.sub, fontSize: 13, marginBottom: 6 }}>Live auto-refresh</Text>
        <Segmented
          options={['Off', '15s', '30s', '60s']}
          value={settings.autoRefreshSec ? `${settings.autoRefreshSec}s` : 'Off'}
          onChange={(v) => save({ ...settings, autoRefreshSec: v === 'Off' ? 0 : parseInt(v, 10) })}
        />
      </Card>

      <Card title="How StockSense decides">
        <Bullets
          items={[
            'Trend (30%): 20/50/200-day averages, 60-day regression slope, ADX/DMI.',
            'Momentum (25%): RSI, MACD, Stochastic, 1-month return and relative strength vs NIFTY 50.',
            'News sentiment (20%): recency-weighted tone of worldwide headlines and NSE corporate filings.',
            'Valuation (15%): P/E vs sector P/E, distance from 52-week high/low.',
            'Volume (10%): OBV, Money Flow Index, volume surge and delivery %.',
            'Intraday plans use CPR, floor pivots, VWAP and the 15-minute opening range; swing plans use ATR-based stops and support/resistance clusters.',
          ]}
        />
      </Card>

      <Card title="Disclaimer">
        {DISCLAIMER.map((p, i) => (
          <Text key={i} style={{ color: t.sub, fontSize: 13, lineHeight: 19, marginBottom: 8 }}>{p}</Text>
        ))}
      </Card>

      <Card title="Privacy">
        <Bullets items={PRIVACY} />
      </Card>

      <View style={{ alignItems: 'center' }}>
        <Text style={{ color: t.faint, fontSize: 12 }}>StockSense NSE v{Constants.expoConfig?.version ?? '1.0.0'}</Text>
      </View>
    </ScrollView>
  );
}
