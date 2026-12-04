import { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useTheme } from '../hooks/motion.js';

export const SERIES = ['#130e30', '#e0bf00', '#7d7a92', '#2f6a2f', '#c4382b', '#b8b4cb'];
const SERIES_DARK = ['#ece8ff', '#e0bf00', '#9d99b8', '#6cbf6c', '#ef6a5c', '#6b6788'];

// The navy first colour vanishes on the dark background, so dark mode gets its own palette; printing is always light.
function usePalette() {
  const [, , theme] = useTheme();
  const mq = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('print') : null;
  const [printing, setPrinting] = useState(() => !!mq?.matches);
  useEffect(() => {
    const on = () => setPrinting(true); const off = () => setPrinting(false);
    const change = (e) => setPrinting(e.matches);
    window.addEventListener('beforeprint', on); window.addEventListener('afterprint', off); mq?.addEventListener?.('change', change);
    return () => { window.removeEventListener('beforeprint', on); window.removeEventListener('afterprint', off); mq?.removeEventListener?.('change', change); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return theme === 'dark' && !printing ? SERIES_DARK : SERIES;
}
const FMT = {
  pct: (v) => (v == null ? '–' : `${Math.round(v * 100)}%`),
  money: (v) => (v == null ? '–' : `$${v > 0 && v < 0.01 ? v.toFixed(3) : v.toFixed(2)}`),
};

function Tip({ active, payload, label, format = 'pct' }) {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: 'var(--raised)', borderRadius: 14, padding: '10px 14px', boxShadow: 'var(--shadow-lg)', fontSize: 13 }}>
      <div style={{ fontWeight: 600, marginBottom: 6 }}>{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span style={{ width: 10, height: 10, borderRadius: 3, background: p.color, display: 'inline-block' }} />
          <span style={{ flex: 1 }}>{p.name}</span><strong style={{ fontVariantNumeric: 'tabular-nums' }}>{FMT[format](p.value)}</strong>
        </div>
      ))}
    </div>
  );
}

const legend = <Legend wrapperStyle={{ fontSize: 13 }} iconType="circle" formatter={(v) => <span style={{ color: 'var(--text)' }}>{v}</span>} />;

export function GroupedBars({ data, series, height = 300, animate = true }) {
  const pal = usePalette();
  return (
    <div style={{ width: '100%', height }}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="22%">
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="label" tick={{ fontSize: 12, fill: 'var(--text-2)' }} axisLine={false} tickLine={false} interval={0} height={48} angle={0} />
          <YAxis domain={[0, 1]} tickFormatter={FMT.pct} tick={{ fontSize: 12, fill: 'var(--text-3)' }} axisLine={false} tickLine={false} />
          <Tooltip content={<Tip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.6 }} />
          {legend}
          {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color || pal[i % pal.length]} radius={[6, 6, 0, 0]} isAnimationActive={animate} animationDuration={900} maxBarSize={36} />)}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// Horizontal bars: long names (models, runs) read down the side. format is 'pct' (0 to 1) or 'money'.
export function HBars({ data, series, format = 'pct', animate = true, labelWidth = 170, rowHeight }) {
  const pal = usePalette();
  const per = rowHeight || 18 + 16 * series.length;
  const height = Math.max(120, data.length * per + (series.length > 1 ? 56 : 24));
  return (
    <div style={{ width: '100%', height }}>
      <ResponsiveContainer>
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 24, left: 4, bottom: 0 }} barCategoryGap="24%">
          <CartesianGrid horizontal={false} stroke="var(--border)" />
          <XAxis type="number" domain={format === 'pct' ? [0, 1] : [0, 'auto']} tickFormatter={FMT[format]} tick={{ fontSize: 12, fill: 'var(--text-3)' }} axisLine={false} tickLine={false} />
          <YAxis type="category" dataKey="label" width={labelWidth} tick={{ fontSize: 12.5, fill: 'var(--text)' }} axisLine={false} tickLine={false} interval={0} />
          <Tooltip content={<Tip format={format} />} cursor={{ fill: 'var(--surface-2)', opacity: 0.6 }} />
          {series.length > 1 && legend}
          {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color || pal[i % pal.length]} radius={[0, 6, 6, 0]} isAnimationActive={animate} animationDuration={900} maxBarSize={18} />)}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
