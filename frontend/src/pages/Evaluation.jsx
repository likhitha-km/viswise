import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Download, FileText, Pause, Pencil, Play, RefreshCw, Square } from 'lucide-react';
import { api, download, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { GroupedBars } from '../components/Charts.jsx';
import { PageHead } from '../components/Layout.jsx';
import Realism from '../components/Realism.jsx';
import { ConditionTable, Heatmap, ReadinessDetail } from '../components/Results.jsx';
import SceneView from '../components/SceneView.jsx';
import { Alert, Badge, Button, Confirm, Drawer, Dropdown, Empty, ErrorState, Field, Metric, Modal, PageLoading, Pager, Progress, Seg, Tabs, useAction } from '../components/ui.jsx';
import { BAND, COND, EVAL_STATUS, TWIN, VERDICT, VIEW, answerText, money, pct, secs, statusTone, when } from '../format.js';

function Live({ e }) {
  const names = Object.fromEntries(e.model_ids.map((id, i) => [id, e.models?.[i]]));
  const per = e.per_model_total || 1;
  return (
    <section className="card card-pad stack" data-reveal>
      <div className="spread">
        <h3 className="serif row-sm">{e.status === 'running' && <span className="live-dot" style={{ color: 'var(--ok)' }} />}{e.status === 'paused' ? 'Paused' : e.status === 'queued' ? 'Waiting to start' : e.status === 'failed' ? 'Interrupted' : 'Collecting answers'}</h3>
        <span className="num">{e.done} of {e.total}</span>
      </div>
      <Progress value={e.total ? e.done / e.total : 0} tone="yellow" label="Overall progress" />
      {e.message && <Alert tone={e.status === 'paused' ? 'warn' : e.status === 'failed' ? 'danger' : ''}>{e.message}</Alert>}
      <div className="stack-sm">
        {e.model_ids.map((id) => {
          const l = e.live?.[id] || { done: 0, correct: 0 };
          return (
            <div key={id} className="bar-row" style={{ gridTemplateColumns: 'minmax(140px, 240px) 1fr 150px' }}>
              <span className="small">{names[id]}</span>
              <Progress value={l.done / per} label={`${names[id]} progress`} />
              <span className="small num" style={{ textAlign: 'right' }}>{l.done}/{per}{l.done > 0 && <span className="muted"> · {pct(l.correct / l.done)} right</span>}</span>
            </div>
          );
        })}
      </div>
      <p className="small muted">Cost so far {money(e.cost_usd)} of an estimated {money(e.estimate_usd)}. You can leave this page; the run continues.</p>
    </section>
  );
}

function Scorecard({ s, cat, photo }) {
  const models = s.models;
  const [sel, setSel] = useState(models.find((m) => m.provider !== 'baseline')?.id || models[0]?.id);
  const m = models.find((x) => x.id === sel) || models[0];
  const catData = Object.keys(cat.categories).filter((k) => models.some((x) => x.by_category?.[k])).map((k) => ({
    label: cat.categories[k].name.replace('Measure with the scale bar', 'Measuring'),
    ...Object.fromEntries(models.map((x) => [x.id, x.by_category?.[k]?.acc ?? null])),
  }));
  return (
    <div className="stack-lg">
      <section className="card">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Model</th><th className="r">Right</th><th className="r">Hazards caught</th><th className="r">False alarms</th>{!photo && <th className="r">Twin consistency</th>}<th className="r">Usable answers</th>{!photo && <th className="r">Gain from seeing</th>}<th>Verdict</th></tr></thead>
            <tbody>
              {models.map((x) => (
                <tr key={x.id}>
                  <td><strong>{x.name}</strong>{x.provider === 'baseline' && <span className="tiny muted" style={{ display: 'block' }}>Reference</span>}{x.provider === 'human' && <span className="tiny muted" style={{ display: 'block' }}>Inspector</span>}</td>
                  <td className="r num">{pct(x.acc)}<span className="tiny muted" style={{ display: 'block' }}>{pct(x.ci?.[0])} to {pct(x.ci?.[1])}</span></td>
                  <td className="r num">{pct(x.recall)}</td>
                  <td className="r num">{pct(x.false_alarm_rate)}</td>
                  {!photo && <td className="r num">{pct(x.twin_consistency)}</td>}
                  <td className="r num">{pct(x.format_reliability)}</td>
                  {!photo && <td className="r num">{x.eyes_gap == null ? '–' : `${x.eyes_gap > 0 ? '+' : ''}${Math.round(x.eyes_gap * 100)} pts`}</td>}
                  <td><span className={`vbadge ${x.readiness.verdict}`}>{VERDICT[x.readiness.verdict]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card-body" style={{ paddingTop: 0 }}><p className="tiny muted">The range under each score shows where the true value most likely lies.{photo ? ' With only a few photos the range is wide, so add more photos for a firmer answer.' : ' Gain from seeing compares each model with a text-only model that never sees the image.'}</p></div>
      </section>
      <section className="card">
        <header className="card-head"><h3>By question type</h3></header>
        <div className="card-body"><GroupedBars data={catData} series={models.map((x) => ({ key: x.id, name: x.name }))} /></div>
      </section>
      {!photo && <section className="card">
        <header className="card-head"><h3>Where it struggles</h3>
          {models.length > 1 && <select className="select" style={{ width: 'auto', minHeight: 36 }} value={sel} onChange={(e) => setSel(e.target.value)} aria-label="Model">{models.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>}
        </header>
        <div className="card-body stack">
          <Heatmap m={m} capabilities={cat.capabilities} bands={cat.bands} />
          <p className="tiny muted">Share of tasks answered correctly, by skill and difficulty.</p>
        </div>
      </section>}
    </div>
  );
}

function Robustness({ s, cat }) {
  const models = s.models;
  return (
    <div className="stack-lg">
      <section className="card">
        <header className="card-head"><h3>Twins</h3><span className="small muted">Right on both versions of a pair</span></header>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Model</th>{Object.keys(cat.twin_kinds).map((k) => <th key={k} className="r">{cat.twin_kinds[k].name}</th>)}<th className="r">Walking-route traps fallen for</th></tr></thead>
            <tbody>
              {models.map((m) => (
                <tr key={m.id}>
                  <td>{m.name}</td>
                  {Object.keys(cat.twin_kinds).map((k) => <td key={k} className="r num">{m.twins?.[k]?.pairs ? <>{pct(m.twins[k].rate)}<span className="tiny muted"> of {m.twins[k].pairs}</span></> : '–'}</td>)}
                  <td className="r num">{m.route_traps?.n ? `${m.route_traps.fell} of ${m.route_traps.n}` : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card-body" style={{ paddingTop: 0 }}>
          <div className="grid grid-3" style={{ gap: 12 }}>
            {Object.values(cat.twin_kinds).map((t) => <div key={t.key} className="small muted"><strong className="text-2">{t.name}.</strong> {t.description}</div>)}
          </div>
        </div>
      </section>
      <section className="card"><header className="card-head"><h3>Camera conditions</h3><span className="small muted">Change from clear in points, shown when there are at least 5 answers</span></header><ConditionTable models={models} kind="condition" /></section>
      <section className="card"><header className="card-head"><h3>Overhead, angled or plan</h3></header><ConditionTable models={models} kind="view" /></section>
      <section className="card">
        <header className="card-head"><h3>By difficulty</h3></header>
        <div className="card-body">
          <GroupedBars height={260} data={cat.bands.map((b) => ({ label: BAND[b], ...Object.fromEntries(models.map((m) => [m.id, m.by_band?.[b]?.acc ?? null])) }))} series={models.map((m) => ({ key: m.id, name: m.name }))} />
        </div>
      </section>
    </div>
  );
}

function MistakeDrawer({ id, onClose, cat }) {
  const { data: r } = useApi(id ? `/api/responses/${id}` : null);
  return (
    <Drawer open={!!id} onClose={onClose} title={r ? cat.failures[r.failure]?.name || (r.correct ? 'Correct answer' : 'Answer') : 'Loading'} subtitle={r ? `${r.code} · ${r.model}` : ''}>
      {!r ? <PageLoading /> : (<>
        <SceneView src={r.image} frame={r.frame} tags={r.tags} evidence={r.evidence} defaultOn alt="Task image" />
        <div className="stack" style={{ marginTop: 18 }}>
          <p>{r.question}</p>
          <div className="grid grid-2" style={{ gap: 12 }}>
            <div className="answer-box right"><div className="lbl">Correct answer</div><div className="val">{answerText(r.answer_type, r.expected, cat.rules)}</div></div>
            <div className={`answer-box ${r.correct ? 'right' : 'wrong'}`}><div className="lbl">{r.model} said</div><div className="val">{answerText(r.answer_type, r.prediction, cat.rules)}</div></div>
          </div>
          {r.failure && <p className="small muted">{cat.failures[r.failure]?.description}</p>}
          {r.reason && <div><h4 style={{ marginBottom: 6 }}>Its explanation</h4><p className="small text-2">“{r.reason}”</p></div>}
          {r.twin && (
            <div className="inset" style={{ padding: 14 }}>
              <h4 style={{ marginBottom: 8 }}>{TWIN[r.twin.relation]}</h4>
              <p className="small">On the original ({VIEW[r.twin.view]}, {COND[r.twin.condition]}) it answered <strong>{answerText(r.answer_type, r.twin.prediction, cat.rules)}</strong>, which was {r.twin.correct ? 'right' : 'wrong'}.</p>
            </div>
          )}
          {r.others.length > 0 && (
            <div><h4 style={{ marginBottom: 8 }}>Other models on this task</h4>
              <div className="stack-sm">{r.others.map((o, i) => <div key={i} className="spread small"><span>{o.model}</span><span className="row-sm">{answerText(r.answer_type, o.prediction, cat.rules)}<Badge tone={o.correct ? 'ok' : 'danger'}>{o.correct ? 'Right' : 'Wrong'}</Badge></span></div>)}</div>
            </div>
          )}
          <details><summary className="small" style={{ cursor: 'pointer' }}>Full reply</summary><div className="code-block" style={{ marginTop: 8 }}>{r.raw || r.error || 'No reply.'}</div></details>
          <p className="tiny muted">Answered in {secs(r.latency_ms)}{r.attempts > 1 ? ` after ${r.attempts} tries` : ''}.</p>
        </div>
      </>)}
    </Drawer>
  );
}

function Mistakes({ e, s, cat }) {
  const [params] = useSearchParams();
  const [f, setF] = useState({ model: s.models.find((m) => m.provider !== 'baseline')?.id || '', failure: params.get('failure') || '', category: '', condition: '' });
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(null);
  const qs = new URLSearchParams({ correct: 'false', offset, limit: 20, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) }).toString();
  const { data } = useApi(`/api/evaluations/${e.id}/responses?${qs}`);
  useEffect(() => setOffset(0), [f]);
  const m = s.models.find((x) => x.id === f.model);
  const fails = m ? Object.entries(m.failures || {}) : [];
  return (
    <div className="stack-lg">
      <div className="filters">
        <select className="select" value={f.model} onChange={(ev) => setF({ ...f, model: ev.target.value, failure: '' })} aria-label="Model">
          <option value="">All models</option>{s.models.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
        <select className="select" value={f.category} onChange={(ev) => setF({ ...f, category: ev.target.value })} aria-label="Question type">
          <option value="">All question types</option>{Object.values(cat.categories).map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
        </select>
        <select className="select" value={f.condition} onChange={(ev) => setF({ ...f, condition: ev.target.value })} aria-label="Condition">
          <option value="">Any condition</option>{Object.entries(COND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      {fails.length > 0 && (
        <div className="chips">
          <button type="button" className={`chip chip-sm ${!f.failure ? 'on' : ''}`} onClick={() => setF({ ...f, failure: '' })}>All mistakes</button>
          {fails.map(([k, n]) => <button key={k} type="button" className={`chip chip-sm ${f.failure === k ? 'on' : ''}`} onClick={() => setF({ ...f, failure: k })}>{cat.failures[k]?.name} · {n}</button>)}
        </div>
      )}
      {!data ? <PageLoading /> : data.items.length === 0 ? <Empty art="empty-review" title="No mistakes here">Nothing matches these filters.</Empty> : (
        <>
          <div className="task-grid">
            {data.items.map((r) => (
              <button key={r.id} type="button" className="task-card" style={{ border: 0, textAlign: 'left', cursor: 'pointer', font: 'inherit' }} onClick={() => setOpen(r.id)}>
                <div className="thumb"><img src={`${r.image}?w=480`} alt="" loading="lazy" /></div>
                <div className="meta"><Badge tone="danger">{cat.failures[r.failure]?.name || 'Wrong'}</Badge>{!f.model && <Badge tone="outline">{r.model}</Badge>}<Badge tone="outline">{COND[r.condition]}</Badge></div>
                <div className="q">{r.question}</div>
                <div className="small" style={{ padding: '0 6px' }}><span className="muted">Expected</span> {answerText(r.answer_type, r.expected, cat.rules)}<br /><span className="muted">Said</span> {answerText(r.answer_type, r.prediction, cat.rules)}</div>
              </button>
            ))}
          </div>
          <Pager total={data.total} offset={offset} limit={20} onChange={setOffset} />
        </>
      )}
      <MistakeDrawer id={open} onClose={() => setOpen(null)} cat={cat} />
    </div>
  );
}

function Compare({ s }) {
  const names = Object.fromEntries(s.models.map((m) => [m.id, m.name]));
  if (!s.compare.length) return <Empty title="Add another model to compare">Comparisons appear when an evaluation has two or more models.</Empty>;
  return (
    <section className="card">
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Pair</th><th className="r">Tasks both answered</th><th className="r">Only the first got right</th><th className="r">Only the second got right</th><th>What it means</th></tr></thead>
          <tbody>
            {s.compare.map((c) => (
              <tr key={`${c.a}${c.b}`}>
                <td className="wrap"><strong>{names[c.a]}</strong><span className="muted"> and </span><strong>{names[c.b]}</strong></td>
                <td className="r num">{c.shared}</td><td className="r num">{c.a_only}</td><td className="r num">{c.b_only}</td>
                <td className="wrap small">{c.significant ? <><Badge tone="ok">Real difference</Badge> {names[c.leader]} is better</> : <><Badge>Could be chance</Badge> Not enough evidence to pick one</>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card-body" style={{ paddingTop: 0 }}><p className="tiny muted">Pairs are compared only on the tasks where they disagree. A real difference means a gap this large would happen by luck less than one time in twenty.</p></div>
    </section>
  );
}

function CostSpeed({ s, e }) {
  const real = s.models.filter((m) => m.provider !== 'baseline' && m.provider !== 'human');
  return (
    <div className="stack-lg">
      <div className="grid grid-4" data-reveal-stagger>
        <Metric label="Total cost of this run" value={money(e.cost_usd)} sub={`Estimated ${money(e.estimate_usd)}`} />
        <Metric label="Answers collected" value={e.done.toLocaleString()} />
        <Metric label="Tasks in the test" value={s.tasks} />
        <Metric label="Started" value={when(e.started_at)} sub={e.finished_at ? `Finished ${when(e.finished_at)}` : null} />
      </div>
      {real.length === 0 ? <Alert>Reference models are free and answer instantly, so there is nothing to compare here yet.</Alert> : (
        <section className="card">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th><th className="r">Cost</th><th className="r">Cost per right answer</th><th className="r">Cost per hazard caught</th><th className="r">Typical reply</th><th className="r">Slowest replies</th></tr></thead>
              <tbody>
                {real.map((m) => {
                  const caught = Object.values(m.hazards || {}).reduce((a, h) => a + h.caught, 0);
                  return (
                    <tr key={m.id}>
                      <td>{m.name}</td><td className="r num">{money(m.cost)}</td><td className="r num">{money(m.cost_per_correct)}</td>
                      <td className="r num">{caught ? money(m.cost / caught) : '–'}</td><td className="r num">{secs(m.latency_p50)}</td><td className="r num">{secs(m.latency_p95)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="card-body" style={{ paddingTop: 0 }}><p className="tiny muted">Cost per hazard caught is the price of one correct safety alert, the number that matters when you scale to every camera on site.</p></div>
        </section>
      )}
    </div>
  );
}

export default function Evaluation() {
  const { id } = useParams();
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'readiness';
  const { data: e, error, reload, setData } = useApi(`/api/evaluations/${id}`, { poll: (d) => (['queued', 'running'].includes(d.status) ? 2000 : 0) });
  const [busy, run] = useAction();
  const [stop, setStop] = useState(false);
  const [pick, setPick] = useState(null);
  const [rename, setRename] = useState(null);
  const s = e?.summary;
  const realModels = useMemo(() => (s?.models || []).filter((m) => m.provider !== 'baseline'), [s]);
  const focus = (s?.models || []).find((m) => m.id === pick) || realModels[0] || s?.models?.[0];
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!e || !cat) return <PageLoading />;
  const running = ['queued', 'running', 'paused', 'failed'].includes(e.status);
  const act = (a) => run(a, async () => setData(await api.post(`/api/evaluations/${id}/${a}`)), { pause: 'Paused.', resume: 'Resumed.', cancel: 'Stopped. Results so far are shown.' }[a]);
  return (
    <>
      <PageHead crumbs={[{ label: 'Evaluations', to: '/evaluations' }, { label: e.name }]} title={e.name}
        actions={<>
          {can('build') && e.status === 'running' && <Button icon={Pause} loading={busy === 'pause'} onClick={() => act('pause')}>Pause</Button>}
          {can('build') && ['paused', 'failed'].includes(e.status) && <Button variant="dark" icon={Play} loading={busy === 'resume'} onClick={() => act('resume')}>Resume</Button>}
          {can('build') && running && <Button variant="ghost" icon={Square} onClick={() => setStop(true)}>Stop</Button>}
          {s && (
            <Dropdown label="Download results" trigger={(p) => <Button icon={Download} onClick={p.toggle} aria-expanded={p['aria-expanded']}>Download</Button>}>
              <button type="button" className="menu-item" onClick={() => run('csv', () => download(`/api/evaluations/${id}/export?fmt=csv`, 'results.csv'))}>Spreadsheet (CSV)</button>
              <button type="button" className="menu-item" onClick={() => run('json', () => download(`/api/evaluations/${id}/export?fmt=json`, 'results.json'))}>Full detail (JSON)</button>
            </Dropdown>
          )}
          {can('build') && <Button variant="ghost" icon={Pencil} aria-label="Rename this evaluation" onClick={() => setRename(e.name)} />}
          {s && can('build') && <Button variant="ghost" icon={RefreshCw} loading={busy === 'refresh'} onClick={() => run('refresh', async () => setData(await api.post(`/api/evaluations/${id}/refresh`)), 'Results recalculated.')} aria-label="Recalculate results" />}
          {s && can('share') && <Button variant="primary" icon={FileText} loading={busy === 'rep'} onClick={() => run('rep', async () => { const r = await api.post('/api/reports', { evaluation_id: id }); nav(`/reports/${r.id}?customise=1`); }, 'Report created.')}>Create report</Button>}
        </>}>
        <span className="row-sm" style={{ display: 'inline-flex' }}>
          <Badge tone={statusTone(e.status)}>{EVAL_STATUS[e.status]}</Badge>
          <span>On <Link to={`/tests/${e.suite.id}`}>{e.suite.name}</Link> · {e.suite.tasks} tasks · rulebook {e.suite.rulebook} version {e.suite.rulebook_version}</span>
        </span>
      </PageHead>
      {running && <Live e={e} />}
      {!s && !running && <Empty title="No results">This run finished without any answers.</Empty>}
      {s && (
        <div className="stack-lg" style={{ marginTop: running ? 28 : 0 }}>
          {e.status === 'cancelled' && <Alert tone="warn">This run was stopped early. Results cover only the answers collected.</Alert>}
          <div className="spread">
            <Tabs value={tab} onChange={(t) => setParams(t === 'readiness' ? {} : { tab: t })} tabs={[
              { key: 'readiness', label: 'Readiness' }, { key: 'scorecard', label: 'Scorecard' }, { key: 'robustness', label: 'Robustness' },
              { key: 'mistakes', label: 'Mistakes' }, { key: 'compare', label: 'Compare' }, { key: 'realism', label: 'Real-world check' }, { key: 'cost', label: 'Cost and speed' },
            ]} />
          </div>
          {tab === 'readiness' && focus && (
            <div className="stack-lg">
              {s.models.length > 1 && <Seg label="Model" value={focus.id} onChange={setPick} options={s.models.map((m) => ({ value: m.id, label: m.name }))} />}
              <ReadinessDetail m={focus} inspectors={e.inspectors} />
              {focus.provider === 'baseline' && <Alert>This is a reference model. It shows what a score looks like with no real understanding, so any model worth using should clearly beat it.</Alert>}
            </div>
          )}
          {tab === 'scorecard' && <Scorecard s={s} cat={cat} photo={e.suite.kind === 'photos'} />}
          {tab === 'robustness' && (e.suite.kind === 'photos' ? (
            <Empty art="empty-data" title="Robustness is measured on generated tests">
              A photo test shows each photo once, just as it was taken. To see whether a model holds up under low light, glare or a worker moved just across a limit, run it on a test built from a rulebook, where Viswise changes one thing at a time.
            </Empty>
          ) : <Robustness s={s} cat={cat} />)}
          {tab === 'mistakes' && <Mistakes e={e} s={s} cat={cat} />}
          {tab === 'compare' && <Compare s={s} />}
          {tab === 'realism' && <Realism id={id} />}
          {tab === 'cost' && <CostSpeed s={s} e={e} />}
        </div>
      )}
      {rename != null && (
        <Modal open onClose={() => setRename(null)} title="Rename evaluation"
          footer={<><Button onClick={() => setRename(null)}>Cancel</Button><Button variant="primary" loading={busy === 'rename'} disabled={!rename.trim()}
            onClick={() => run('rename', async () => { await api.patch(`/api/evaluations/${id}`, { name: rename.trim() }); setRename(null); reload(); }, 'Renamed.')}>Save</Button></>}>
          <Field label="Name" htmlFor="ev-name"><input id="ev-name" className="input" value={rename} maxLength={120} autoFocus onChange={(ev) => setRename(ev.target.value)} placeholder="For example: Shortlist for the north dock" /></Field>
        </Modal>
      )}
      <Confirm open={stop} title="Stop this run?" confirmLabel="Stop run" tone="danger" busy={busy === 'cancel'} onClose={() => setStop(false)} onConfirm={async () => { await act('cancel'); setStop(false); }}>
        Answers collected so far are kept and results are calculated from them. A stopped run cannot be resumed.
      </Confirm>
    </>
  );
}
