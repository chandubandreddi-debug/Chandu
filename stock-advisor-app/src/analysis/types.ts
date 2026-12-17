export interface Candle {
  /** epoch ms */
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export interface Quote {
  symbol: string;
  name: string;
  industry?: string;
  sector?: string;
  isin?: string;
  lastPrice: number;
  change: number;
  pChange: number;
  open: number;
  dayHigh: number;
  dayLow: number;
  prevClose: number;
  vwap?: number;
  weekHigh52?: number;
  weekLow52?: number;
  upperCircuit?: number;
  lowerCircuit?: number;
  totalVolume?: number;
  deliveryPct?: number;
  marketCapCr?: number;
  pe?: number;
  sectorPe?: number;
  faceValue?: number;
  listingDate?: string;
  lastUpdate?: string;
  source: 'NSE' | 'Fallback';
}

export interface NewsItem {
  title: string;
  link: string;
  source: string;
  published: number;
  sentiment: number; // -1..1
}

export interface Announcement {
  subject: string;
  detail: string;
  date: string;
  attachment?: string;
  sentiment: number;
}

export type Verdict = 'STRONG BUY' | 'BUY' | 'HOLD' | 'SELL' | 'STRONG SELL';
export type Action = 'BUY' | 'SELL' | 'WAIT' | 'AVOID' | 'ACCUMULATE' | 'HOLD';

export interface Reason {
  text: string;
  impact: 'positive' | 'negative' | 'neutral';
}

export interface Strategy {
  horizon: string;
  action: Action;
  confidence: number; // 0..100
  summary: string;
  entry?: string;
  stopLoss?: number;
  targets?: number[];
  riskReward?: number;
  holding?: string;
  rules: string[];
  reasons: Reason[];
}

export interface Prediction {
  horizon: string;
  days: number;
  expected: number;
  low: number;
  high: number;
  changePct: number;
  probabilityUp: number; // 0..100
  basis: string;
}

export interface KeyValue {
  label: string;
  value: string;
  tone?: 'positive' | 'negative' | 'neutral';
}

export interface ScoreCard {
  technical: number; // -100..100
  momentum: number;
  trend: number;
  valuation: number;
  sentiment: number;
  volume: number;
  overall: number;
}

export interface Report {
  symbol: string;
  generatedAt: number;
  verdict: Verdict;
  verdictConfidence: number;
  oneLine: string;
  scores: ScoreCard;
  keyValues: KeyValue[];
  technicals: KeyValue[];
  levels: { label: string; value: number }[];
  longTerm: Strategy;
  shortTerm: Strategy;
  intraday: Strategy;
  aiStrategy: Strategy;
  predictions: Prediction[];
  why: Reason[];
  risks: string[];
  dataNotes: string[];
}
