export const inr = (v: number | undefined, digits = 2) =>
  v === undefined || !Number.isFinite(v)
    ? '—'
    : '₹' + v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const num = (v: number | undefined, digits = 2) =>
  v === undefined || !Number.isFinite(v)
    ? '—'
    : v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const pct = (v: number | undefined, digits = 2, signed = true) =>
  v === undefined || !Number.isFinite(v) ? '—' : `${signed && v > 0 ? '+' : ''}${v.toFixed(digits)}%`;

export const compact = (v: number | undefined) => {
  if (v === undefined || !Number.isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a >= 1e12) return (v / 1e12).toFixed(2) + ' L Cr';
  if (a >= 1e7) return (v / 1e7).toFixed(2) + ' Cr';
  if (a >= 1e5) return (v / 1e5).toFixed(2) + ' L';
  if (a >= 1e3) return (v / 1e3).toFixed(1) + 'K';
  return v.toFixed(0);
};

/** Round to NSE tick size (0.05 for most equities, 0.01 below ₹1 not handled) */
export const tick = (v: number) => Math.round(v * 20) / 20;

export const timeAgo = (ms: number) => {
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};
