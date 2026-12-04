import { useState } from 'react';
import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react';
import { api } from '../api.js';
import { COLUMN_NAMES, layoutOf } from './ReportBody.jsx';
import { Button, Drawer, Field, Switch, useToast } from './ui.jsx';

const SECTION_NAMES = [
  ['verdicts', 'Verdicts on the cover'], ['summary', 'Summary'], ['recommendation', 'Recommendation'], ['scorecard', 'Scorecard'], ['charts', 'Charts'],
  ['readiness', 'Readiness for each hazard'], ['cost', 'Cost and speed'], ['examples', 'Examples of what went wrong'],
  ['method', 'How this test was checked'], ['rules', 'Rules judged'], ['notes', 'Notes'],
];
const DETAILS = [['prepared_for', 'Prepared for', 'Site safety board'], ['prepared_by', 'Prepared by', 'Your name or team'], ['site', 'Site', 'North warehouse'], ['reference', 'Reference', 'RR-2026-014']];

function Row({ label, checked, onChange, children }) {
  return (
    <div className="spread" style={{ gap: 12, padding: '6px 0' }}>
      <span className="small">{label}</span>
      <span className="row-sm" style={{ flexWrap: 'nowrap' }}>{children}<Switch checked={checked} onChange={onChange} label={label} /></span>
    </div>
  );
}

export default function ReportCustomise({ report, onClose, onSaved }) {
  const toast = useToast();
  const [title, setTitle] = useState(report.title);
  const [lay, setLay] = useState(() => {
    const l = layoutOf(report);
    return { ...l, models: l.models?.length ? l.models : report.snapshot.summary.models.filter((m) => l.include_reference || m.provider !== 'baseline').map((m) => m.id) };
  });
  const [busy, setBusy] = useState(false);
  const set = (patch) => setLay((l) => ({ ...l, ...patch }));
  const models = report.snapshot.summary.models;
  const cols = lay.columns;
  const move = (i, d) => { const c = [...cols]; [c[i], c[i + d]] = [c[i + d], c[i]]; set({ columns: c }); };
  const save = async () => {
    setBusy(true);
    try {
      const all = lay.models.length === models.length;
      const r = await api.patch(`/api/reports/${report.id}`, { title: title.trim() || report.title, layout: { ...lay, models: all ? [] : lay.models, include_reference: true, custom: lay.custom.filter((c) => c.label.trim()) } });
      toast.ok('Report updated.'); onSaved(r);
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <Drawer open onClose={onClose} title="Customise report" subtitle="Choose what this report shows and what its downloads contain. The results themselves stay as they were measured."
      actions={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={save}>Save</Button></>}>
      <div className="stack-lg customise">
        <section className="stack">
          <h4>Cover</h4>
          <Field label="Title" htmlFor="rc-title"><input id="rc-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} /></Field>
          <div className="grid grid-2" style={{ gap: 12 }}>
            {DETAILS.map(([k, label, ph]) => (
              <Field key={k} label={label} htmlFor={`rc-${k}`}><input id={`rc-${k}`} className="input" value={lay.details[k]} placeholder={ph} maxLength={k === 'reference' ? 60 : 120}
                onChange={(e) => set({ details: { ...lay.details, [k]: e.target.value } })} /></Field>
            ))}
          </div>
          <div className="stack-sm">
            <span className="label">Your own fields</span>
            {lay.custom.map((c, i) => (
              <div key={i} className="row-sm" style={{ flexWrap: 'nowrap' }}>
                <input className="input" style={{ flex: '0 0 38%' }} value={c.label} maxLength={40} placeholder="Label" aria-label={`Field ${i + 1} label`}
                  onChange={(e) => set({ custom: lay.custom.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)) })} />
                <input className="input grow" value={c.value} maxLength={200} placeholder="Value" aria-label={`Field ${i + 1} value`}
                  onChange={(e) => set({ custom: lay.custom.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })} />
                <Button size="sm" variant="ghost" icon={X} aria-label="Remove field" onClick={() => set({ custom: lay.custom.filter((_, j) => j !== i) })} />
              </div>
            ))}
            {lay.custom.length < 10 && <div><Button size="sm" icon={Plus} onClick={() => set({ custom: [...lay.custom, { label: '', value: '' }] })}>Add a field</Button></div>}
            <span className="tiny muted">For example a budget code, an approval date or a camera zone.</span>
          </div>
        </section>

        <section className="stack-sm">
          <h4>Sections</h4>
          {SECTION_NAMES.map(([k, label]) => (
            <Row key={k} label={label} checked={lay.sections[k]} onChange={(v) => set({ sections: { ...lay.sections, [k]: v } })}>
              {k === 'examples' && lay.sections.examples && (
                <select className="select" style={{ width: 'auto', minHeight: 32 }} value={lay.max_examples} aria-label="How many examples" onChange={(e) => set({ max_examples: Number(e.target.value) })}>
                  {[2, 4, 6, 8, 12].map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
              )}
            </Row>
          ))}
          {lay.sections.recommendation && (
            <Field label="Recommendation" htmlFor="rc-rec"><textarea id="rc-rec" className="textarea" rows={4} maxLength={4000} value={lay.recommendation} placeholder="What you advise, for example: shortlist model A for a supervised site trial."
              onChange={(e) => set({ recommendation: e.target.value })} /></Field>
          )}
          {lay.sections.summary && (
            <p className="tiny muted">The summary text itself can be changed with Edit.</p>
          )}
          {lay.sections.notes && (
            <Field label="Notes" htmlFor="rc-notes"><textarea id="rc-notes" className="textarea" rows={4} maxLength={4000} value={lay.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
          )}
        </section>

        <section className="stack-sm">
          <h4>Models</h4>
          {models.map((m) => (
            <Row key={m.id} label={<>{m.name}{m.provider === 'baseline' && <span className="muted"> (reference)</span>}</>} checked={lay.models.includes(m.id)}
              onChange={(v) => set({ models: v ? [...lay.models, m.id] : lay.models.filter((x) => x !== m.id) })} />
          ))}
        </section>

        <section className="stack-sm">
          <h4>Scorecard columns</h4>
          <span className="tiny muted">Turn columns on, and use the arrows to set their order. The same columns go into the spreadsheet download.</span>
          {cols.map((c, i) => (
            <div key={c} className="spread col-row">
              <span className="small">{COLUMN_NAMES[c]}</span>
              <span className="row-sm" style={{ flexWrap: 'nowrap' }}>
                <Button size="sm" variant="ghost" icon={ArrowUp} aria-label={`Move ${COLUMN_NAMES[c]} up`} disabled={i === 0} onClick={() => move(i, -1)} />
                <Button size="sm" variant="ghost" icon={ArrowDown} aria-label={`Move ${COLUMN_NAMES[c]} down`} disabled={i === cols.length - 1} onClick={() => move(i, 1)} />
                <Switch checked onChange={() => set({ columns: cols.filter((x) => x !== c) })} label={`Hide ${COLUMN_NAMES[c]}`} />
              </span>
            </div>
          ))}
          {Object.keys(COLUMN_NAMES).filter((c) => !cols.includes(c)).map((c) => (
            <div key={c} className="spread col-row off">
              <span className="small muted">{COLUMN_NAMES[c]}</span>
              <Switch checked={false} onChange={() => set({ columns: [...cols, c] })} label={`Show ${COLUMN_NAMES[c]}`} />
            </div>
          ))}
        </section>

        <section className="stack-sm">
          <h4>Footer</h4>
          <input className="input" value={lay.footer} maxLength={200} placeholder="For example: Confidential, for internal use" aria-label="Footer text" onChange={(e) => set({ footer: e.target.value })} />
        </section>
      </div>
    </Drawer>
  );
}
