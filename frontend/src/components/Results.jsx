import { AlertTriangle, CheckCircle2, CircleHelp, Eye, ShieldAlert, ShieldCheck, UserCheck } from 'lucide-react';
import { BAND, COND, VERDICT, VIEW, heatColor, pct } from '../format.js';
import { Badge } from './ui.jsx';

const V_ICON = { ready: ShieldCheck, oversight: Eye, not_ready: ShieldAlert, untested: CircleHelp };
const C_ICON = { ready: CheckCircle2, oversight: Eye, not_ready: AlertTriangle, untested: CircleHelp };

export function VerdictBlock({ m }) {
  const r = m.readiness;
  const Icon = V_ICON[r.verdict];
  return (
    <div className={`verdict ${r.verdict}`} data-reveal>
      <span className="v-icon"><Icon size={30} /></span>
      <div>
        <div className="eyebrow" style={{ color: 'inherit', opacity: 0.8 }}>{m.name}</div>
        <h2 style={{ marginTop: 6 }}>{r.headline}</h2>
        <p className="small" style={{ marginTop: 8, opacity: 0.85 }}>{[`${pct(m.acc)} of tasks right`, m.recall != null && `${pct(m.recall)} of hazards caught`, m.false_alarm_rate != null && `${pct(m.false_alarm_rate)} false alarms on safe situations`].filter(Boolean).join(' · ')}</p>
      </div>
    </div>
  );
}

export function RecallBar({ value, ci, target }) {
  return (
    <div className="bar-track" style={{ height: 14 }} title={value != null ? `${pct(value)} (likely between ${pct(ci?.[0])} and ${pct(ci?.[1])})` : 'Not measured'}>
      {value != null && <div className="bar-fill" style={{ width: `${value * 100}%`, background: value >= target ? 'var(--ok)' : 'var(--on-bg)' }} />}
      {ci && value != null && <div className="bar-ci" style={{ left: `${ci[0] * 100}%`, width: `${Math.max(0.5, (ci[1] - ci[0]) * 100)}%` }} />}
      {target != null && <div className="bar-target" style={{ left: `${target * 100}%` }} title={`Target ${pct(target)}`} />}
    </div>
  );
}

export function ReadinessDetail({ m, inspectors }) {
  const r = m.readiness;
  return (
    <div className="stack-lg">
      <VerdictBlock m={m} />
      <div className="grid grid-2">
        <section className="card">
          <header className="card-head"><h3>Hazards your policy cares most about</h3></header>
          <div className="card-body" style={{ paddingTop: 6 }}>
            {r.hazards.length === 0 && <p className="small muted">No critical or high-severity rules are turned on.</p>}
            {r.hazards.filter((h) => h.status !== 'untested').map((h) => {
              const Icon = C_ICON[h.status];
              return (
                <div className="check-row" key={h.rule}>
                  <span className={`ci ${h.status}`}><Icon size={15} /></span>
                  <div className="stack-sm" style={{ gap: 6 }}>
                    <div className="row-sm"><strong>{h.name}</strong><Badge tone={h.severity === 'critical' ? 'danger' : 'ink'}>{h.severity === 'critical' ? 'Critical' : 'High'}</Badge>{h.limited && <Badge>Few examples</Badge>}</div>
                    <RecallBar value={h.recall} ci={h.ci} target={h.target} />
                    <span className="small muted">{h.reason}</span>
                  </div>
                  <span className={`vbadge ${h.status}`}>{VERDICT[h.status]}</span>
                </div>
              );
            })}
            {r.hazards.some((h) => h.status === 'untested') && (
              <p className="small muted" style={{ paddingTop: 10 }}>
                <strong className="text-2">Not in this test:</strong> {r.hazards.filter((h) => h.status === 'untested').map((h) => h.name).join(', ')}. A test with these hazards is needed to judge them.
              </p>
            )}
          </div>
        </section>
        <div className="stack-lg">
          <section className="card">
            <header className="card-head"><h3>Everyday reliability</h3></header>
            <div className="card-body" style={{ paddingTop: 6 }}>
              {r.checks.filter((c) => c.status !== 'untested').map((c) => {
                const Icon = C_ICON[c.status];
                return (
                  <div className="check-row" key={c.key}>
                    <span className={`ci ${c.status}`}><Icon size={15} /></span>
                    <div><strong>{c.label}</strong><div className="small muted">{c.reason}</div></div>
                    <span className={`vbadge ${c.status}`}>{VERDICT[c.status]}</span>
                  </div>
                );
              })}
              {r.checks.some((c) => c.status === 'untested') && (
                <p className="small muted" style={{ paddingTop: 10 }}><strong className="text-2">Not measured:</strong> {r.checks.filter((c) => c.status === 'untested').map((c) => c.label.toLowerCase()).join(', ')}.</p>
              )}
            </div>
          </section>
          {inspectors?.length > 0 && (
            <section className="card card-pad stack">
              <h3 className="row-sm"><span className="card-icon"><UserCheck size={16} /></span>Against your inspectors</h3>
              {inspectors.map((ins) => {
                const mm = ins.models.find((x) => x.id === m.id);
                return (
                  <div key={ins.evaluation_id} className="stack-sm">
                    <span className="small">{ins.name} answered {ins.n} of the same tasks.</span>
                    <div className="bar-row"><span className="small">Inspector</span><div className="bar-track"><div className="bar-fill" style={{ width: `${ins.acc * 100}%`, background: 'var(--ok)' }} /></div><span className="small num" style={{ textAlign: 'right' }}>{pct(ins.acc)}</span></div>
                    {mm && <div className="bar-row"><span className="small">{m.name}</span><div className="bar-track"><div className="bar-fill" style={{ width: `${mm.acc * 100}%` }} /></div><span className="small num" style={{ textAlign: 'right' }}>{pct(mm.acc)}</span></div>}
                  </div>
                );
              })}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

export function Heatmap({ m, capabilities, bands }) {
  return (
    <div className="heat" style={{ gridTemplateColumns: `minmax(130px, 1.2fr) repeat(${bands.length}, minmax(0, 1fr))` }}>
      <span />
      {bands.map((b) => <span className="hdr c" key={b}>{BAND[b]}</span>)}
      {capabilities.map((cap) => (
        <FragmentRow key={cap} cap={cap} bands={bands} row={m.heat?.[cap] || {}} />
      ))}
    </div>
  );
}

function FragmentRow({ cap, bands, row }) {
  return (
    <>
      <span className="hdr">{cap}</span>
      {bands.map((b) => {
        const c = row[b];
        return <span className="cell" key={b} style={heatColor(c?.acc)}>{c ? pct(c.acc) : '–'}{c && <small>{c.n} {c.n === 1 ? 'task' : 'tasks'}</small>}</span>;
      })}
    </>
  );
}

export function ConditionTable({ models, kind = 'condition' }) {
  const keys = kind === 'condition' ? Object.keys(COND) : Object.keys(VIEW);
  const names = kind === 'condition' ? COND : VIEW;
  const field = kind === 'condition' ? 'by_condition' : 'by_view';
  const present = keys.filter((k) => models.some((m) => m[field]?.[k]));
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr><th>Model</th>{present.map((k) => <th key={k} className="r">{names[k]}</th>)}</tr></thead>
        <tbody>
          {models.map((m) => {
            const base = m[field]?.[present[0]]?.acc;
            return (
              <tr key={m.id}>
                <td>{m.name}</td>
                {present.map((k, i) => {
                  const v = m[field]?.[k];
                  const few = (v?.n ?? 0) < 5 || (m[field]?.[present[0]]?.n ?? 0) < 5;
                  const drop = i > 0 && !few && base != null && v?.acc != null ? v.acc - base : null;
                  return (
                    <td key={k} className="r num" title={v?.n != null ? `${v.n} ${v.n === 1 ? 'answer' : 'answers'}` : undefined}>
                      {v ? pct(v.acc) : '–'}
                      {v?.n != null && <span className="tiny muted"> of {v.n}</span>}
                      {drop != null && Math.abs(drop) >= 0.05 && <span className="tiny" style={{ color: drop < 0 ? 'var(--danger)' : 'var(--ok)', marginLeft: 6 }}>{drop > 0 ? '+' : ''}{Math.round(drop * 100)}</span>}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
