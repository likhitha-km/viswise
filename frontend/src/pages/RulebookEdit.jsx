import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Archive, Copy, Dices, RotateCcw, Save, Target, Trash2 } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import SceneView from '../components/SceneView.jsx';
import { Alert, Badge, Button, Confirm, ErrorState, Field, PageLoading, Seg, Spinner, Switch, useAction } from '../components/ui.jsx';
import { COND, SEV, answerText } from '../format.js';
import { NewRulebook } from './Rulebooks.jsx';

function statement(spec, params) {
  return spec.statement.replace(/\{(\w+)\}/g, (_, k) => `${Number(params?.[k] ?? spec.params[k]?.default)}`);
}

const SITE_LABEL = { warehouse: 'Warehouse', dock: 'Dock', production: 'Production' };

function Preview({ rules, cat, site }) {
  const [opts, setOpts] = useState({ environment: cat.environments[site] ? site : 'warehouse', view: 'camera', condition: 'clear', band: 'medium' });
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const draw = async (o = opts) => {
    setBusy(true); setErr(null);
    try { setData(await api.post('/api/preview', { ...o, rules })); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  useEffect(() => { draw(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (v) => { const o = { ...opts, [k]: v }; setOpts(o); draw(o); };
  return (
    <section className="card">
      <header className="card-head"><h3><span className="card-icon"><Dices size={16} /></span>Sample scene</h3>
        <Button size="sm" icon={busy ? undefined : RotateCcw} loading={busy} onClick={() => draw()}>Draw another</Button></header>
      <div className="card-body stack">
        <div className="row-sm">
          <Seg label="Site" value={opts.environment} onChange={set('environment')} options={Object.values(cat.environments).map((e) => ({ value: e.key, label: SITE_LABEL[e.key] || e.name }))} />
          <Seg label="View" value={opts.view} onChange={set('view')} options={[{ value: 'camera', label: 'Overhead' }, { value: 'angled', label: 'Angled' }, { value: 'plan', label: 'Plan' }]} />
        </div>
        {opts.view !== 'plan' && (
          <select className="select" style={{ width: 'auto' }} aria-label="Camera condition" value={opts.condition} onChange={(e) => set('condition')(e.target.value)}>
            {Object.keys(cat.conditions).map((k) => <option key={k} value={k}>{COND[k] || cat.conditions[k].name}</option>)}
          </select>
        )}
        {err && <Alert tone="danger">{err}</Alert>}
        {data ? (
          <>
            <div style={{ opacity: busy ? 0.6 : 1, transition: 'opacity 220ms' }}><SceneView src={data.image} frame={data.frame} tags={data.tags} evidence={data.questions[0]?.evidence} zoom alt="Sample scene" /></div>
            <div>
              <h4 style={{ marginBottom: 8 }}>Problems in this scene</h4>
              {data.violations.length === 0 ? <p className="small muted">None. A safe scene is a useful test too.</p> : (
                <div className="chips">{data.violations.map((v, i) => <Badge key={i} tone={v.severity === 'critical' ? 'danger' : v.severity === 'high' ? 'ink' : ''}>{v.name}: {v.id}</Badge>)}</div>
              )}
            </div>
            <div>
              <h4 style={{ marginBottom: 8 }}>Questions it could ask</h4>
              <div className="stack-sm">
                {data.questions.map((q, i) => (
                  <div key={i} className="inset" style={{ padding: '12px 14px' }}>
                    <div className="small">{q.question.split('. Answer')[0].split(' Return')[0]}</div>
                    <div className="tiny muted" style={{ marginTop: 4 }}>{cat.categories[q.category]?.name} · Answer: <strong>{answerText(q.answer_type, q.answer, cat.rules)}</strong></div>
                  </div>
                ))}
              </div>
            </div>
          </>
        ) : <div className="skeleton" style={{ aspectRatio: '1280/824' }} />}
      </div>
    </section>
  );
}

export default function RulebookEdit() {
  const { id } = useParams();
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const { data, error, reload, setData } = useApi(`/api/rulebooks/${id}`);
  const [draft, setDraft] = useState(null);
  const [busy, run] = useAction();
  const [confirmDel, setConfirmDel] = useState(false);
  const [copy, setCopy] = useState(false);
  const editable = can('build') && data && !data.archived;
  useEffect(() => { if (data) setDraft({ name: data.name, description: data.description, rules: structuredClone(data.rules), policy: { ...data.policy } }); }, [data]);
  const dirty = useMemo(() => data && draft && JSON.stringify({ name: data.name, description: data.description, rules: data.rules, policy: data.policy }) !== JSON.stringify(draft), [data, draft]);
  useEffect(() => {
    const fn = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } };
    window.addEventListener('beforeunload', fn);
    return () => window.removeEventListener('beforeunload', fn);
  }, [dirty]);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data || !draft || !cat) return <PageLoading />;
  const setRule = (code, patch) => setDraft((d) => ({ ...d, rules: { ...d.rules, [code]: { ...d.rules[code], ...patch } } }));
  const setParam = (code, p, v) => setDraft((d) => ({ ...d, rules: { ...d.rules, [code]: { ...d.rules[code], params: { ...d.rules[code].params, [p]: v } } } }));
  const save = () => run('save', async () => { const r = await api.patch(`/api/rulebooks/${id}`, draft); setData(r); return r; }, (r) => `Saved. This is now version ${r.version}.`);
  const enabledCount = Object.values(draft.rules).filter((r) => r.enabled).length;
  return (
    <>
      <PageHead crumbs={[{ label: 'Rulebooks', to: '/rulebooks' }, { label: data.name }]} title={data.name}
        actions={<>
          {can('build') && <Button icon={Copy} onClick={() => setCopy(true)}>Copy</Button>}
          {can('build') && <Button icon={Archive} onClick={() => run('arch', async () => { const r = await api.patch(`/api/rulebooks/${id}`, { archived: !data.archived }); setData(r); }, data.archived ? 'Rulebook restored.' : 'Rulebook archived.')}>{data.archived ? 'Restore' : 'Archive'}</Button>}
          {can('build') && data.suites === 0 && <Button variant="danger" icon={Trash2} onClick={() => setConfirmDel(true)}>Delete</Button>}
          {editable && <Button variant="primary" icon={Save} loading={busy === 'save'} disabled={!dirty} onClick={save}>Save changes</Button>}
        </>}>
        Version {data.version}{data.suites > 0 && <> · used by {data.suites} {data.suites === 1 ? 'test' : 'tests'}. Saving creates a new version; existing tests keep the rules they were built with.</>}
      </PageHead>
      {data.archived && <div style={{ marginBottom: 20 }}><Alert>This rulebook is archived. Restore it to make changes or build new tests from it.</Alert></div>}
      <div className="split-wide">
        <div className="stack-lg">
          {editable && (
            <div className="card card-pad grid grid-2">
              <Field label="Name" htmlFor="rb-n"><input id="rb-n" className="input" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
              <Field label="Description" htmlFor="rb-d"><input id="rb-d" className="input" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} placeholder="Where and when these rules apply" /></Field>
            </div>
          )}
          <div>
            <div className="section-title"><h2>Site rules</h2><span className="small muted">{enabledCount} of {cat.rule_order.length} on</span></div>
            <div className="stack" data-reveal-stagger>
              {cat.rule_order.map((code) => {
                const spec = cat.rules[code];
                const r = draft.rules[code];
                return (
                  <div key={code} className={`rule-card ${r.enabled ? '' : 'off'}`}>
                    <Switch checked={r.enabled} disabled={!editable} onChange={(v) => setRule(code, { enabled: v })} label={`Turn ${spec.name} ${r.enabled ? 'off' : 'on'}`} />
                    <div className="stack-sm" style={{ gap: 4 }}>
                      <strong>{spec.name}</strong>
                      <span className="small text-2">{statement(spec, r.params)}</span>
                      {Object.entries(spec.params).map(([p, ps]) => (
                        <div className="param" key={p}>
                          <div>
                            <label className="tiny muted" htmlFor={`${code}-${p}`}>{ps.label}</label>
                            <input id={`${code}-${p}`} type="range" min={ps.min} max={ps.max} step={ps.step} value={r.params[p]} disabled={!editable || !r.enabled}
                              onChange={(e) => setParam(code, p, Number(e.target.value))} />
                          </div>
                          <span className="val">{Number(r.params[p]).toFixed(ps.step < 1 ? 1 : 0)} {ps.unit}</span>
                        </div>
                      ))}
                    </div>
                    <div className="sev" role="radiogroup" aria-label={`Severity of ${spec.name}`}>
                      {['critical', 'high', 'medium'].map((s) => (
                        <button key={s} type="button" role="radio" aria-checked={r.severity === s} disabled={!editable} className={`${r.severity === s ? 'on' : ''} ${s}`} onClick={() => setRule(code, { severity: s })}>{SEV[s]}</button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
        <div className="stack-lg sticky">
          <section className="card">
            <header className="card-head"><h3><span className="card-icon"><Target size={16} /></span>What a model must achieve</h3></header>
            <div className="card-body stack">
              {Object.entries(cat.policy_fields).map(([k, f]) => (
                <div key={k}>
                  <div className="spread"><label className="label" htmlFor={`pol-${k}`}>{f.label}</label><span className="num" style={{ fontWeight: 600 }}>{Math.round(draft.policy[k] * 100)}%</span></div>
                  <input id={`pol-${k}`} type="range" min={0} max={1} step={0.01} value={draft.policy[k]} disabled={!editable} onChange={(e) => setDraft({ ...draft, policy: { ...draft.policy, [k]: Number(e.target.value) } })} />
                  <div className="tiny muted">{f.help}</div>
                </div>
              ))}
            </div>
          </section>
          <Preview rules={draft.rules} cat={cat} site={data.template} key={JSON.stringify(Object.fromEntries(Object.entries(draft.rules).map(([k, v]) => [k, v.enabled])))} />
          <Link to={`/tests/new?rulebook=${id}`} className="btn btn-dark btn-block">Build a test from this rulebook</Link>
        </div>
      </div>
      <Confirm open={confirmDel} title="Delete this rulebook?" confirmLabel="Delete" tone="danger" busy={busy === 'del'} onClose={() => setConfirmDel(false)}
        onConfirm={() => run('del', async () => { await api.del(`/api/rulebooks/${id}`); nav('/rulebooks'); }, 'Rulebook deleted.')}>
        This cannot be undone.
      </Confirm>
      <NewRulebook open={copy} onClose={() => setCopy(false)} copyFrom={data} />
      {busy === 'arch' && <Spinner />}
    </>
  );
}
