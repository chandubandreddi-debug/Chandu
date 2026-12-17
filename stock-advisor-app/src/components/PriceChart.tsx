import { useMemo, useState } from 'react';
import { LayoutChangeEvent, Text, View } from 'react-native';
import Svg, { Defs, Line, LinearGradient, Path, Stop, Text as SvgText } from 'react-native-svg';
import type { Candle } from '../analysis/types';
import { sma } from '../analysis/indicators';
import { inr } from '../lib/format';
import { useTheme } from '../lib/theme';
import { Segmented } from './ui';

type Range = '1D' | '1M' | '3M' | '6M' | '1Y';
const PAD = { l: 4, r: 52, t: 10, b: 16 };
const BARS: Record<Exclude<Range, '1D'>, number> = { '1M': 22, '3M': 64, '6M': 127, '1Y': 250 };

export function PriceChart({ daily, intraday, prevClose, levels }: { daily: Candle[]; intraday: Candle[]; prevClose: number; levels?: { label: string; value: number }[] }) {
  const t = useTheme();
  const [range, setRange] = useState<Range>(intraday.length > 5 ? '1D' : '6M');
  const [w, setW] = useState(320);
  const h = 200;

  const { path, area, maPath, min, max, first, lastV, ref } = useMemo(() => {
    const series = range === '1D' ? intraday : daily.slice(-BARS[range]);
    const closes = series.map((c) => c.c);
    const ma = range === '1D' ? [] : sma(daily.map((c) => c.c), 50).slice(-series.length);
    const ref = range === '1D' ? prevClose : closes[0];
    const vals = [...closes, ...ma.filter(Number.isFinite), ...(range === '1D' && ref ? [ref] : [])];
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const span = max - min || 1;
    const x = (i: number) => PAD.l + (i / Math.max(1, closes.length - 1)) * (w - PAD.l - PAD.r);
    const y = (v: number) => PAD.t + (1 - (v - min) / span) * (h - PAD.t - PAD.b);
    const path = closes.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    const area = closes.length ? `${path}L${x(closes.length - 1)},${h - PAD.b}L${x(0)},${h - PAD.b}Z` : '';
    let maPath = '';
    ma.forEach((v, i) => {
      if (!Number.isFinite(v)) return;
      maPath += `${maPath ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    });
    return { path, area, maPath, min, max, first: closes[0], lastV: closes[closes.length - 1], ref };
  }, [range, daily, intraday, prevClose, w]);

  const up = (lastV ?? 0) >= (ref ?? first ?? 0);
  const color = up ? t.green : t.red;
  const span = max - min || 1;
  const y = (v: number) => PAD.t + (1 - (v - min) / span) * (h - PAD.t - PAD.b);
  const visibleLevels = (levels ?? []).filter((l) => l.value >= min && l.value <= max && /Support 1|Resistance 1/.test(l.label));

  return (
    <View>
      <View onLayout={(e: LayoutChangeEvent) => setW(e.nativeEvent.layout.width)} style={{ height: h }}>
        {path ? (
          <Svg width={w} height={h}>
            <Defs>
              <LinearGradient id="g" x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor={color} stopOpacity={0.28} />
                <Stop offset="1" stopColor={color} stopOpacity={0} />
              </LinearGradient>
            </Defs>
            {[0, 0.5, 1].map((f) => {
              const v = max - f * span;
              return (
                <SvgText key={f} x={w - PAD.r + 6} y={y(v) + 4} fill={t.faint} fontSize={10}>
                  {v.toFixed(v > 1000 ? 0 : 1)}
                </SvgText>
              );
            })}
            {range === '1D' && ref ? (
              <Line x1={PAD.l} x2={w - PAD.r} y1={y(ref)} y2={y(ref)} stroke={t.faint} strokeDasharray="4,4" strokeWidth={1} />
            ) : null}
            {visibleLevels.map((l) => (
              <Line key={l.label} x1={PAD.l} x2={w - PAD.r} y1={y(l.value)} y2={y(l.value)} stroke={/Support/.test(l.label) ? t.green : t.red} strokeOpacity={0.45} strokeDasharray="2,5" strokeWidth={1} />
            ))}
            <Path d={area} fill="url(#g)" />
            {maPath ? <Path d={maPath} stroke={t.amber} strokeWidth={1.2} fill="none" strokeOpacity={0.8} /> : null}
            <Path d={path} stroke={color} strokeWidth={2} fill="none" />
          </Svg>
        ) : (
          <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
            <Text style={{ color: t.sub }}>{range === '1D' ? 'Intraday chart not available yet' : 'No data'}</Text>
          </View>
        )}
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginVertical: 8 }}>
        <Text style={{ color: t.sub, fontSize: 12 }}>
          {range === '1D' ? `Prev close ${inr(prevClose)}` : `${range} change `}
          {range !== '1D' && first ? (
            <Text style={{ color, fontWeight: '700' }}>{(((lastV - first) / first) * 100).toFixed(2)}%</Text>
          ) : null}
        </Text>
        {range !== '1D' ? <Text style={{ color: t.amber, fontSize: 12 }}>— 50 DMA</Text> : null}
      </View>
      <Segmented options={['1D', '1M', '3M', '6M', '1Y'] as Range[]} value={range} onChange={setRange} />
    </View>
  );
}
