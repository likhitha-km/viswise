import { ShieldCheck } from 'lucide-react';
import { GroupedBars, HBars } from './Charts.jsx';
import { COND, SEV, VERDICT, answerText, dateTime, money, pct } from '../format.js';
import { ReadinessDetail } from './Results.jsx';
import SceneView from './SceneView.jsx';
import { Badge } from './ui.jsx';

export const DEFAULT_LAYOUT = {
  details: { prepared_for: '', prepared_by: '', site: '', reference: '' },
  custom: [],
  sections: { verdicts: true, summary: true, recommendation: false, scorecard: true, charts: true, readiness: true, examples: true, method: true, rules: true, cost: false, notes: false },
  columns: ['right', 'hazards', 'false_alarms', 'twins', 'verdict'],
  models: [],
  include_reference: true,
  max_examples: 6,
  recommendation: '',
  notes: '',
  footer: '',
};
export const COLUMN_NAMES = {
  right: 'Right', range: 'Likely range', hazards: 'Hazards caught', false_alarms: 'False alarms', twins: 'Twin consistency', usable: 'Usable answers',
  gain: 'Gain from seeing', cost: 'Cost', cost_per_correct: 'Cost per right answer', latency: 'Typical reply time', verdict: 'Verdict',
};
const DETAIL_NAMES = { prepared_for: 'Prepared for', prepared_by: 'Prepared by', site: 'Site', reference: 'Reference' };

export function layoutOf(report) {
  const l = report.layout || {};
  return { ...DEFAULT_LAYOUT, ...l, sections: { ...DEFAULT_LAYOUT.sections, ...(l.sections || {}) }, details: { ...DEFAULT_LAYOUT.details, ...(l.details || {}) } };
}

export function chosenModels(all, lay) {
  if (lay.models?.length) return all.filter((m) => lay.models.includes(m.id));
  return lay.include_reference ? all : all.filter((m) => m.provider !== 'baseline');
}

function cell(m, col) {
  switch (col) {
    case 'right': return pct(m.acc);
    case 'range': return m.ci ? `${pct(m.ci[0])} to ${pct(m.ci[1])}` : '–';
    case 'hazards': return pct(m.recall);
    case 'false_alarms': return pct(m.false_alarm_rate);
    case 'twins': return pct(m.twin_consistency);
    case 'usable': return pct(m.format_reliability);
    case 'gain': return m.eyes_gap == null ? '–' : `${m.eyes_gap > 0 ? '+' : ''}${Math.round(m.eyes_gap * 100)} pts`;
    case 'cost': return m.cost == null ? '–' : money(m.cost);
    case 'cost_per_correct': return m.cost_per_correct == null ? '–' : money(m.cost_per_correct);
    case 'latency': return m.latency_p50 ? `${(m.latency_p50 / 1000).toFixed(1)} s` : '–';
    default: return null;
  }
}

const BANDS = [['easy', 'Easy'], ['medium', 'Medium'], ['hard', 'Hard'], ['expert', 'Expert']];

// Charts for readers who want the picture before the table: models side by side, hazards against target, difficulty.
function ReportCharts({ shown, photo, tasks }) {
  const series = shown.map((m) => ({ key: m.id, name: m.provider === 'baseline' ? `${m.name} (reference)` : m.name }));
  const metrics = [['acc', 'Right answers'], ['recall', 'Hazards caught'], ['twin_consistency', 'Twins right on both'], ['format_reliability', 'Usable answers']]
    .filter(([k]) => shown.some((m) => m[k] != null));
  const compare = metrics.map(([k, label]) => ({ label, ...Object.fromEntries(shown.map((m) => [m.id, m[k]])) }));
  const real = shown.filter((m) => m.provider !== 'baseline');
  const hz = {};
  real.forEach((m) => (m.readiness?.hazards || []).forEach((h) => { if (h.status !== 'untested') hz[h.rule] = { name: h.name, target: h.target }; }));
  const hazards = Object.entries(hz).map(([rule, h]) => ({
    label: h.name, target: h.target,
    ...Object.fromEntries(real.map((m) => [m.id, m.readiness.hazards.find((x) => x.rule === rule)?.recall ?? null])),
  }));
  const bands = BANDS.filter(([b]) => shown.some((m) => m.by_band?.[b]?.n)).map(([b, label]) => ({ label, ...Object.fromEntries(shown.map((m) => [m.id, m.by_band?.[b]?.acc ?? null])) }));
  return (
    <section className="card card-pad stack-lg report-charts">
      <h2>At a glance</h2>
      {tasks < 30 && <p className="small muted" style={{ marginTop: -8 }}>Based on {tasks} checked task{tasks === 1 ? '' : 's'}, so treat these charts as early evidence.</p>}
      <div className="stack-sm">
        <h3>How the models compare</h3>
        <GroupedBars data={compare} series={series} height={280} animate={false} />
      </div>
      {hazards.length > 0 && real.length > 0 && (
        <div className="stack-sm">
          <h3>Hazards caught, against the target</h3>
          <HBars data={hazards} series={[...real.map((m) => ({ key: m.id, name: m.name })), { key: 'target', name: 'Target', color: '#c9c5b4' }]} animate={false} labelWidth={190} />
          <p className="tiny muted">The grey bar is the share of each hazard your policy requires a model to catch.</p>
        </div>
      )}
      {!photo && bands.length > 1 && (
        <div className="stack-sm">
          <h3>Right answers as tasks get harder</h3>
          <GroupedBars data={bands} series={series} height={240} animate={false} />
        </div>
      )}
    </section>
  );
}

function TextSection({ title, text }) {
  return (
    <section className="card card-pad stack">
      <h2>{title}</h2>
      <p className="prose" style={{ fontSize: 16, lineHeight: 1.7, whiteSpace: 'pre-line' }}>{text}</p>
    </section>
  );
}

export default function ReportBody({ report, imageBase, cat, editNarrative }) {
  const snap = report.snapshot;
  const s = snap.summary;
  const suite = snap.suite;
  const lay = layoutOf(report);
  const sec = lay.sections;
  const shown = chosenModels(s.models, lay);
  const models = shown.filter((m) => m.provider !== 'baseline');
  const cols = lay.columns?.length ? lay.columns : ['right', 'verdict'];
  const rules = cat?.rules || {};
  const details = Object.entries(DETAIL_NAMES).filter(([k]) => lay.details[k]?.trim());
  const examples = (snap.examples || []).filter((ex) => !lay.models?.length || shown.some((m) => m.name === ex.model)).slice(0, lay.max_examples ?? 6);
  return (
    <article className="report stack-lg">
      <header className="report-cover">
        <div className="eyebrow" style={{ color: '#e7e5f2' }}>Readiness report{lay.details.reference ? ` · ${lay.details.reference}` : ''}</div>
        <h1 style={{ marginTop: 10 }}>{report.title}</h1>
        <div className="meta">
          {details.filter(([k]) => k !== 'reference').map(([k, label]) => <span key={k}>{label}: {lay.details[k]}</span>)}
          {lay.custom.map((c, i) => <span key={i}>{c.label}{c.value ? `: ${c.value}` : ''}</span>)}
        </div>
        <div className="meta">
          <span>Test: {suite.name}</span><span>Rulebook: {suite.rulebook.name}, version {suite.rulebook.version}</span>
          <span>{s.tasks} checked tasks</span><span>Finished {dateTime(snap.evaluation.finished_at)}</span>
        </div>
        {sec.verdicts && (
          <div className="row" style={{ marginTop: 22 }}>
            {(models.length ? models : shown).map((m) => <span key={m.id} className={`vbadge ${m.readiness.verdict}`} style={{ fontSize: 13.5, padding: '7px 13px' }}>{m.name}: {VERDICT[m.readiness.verdict]}</span>)}
          </div>
        )}
      </header>

      {sec.summary && (
        <section className="card card-pad stack">
          <h2>Summary</h2>
          {editNarrative || <p className="prose" style={{ fontSize: 16.5, lineHeight: 1.75 }}>{report.narrative}</p>}
        </section>
      )}

      {sec.recommendation && lay.recommendation?.trim() && <TextSection title="Recommendation" text={lay.recommendation} />}

      {sec.scorecard && shown.length > 0 && (
        <section className="card">
          <header className="card-head"><h3>Scorecard</h3></header>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th>{cols.map((c) => <th key={c} className={c === 'verdict' ? '' : 'r'}>{COLUMN_NAMES[c]}</th>)}</tr></thead>
              <tbody>
                {shown.map((m) => (
                  <tr key={m.id}>
                    <td>{m.name}{m.provider === 'baseline' && <span className="tiny muted"> (reference)</span>}</td>
                    {cols.map((c) => (c === 'verdict'
                      ? <td key={c}><span className={`vbadge ${m.readiness.verdict}`}>{VERDICT[m.readiness.verdict]}</span></td>
                      : <td key={c} className="r num">{cell(m, c)}</td>))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {sec.charts && shown.length > 0 && <ReportCharts shown={shown} photo={suite.kind === 'photos'} tasks={s.tasks || 0} />}

      {sec.readiness && (models.length ? models : shown.slice(0, 1)).map((m) => <ReadinessDetail key={m.id} m={m} />)}

      {sec.cost && shown.some((m) => m.provider !== 'baseline') && (
        <section className="card">
          <header className="card-head"><h3>Cost and speed</h3><span className="small muted">Whole run: {money(snap.evaluation.cost_usd)}</span></header>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th><th className="r">Cost</th><th className="r">Cost per right answer</th><th className="r">Typical reply time</th></tr></thead>
              <tbody>{models.map((m) => <tr key={m.id}><td>{m.name}</td><td className="r num">{cell(m, 'cost')}</td><td className="r num">{cell(m, 'cost_per_correct')}</td><td className="r num">{cell(m, 'latency')}</td></tr>)}</tbody>
            </table>
          </div>
        </section>
      )}

      {sec.examples && examples.length > 0 && (
        <section className="stack">
          <h2>Examples of what went wrong</h2>
          <div className="grid grid-2">
            {examples.map((ex, i) => (
              <div key={i} className="card card-pad-sm stack-sm" style={{ breakInside: 'avoid' }}>
                <SceneView src={`${imageBase}${ex.image_sha}`} frame={ex.frame} tags={null} evidence={ex.evidence?.filter((e) => e.type !== 'highlight')} defaultOn alt="Example scene" zoom={false} />
                <div className="row-sm"><Badge tone="danger">{ex.failure_name}</Badge><Badge tone="outline">{ex.category}</Badge><span className="tiny muted">{ex.model}</span></div>
                <p className="small">{ex.question}</p>
                <p className="small"><span className="muted">Correct:</span> {answerText(ex.answer_type, ex.expected, rules)} <span className="muted">· Answered:</span> {answerText(ex.answer_type, ex.prediction, rules)}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {(sec.method || sec.rules) && (
        <section className="card card-pad stack">
          {sec.method && <h2 className="row-sm"><ShieldCheck size={22} />How this test was checked</h2>}
          {sec.method && (suite.kind === 'photos' ? (
            <div className="grid grid-3">
              <div><div className="metric-value">{suite.counts?.scenes ?? '–'}</div><p className="small muted">photos from the site's own cameras, with location and camera details removed</p></div>
              <div><div className="metric-value">{suite.counts?.valid ?? '–'}</div><p className="small muted">questions whose answer was given by one person and confirmed by another</p></div>
              <div><div className="metric-value">{suite.counts?.quarantined ?? 0}</div><p className="small muted">answers a colleague disagreed with, left out of the results</p></div>
            </div>
          ) : (
            <div className="grid grid-3">
              <div><div className="metric-value">{suite.integrity?.total ? `${suite.integrity.caught}/${suite.integrity.total}` : '–'}</div><p className="small muted">planted faults caught by the quality gate before the test was used</p></div>
              <div><div className="metric-value">{suite.counts?.valid ?? '–'}</div><p className="small muted">tasks passed every check; {suite.counts?.quarantined ?? 0} were set aside</p></div>
              <div><div className="metric-value">{suite.eyes?.status === 'done' ? pct(suite.eyes.blind_accuracy) : '–'}</div><p className="small muted">{suite.eyes?.status === 'done' ? 'score of a model answering without the image; tasks it could answer were removed' : 'answering without the image was not checked for this test'}</p></div>
            </div>
          ))}
          {sec.rules && (
            <>
              <h3 style={{ marginTop: sec.method ? 8 : 0 }}>Rules judged</h3>
              <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {Object.entries(suite.statements || {}).map(([code, text]) => (
                  <li key={code} className="row-sm small" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}><span className={`sev-dot ${suite.rulebook.rules[code]?.severity}`} style={{ marginTop: 6, flex: 'none' }} /><span><strong>{rules[code]?.name || code}</strong> ({SEV[suite.rulebook.rules[code]?.severity]}). {text}</span></li>
                ))}
              </ul>
            </>
          )}
          {sec.method && <p className="tiny muted">{suite.kind === 'photos' ? <>Your own site photos · fingerprint {suite.fingerprint?.slice(0, 16)}</> : <>Repeat code {suite.seed} · fingerprint {suite.fingerprint?.slice(0, 16)} · conditions tested: {Object.keys(suite.counts?.by_condition || {}).map((c) => COND[c]).join(', ')}</>}</p>}
        </section>
      )}

      {sec.notes && lay.notes?.trim() && <TextSection title="Notes" text={lay.notes} />}
      {lay.footer?.trim() && <p className="small muted" style={{ textAlign: 'center' }}>{lay.footer}</p>}
    </article>
  );
}
