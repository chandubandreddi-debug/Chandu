import { useColorScheme } from 'react-native';

const dark = {
  bg: '#0B1220',
  card: '#121B2E',
  card2: '#182338',
  border: '#22304A',
  text: '#E8EEF9',
  sub: '#8EA0BF',
  faint: '#5B6B88',
  accent: '#4F8CFF',
  green: '#22C55E',
  red: '#EF4444',
  amber: '#F59E0B',
  greenBg: 'rgba(34,197,94,0.14)',
  redBg: 'rgba(239,68,68,0.14)',
  amberBg: 'rgba(245,158,11,0.14)',
  accentBg: 'rgba(79,140,255,0.14)',
  dark: true,
};

const light: typeof dark = {
  bg: '#F3F6FB',
  card: '#FFFFFF',
  card2: '#F0F4FA',
  border: '#DFE6F1',
  text: '#0E1726',
  sub: '#55657F',
  faint: '#8E9BB0',
  accent: '#2563EB',
  green: '#16A34A',
  red: '#DC2626',
  amber: '#D97706',
  greenBg: 'rgba(22,163,74,0.10)',
  redBg: 'rgba(220,38,38,0.10)',
  amberBg: 'rgba(217,119,6,0.12)',
  accentBg: 'rgba(37,99,235,0.10)',
  dark: false,
};

export type Theme = typeof dark;

export function useTheme(): Theme {
  return useColorScheme() === 'light' ? light : dark;
}

export function toneColor(t: Theme, tone?: 'positive' | 'negative' | 'neutral') {
  return tone === 'positive' ? t.green : tone === 'negative' ? t.red : t.text;
}

export function actionColors(t: Theme, action: string) {
  if (/STRONG BUY|^BUY|ACCUMULATE/.test(action)) return { fg: t.green, bg: t.greenBg };
  if (/SELL|AVOID/.test(action)) return { fg: t.red, bg: t.redBg };
  return { fg: t.amber, bg: t.amberBg };
}
