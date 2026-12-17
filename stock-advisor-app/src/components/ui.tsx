import { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View, ViewStyle } from 'react-native';
import type { KeyValue, Reason } from '../analysis/types';
import { actionColors, toneColor, useTheme } from '../lib/theme';

export function Card({ children, style, title, right }: { children: ReactNode; style?: ViewStyle; title?: string; right?: ReactNode }) {
  const t = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: t.card, borderColor: t.border }, style]}>
      {title ? (
        <View style={styles.cardHead}>
          <Text style={[styles.cardTitle, { color: t.text }]}>{title}</Text>
          {right}
        </View>
      ) : null}
      {children}
    </View>
  );
}

export function Badge({ label, big }: { label: string; big?: boolean }) {
  const t = useTheme();
  const c = actionColors(t, label);
  return (
    <View style={[styles.badge, { backgroundColor: c.bg }, big && { paddingHorizontal: 14, paddingVertical: 7 }]}>
      <Text style={[styles.badgeText, { color: c.fg }, big && { fontSize: 18 }]}>{label}</Text>
    </View>
  );
}

export function KVGrid({ items }: { items: KeyValue[] }) {
  const t = useTheme();
  return (
    <View style={styles.grid}>
      {items.map((kv) => (
        <View key={kv.label} style={[styles.kv, { borderColor: t.border }]}>
          <Text style={[styles.kvLabel, { color: t.sub }]}>{kv.label}</Text>
          <Text style={[styles.kvValue, { color: toneColor(t, kv.tone) }]} numberOfLines={2}>
            {kv.value}
          </Text>
        </View>
      ))}
    </View>
  );
}

export function Reasons({ items }: { items: Reason[] }) {
  const t = useTheme();
  return (
    <View style={{ gap: 8 }}>
      {items.map((r, i) => (
        <View key={i} style={styles.reason}>
          <Text style={{ color: r.impact === 'positive' ? t.green : r.impact === 'negative' ? t.red : t.amber, fontSize: 14, width: 18 }}>
            {r.impact === 'positive' ? '▲' : r.impact === 'negative' ? '▼' : '●'}
          </Text>
          <Text style={[styles.reasonText, { color: t.text }]}>{r.text}</Text>
        </View>
      ))}
    </View>
  );
}

export function Bullets({ items, color }: { items: string[]; color?: string }) {
  const t = useTheme();
  return (
    <View style={{ gap: 6 }}>
      {items.map((s, i) => (
        <View key={i} style={styles.reason}>
          <Text style={{ color: color ?? t.accent, width: 18 }}>•</Text>
          <Text style={[styles.reasonText, { color: t.text }]}>{s}</Text>
        </View>
      ))}
    </View>
  );
}

export function Segmented<T extends string>({ options, value, onChange }: { options: T[]; value: T; onChange: (v: T) => void }) {
  const t = useTheme();
  return (
    <View style={[styles.seg, { backgroundColor: t.card2, borderColor: t.border }]}>
      {options.map((o) => {
        const active = o === value;
        return (
          <Pressable
            key={o}
            onPress={() => onChange(o)}
            style={[styles.segItem, active && { backgroundColor: t.accent }]}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
          >
            <Text style={{ color: active ? '#fff' : t.sub, fontWeight: '600', fontSize: 13 }} numberOfLines={1}>
              {o}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** Horizontal score bar from -100..100 */
export function ScoreBar({ label, value }: { label: string; value: number }) {
  const t = useTheme();
  const w = Math.min(50, (Math.abs(value) / 100) * 50);
  const color = value > 10 ? t.green : value < -10 ? t.red : t.amber;
  return (
    <View style={{ marginBottom: 10 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 }}>
        <Text style={{ color: t.sub, fontSize: 13 }}>{label}</Text>
        <Text style={{ color, fontSize: 13, fontWeight: '700' }}>{value > 0 ? '+' : ''}{Math.round(value)}</Text>
      </View>
      <View style={{ height: 8, backgroundColor: t.card2, borderRadius: 4, overflow: 'hidden' }}>
        <View style={{ position: 'absolute', left: '50%', width: 1, top: 0, bottom: 0, backgroundColor: t.faint }} />
        <View
          style={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            backgroundColor: color,
            borderRadius: 4,
            width: `${w}%`,
            left: value >= 0 ? '50%' : `${50 - w}%`,
          }}
        />
      </View>
    </View>
  );
}

export function Row({ label, value, color }: { label: string; value: string; color?: string }) {
  const t = useTheme();
  return (
    <View style={styles.row}>
      <Text style={{ color: t.sub, fontSize: 14 }}>{label}</Text>
      <Text style={{ color: color ?? t.text, fontSize: 14, fontWeight: '600', flexShrink: 1, textAlign: 'right', marginLeft: 12 }}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 16, borderWidth: 1, padding: 16, marginBottom: 14 },
  cardHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 },
  cardTitle: { fontSize: 16, fontWeight: '700' },
  badge: { borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, alignSelf: 'flex-start' },
  badgeText: { fontWeight: '800', fontSize: 12, letterSpacing: 0.5 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -4 },
  kv: { width: '50%', paddingHorizontal: 4, paddingVertical: 8, borderBottomWidth: StyleSheet.hairlineWidth },
  kvLabel: { fontSize: 12, marginBottom: 3 },
  kvValue: { fontSize: 14, fontWeight: '600' },
  reason: { flexDirection: 'row', alignItems: 'flex-start' },
  reasonText: { flex: 1, fontSize: 14, lineHeight: 20 },
  seg: { flexDirection: 'row', borderRadius: 12, borderWidth: 1, padding: 3, marginBottom: 14 },
  segItem: { flex: 1, paddingVertical: 8, borderRadius: 9, alignItems: 'center' },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 7 },
});
