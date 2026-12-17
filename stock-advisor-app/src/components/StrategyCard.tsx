import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';
import type { Prediction, Strategy } from '../analysis/types';
import { inr, pct } from '../lib/format';
import { useTheme } from '../lib/theme';
import { Badge, Bullets, Card, Reasons, Row } from './ui';

export function StrategyCard({ s, icon }: { s: Strategy; icon: string }) {
  const t = useTheme();
  const [open, setOpen] = useState(true);
  return (
    <Card>
      <Pressable onPress={() => setOpen(!open)} accessibilityRole="button">
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <View style={{ flex: 1, paddingRight: 8 }}>
            <Text style={{ color: t.sub, fontSize: 12, marginBottom: 2 }}>{icon}  {s.horizon}</Text>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
              <Badge label={s.action} />
              <Text style={{ color: t.sub, fontSize: 12 }}>Confidence {s.confidence}%</Text>
            </View>
          </View>
          <Text style={{ color: t.faint, fontSize: 18 }}>{open ? '▾' : '▸'}</Text>
        </View>
      </Pressable>
      <Text style={{ color: t.text, fontSize: 14, lineHeight: 20, marginTop: 10 }}>{s.summary}</Text>
      {open ? (
        <View style={{ marginTop: 10 }}>
          <View style={{ backgroundColor: t.card2, borderRadius: 12, padding: 12, marginBottom: 12 }}>
            {s.entry ? <Row label="Entry" value={s.entry} /> : null}
            {s.stopLoss ? <Row label="Stop loss" value={inr(s.stopLoss)} color={t.red} /> : null}
            {s.targets?.length ? <Row label="Targets" value={s.targets.map((x) => inr(x)).join('  →  ')} color={t.green} /> : null}
            {s.riskReward ? <Row label="Risk : Reward" value={`1 : ${s.riskReward}`} /> : null}
            {s.holding ? <Row label="Holding" value={s.holding} /> : null}
          </View>
          <Text style={{ color: t.sub, fontSize: 12, fontWeight: '700', marginBottom: 6, letterSpacing: 0.5 }}>WHY</Text>
          <Reasons items={s.reasons} />
          <Text style={{ color: t.sub, fontSize: 12, fontWeight: '700', marginVertical: 8, letterSpacing: 0.5 }}>RULES TO FOLLOW</Text>
          <Bullets items={s.rules} />
        </View>
      ) : null}
    </Card>
  );
}

export function PredictionRow({ p, price }: { p: Prediction; price: number }) {
  const t = useTheme();
  const up = p.expected >= price;
  const span = p.high - p.low || 1;
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - p.low) / span) * 100))}%` as const;
  return (
    <View style={{ paddingVertical: 12, borderBottomWidth: 1, borderColor: t.border }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <Text style={{ color: t.text, fontWeight: '700', fontSize: 15 }}>{p.horizon}</Text>
        <Text style={{ color: up ? t.green : t.red, fontWeight: '800', fontSize: 16 }}>
          {inr(p.expected)} <Text style={{ fontSize: 12 }}>({pct(p.changePct)})</Text>
        </Text>
      </View>
      <View style={{ height: 6, backgroundColor: t.card2, borderRadius: 3, marginVertical: 10 }}>
        <View style={{ position: 'absolute', left: 0, right: 0, top: 0, bottom: 0, borderRadius: 3, backgroundColor: up ? t.greenBg : t.redBg }} />
        <View style={{ position: 'absolute', left: pos(price), width: 2, top: -4, bottom: -4, backgroundColor: t.sub }} />
        <View style={{ position: 'absolute', left: pos(p.expected), width: 10, height: 10, marginLeft: -5, top: -2, borderRadius: 5, backgroundColor: up ? t.green : t.red }} />
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={{ color: t.sub, fontSize: 12 }}>Low {inr(p.low)}</Text>
        <Text style={{ color: t.sub, fontSize: 12 }}>Chance of rise {p.probabilityUp}%</Text>
        <Text style={{ color: t.sub, fontSize: 12 }}>High {inr(p.high)}</Text>
      </View>
      <Text style={{ color: t.faint, fontSize: 11, marginTop: 6 }}>{p.basis}</Text>
    </View>
  );
}
