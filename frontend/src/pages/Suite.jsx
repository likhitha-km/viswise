import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Check, CheckCircle2, Download, Eye, Flag, Lock, PlayCircle, RefreshCw, ShieldCheck, Sparkles, Trash2, UserCheck, Users, XCircle } from 'lucide-react';
import { api, download, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import PhotoBoard, { photoAnswer } from '../components/PhotoBoard.jsx';
import SceneView from '../components/SceneView.jsx';
import { Alert, Badge, Button, Confirm, Empty, ErrorState, Field, Metric, Modal, PageLoading, Pager, Progress, Tabs, useAction, useToast } from '../components/ui.jsx';
import { BAND, COND, SUITE_STATUS, TWIN, VIEW, answerText, isPhotoTest, pct, statusTone, when } from '../format.js';

function Bars({ rows, total }) {
  const max = Math.max(1, ...rows.map((r) => r[1]));
  return (
    <div className="stack-sm bar-list" data-reveal>
      {rows.map(([label, n], i) => (
        <div className="bar-row" key={label} style={{ '--i': i }}>
          <span className="small">{label}</span>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${(n / max) * 100}%` }} /></div>
          <span className="small num r" style={{ textAlign: 'right' }}>{n}{total ? <span className="muted"> · {pct(n / total)}</span> : null}</span>
        </div>
      ))}
    </div>
  );
}

function Overview({ s, cat, reload }) {
  const { can } = useAuth();
  const [busy, run] = useAction();
  const q = s.quality || {};
  const ic = s.integrity || {};
  const ds = q.dataset || {};
  const c = s.counts || {};
  return (
    <div className="stack-lg">
      <div className="grid grid-4" data-reveal-stagger>
        <Metric label="Checked tasks ready to use" value={c.valid ?? 0} sub={`${c.scenes ?? 0} scenes`} />
        <Metric label="Set aside by the quality gate" value={c.quarantined ?? 0} sub={c.total ? `${pct((c.quarantined || 0) / c.total)} of all tasks` : null} />
        <Metric label="Planted faults caught" value={ic.total ? `${ic.caught} of ${ic.total}` : '–'} sub="Our own checker, tested" icon={ShieldCheck} tone={ic.rate === 1 ? 'ok' : ic.total ? 'warn' : undefined} />
        <Metric label="Twin pairs" value={Object.values(c.twins || {}).reduce((a, b) => a + b, 0)} sub={Object.entries(c.twins || {}).map(([k, v]) => `${v} ${TWIN[k].split(' ')[0].toLowerCase()}`).join(', ') || 'None'} />
      </div>
      <div className="grid grid-2">
        <section className="card">
          <header className="card-head"><h3><span className="card-icon"><CheckCircle2 size={16} /></span>Quality gate</h3><span className="small muted">Every task must pass all checks</span></header>
          <div className="card-body">
            {Object.entries(q.gates || {}).map(([k, g]) => (
              <div className="gate-row" key={k}>
                {g.passed === g.total ? <Check size={20} className="ok-ico" /> : <span className="num small" style={{ fontWeight: 700 }}>{g.total - g.passed}</span>}
                <div><strong>{g.name}</strong> <span className="small muted">· {g.passed} of {g.total} passed</span><div className="small muted">{g.description}</div></div>
              </div>
            ))}
            {['balance', 'twins', 'difficulty'].filter((k) => ds[k]).map((k) => (
              <div className="gate-row" key={k}>
                {ds[k].ok ? <Check size={20} className="ok-ico" /> : <XCircle size={20} className="bad-ico" />}
                <div><strong>{cat.gates[k].name}</strong><div className="small muted">{ds[k].detail}</div></div>
              </div>
            ))}
            <div className="gate-row">
              {s.eyes?.status === 'done' ? <Check size={20} className="ok-ico" /> : <Eye size={20} className="muted" />}
              <div><strong>{cat.gates.eyes.name}</strong>
                <div className="small muted">{s.eyes?.status === 'done' ? `${s.eyes.removed} tasks a text-only model answered without the image were set aside.`
                  : s.eyes?.status === 'running' || s.eyes?.status === 'queued' ? 'Running now.' : s.eyes?.status === 'unavailable' ? s.eyes.message : cat.gates.eyes.description}</div>
              </div>
            </div>
          </div>
        </section>
        <section className="card">
          <header className="card-head"><h3><span className="card-icon"><ShieldCheck size={16} /></span>Integrity check</h3>{ic.rate != null && <Badge tone={ic.rate === 1 ? 'ok' : 'warn'}>{pct(ic.rate)} caught</Badge>}</header>
          <div className="card-body stack">
            <p className="small text-2">Before this test could be used, we planted deliberately broken copies of real tasks. The quality gate had to catch them.</p>
            {(ic.by_kind || []).map((k) => (
              <div className="spread" key={k.kind} style={{ flexWrap: 'nowrap' }}>
                <span className="small">{k.label}</span>
                <span className="row-sm" style={{ flexWrap: 'nowrap' }}><span className="small num">{k.caught} of {k.total}</span>{k.caught === k.total ? <Check size={16} className="ok-ico" /> : <XCircle size={16} className="bad-ico" />}</span>
              </div>
            ))}
            {s.eyes?.status === 'done' && (
              <div className="inset" style={{ padding: 14 }}>
                <strong className="small">Answering without the image</strong>
                <p className="small muted" style={{ marginTop: 4 }}>A text-only model got {pct(s.eyes.blind_accuracy)} right without seeing anything. Tasks it could answer were removed.</p>
              </div>
            )}
            {can('build') && !s.locked && s.status === 'ready' && !['running', 'queued', 'done'].includes(s.eyes?.status) && (
              <Button icon={Eye} loading={busy === 'eyes'} onClick={() => run('eyes', async () => { await api.post(`/api/suites/${s.id}/eyes`); reload(); }, 'Checking which tasks truly need the image.')}>Check which tasks need the image</Button>
            )}
          </div>
        </section>
      </div>
      <div className="grid grid-2">
        <section className="card"><header className="card-head"><h3>Question types</h3></header><div className="card-body">
          <Bars rows={Object.entries(c.by_category || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => [cat.categories[k]?.name || k, n])} total={c.valid} />
        </div></section>
        <section className="card"><header className="card-head"><h3>Difficulty and conditions</h3></header><div className="card-body stack-lg">
          <Bars rows={cat.bands.map((b) => [BAND[b], c.by_band?.[b] || 0])} total={c.valid} />
          <Bars rows={Object.keys(COND).filter((k) => c.by_condition?.[k]).map((k) => [COND[k], c.by_condition[k]])} total={c.valid} />
          <Bars rows={Object.keys(VIEW).filter((k) => c.by_view?.[k]).map((k) => [VIEW[k], c.by_view[k]])} total={c.valid} />
        </div></section>
      </div>
      <section className="card card-pad">
        <h3 style={{ marginBottom: 12 }}>Recipe</h3>
        <dl className="kv">
          <dt>Rulebook</dt><dd>{s.rulebook_name} (version {s.rulebook_version})</dd>
          <dt>Repeat code</dt><dd className="mono">{s.seed}</dd>
          <dt>Fingerprint</dt><dd className="mono small">{s.fingerprint ? `${s.fingerprint.slice(0, 16)}…` : '–'}</dd>
          <dt>Built</dt><dd>{when(s.created_at)}{s.locked && <> · locked {when(s.locked_at)}</>}</dd>
        </dl>
      </section>
    </div>
  );
}

function TaskCard({ t, cat }) {
  return (
    <Link to={`/tasks/${t.id}`} className="task-card">
      <div className="thumb"><img src={`${t.image}?w=480`} alt="" loading="lazy" /></div>
      <div className="meta">
        <Badge>{cat.categories[t.category]?.name}</Badge>
        <Badge tone="outline">{BAND[t.band]}</Badge>
        {t.twin_kind && t.twin_kind !== 'base' && <Badge tone="yellow">{TWIN[t.twin_kind]}</Badge>}
        {t.review === 'confirmed' && <Badge tone="ok"><Check size={12} />Confirmed</Badge>}
        {t.review === 'flagged' && <Badge tone="danger"><Flag size={12} />Flagged</Badge>}
      </div>
      <div className="q">{t.question}</div>
      {t.status === 'quarantined' && <div className="tiny" style={{ padding: '0 6px', color: 'var(--danger)' }}>Set aside: {t.failed_gates.map((g) => cat.gates[g]?.name || 'Reviewer flag').join(', ')}</div>}
    </Link>
  );
}

function TaskBrowser({ s, cat, status = 'valid' }) {
  const [f, setF] = useState({ category: '', band: '', view: '', condition: '', twin: '', q: '' });
  const [offset, setOffset] = useState(0);
  const qs = new URLSearchParams({ status, offset, limit: 24, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) }).toString();
  const { data, error } = useApi(`/api/suites/${s.id}/tasks?${qs}`);
  useEffect(() => setOffset(0), [f]);
  const sel = (k, opts, label) => (
    <select className="select" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} aria-label={label}>
      <option value="">{label}</option>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  return (
    <div className="stack">
      <div className="filters">
        <input className="input" placeholder="Search questions" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Search questions" />
        {sel('category', Object.values(cat.categories).filter((c) => !isPhotoTest(s) || ['rule', 'counting', 'detection'].includes(c.key)).map((c) => [c.key, c.name]), 'All question types')}
        {!isPhotoTest(s) && <>
          {sel('band', cat.bands.map((b) => [b, BAND[b]]), 'Any difficulty')}
          {sel('view', Object.entries(VIEW).filter(([k]) => k !== 'photo'), 'Any view')}
          {sel('condition', Object.entries(COND).filter(([k]) => k !== 'as_taken'), 'Any condition')}
          {sel('twin', [['any', 'Any twin'], ...Object.entries(cat.twin_kinds).map(([k, v]) => [k, v.name])], 'Twins and singles')}
        </>}
      </div>
      {error ? <ErrorState error={error} /> : !data ? <div className="task-grid">{Array.from({ length: 8 }, (_, i) => <div key={i} className="skeleton" style={{ height: 260, borderRadius: 22 }} />)}</div>
        : data.items.length === 0 ? <Empty art="empty-review" title={status === 'valid' ? (isPhotoTest(s) && !f.q && !f.category ? 'No confirmed answers yet' : 'No tasks match') : 'Nothing was set aside'}>
          {status === 'valid' ? (isPhotoTest(s) && !f.q && !f.category ? 'Questions appear here once a colleague confirms their answer.' : 'Try clearing a filter.') : (isPhotoTest(s) ? 'No answer has been flagged.' : 'Every task passed the quality gate.')}</Empty> : (
          <>
            <div className="task-grid">{data.items.map((t) => <TaskCard key={t.id} t={t} cat={cat} />)}</div>
            <Pager total={data.total} offset={offset} limit={24} onChange={setOffset} />
          </>
        )}
    </div>
  );
}

function ReviewQueue({ s, cat, reloadSuite, solo }) {
  const { can, me } = useAuth();
  const toast = useToast();
  const photo = isPhotoTest(s);
  const { data, reload } = useApi(photo ? `/api/suites/${s.id}/tasks?status=pending&limit=200` : `/api/suites/${s.id}/tasks?status=valid&review=unreviewed&limit=1`);
  const [task, setTask] = useState(null);
  const [note, setNote] = useState('');
  const [flagging, setFlagging] = useState(false);
  const [busy, setBusy] = useState(false);
  const items = data?.items || [];
  const mine = (t) => t.labeled_by && t.labeled_by === me?.user?.id;
  const pick = photo ? (items.find((t) => !mine(t)) || (solo ? items[0] : null)) : items[0];
  const id = pick?.id;
  const left = photo ? items.filter((t) => solo || !mine(t)).length : data?.total;
  useEffect(() => { setTask(null); if (id) api.get(`/api/tasks/${id}`).then(setTask); }, [id]);
  if (!can('review')) return <Empty title="Reviews are for reviewers and engineers">You can browse every task in the Tasks tab.</Empty>;
  if (s.locked) return <Alert>This test is locked, so reviews are closed. Results stay comparable across every evaluation that used it.</Alert>;
  if (!data) return <PageLoading />;
  if (photo && !id && items.length > 0) return (
    <Empty art="empty-review" title="Waiting for a colleague" action={can('admin') && <Link to="/settings?tab=members" className="btn"><Users size={16} />Invite a reviewer</Link>}>
      Every answer still waiting was given by you. Someone else in your workspace needs to confirm it, so no answer is checked only by the person who gave it.
    </Empty>
  );
  if (!id) return <Empty art="empty-review" title={photo ? 'Every answer is confirmed' : 'All tasks reviewed'}>{photo ? 'Add more photos or questions on the Photos tab, or evaluate models on the confirmed ones.' : 'Every checked task has been looked at by a person. Nice work.'}</Empty>;
  const act = async (verdict) => {
    setBusy(true);
    try {
      await api.post(`/api/tasks/${id}/review`, { verdict, note });
      toast.ok(verdict === 'confirm' ? 'Confirmed.' : 'Flagged and set aside.');
      setNote(''); setFlagging(false); reload(); reloadSuite();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <div className="split-wide">
      <div>{task ? <SceneView src={task.image} frame={task.frame} tags={task.tags} evidence={task.evidence} alt="Task image" /> : <div className="skeleton" style={{ aspectRatio: '1280/824' }} />}</div>
      <div className="stack">
        <div className="spread"><span className="small muted">{left} left to {photo ? 'confirm' : 'review'}</span>{task && <Link to={`/tasks/${task.id}`} className="small">Open full details</Link>}</div>
        {task && (
          <section className="card card-pad stack">
            <div className="row-sm"><Badge>{cat.categories[task.category]?.name}</Badge><Badge tone="outline">{VIEW[task.view]}</Badge><Badge tone="outline">{COND[task.condition]}</Badge></div>
            <p>{task.question}</p>
            <div className="answer-box"><div className="lbl">{photo ? (mine(task) ? 'Your answer' : 'Answer a colleague gave') : 'Reference answer'}</div><div className="val">{photo ? photoAnswer({ ...task, kind: task.meta?.photo_kind }) : answerText(task.answer_type, task.answer, cat.rules)}</div></div>
            <p className="small muted">{photo ? 'Look closely at the photo. Confirm if you would give the same answer; flag it if the photo does not clearly show it.' : 'Use Show evidence on the image to see what the answer is based on. Confirm if you agree; flag it if a fair inspector could answer differently.'}</p>
            {flagging && (
              <Field label="What is wrong?" htmlFor="flag-note"><textarea id="flag-note" className="textarea" value={note} onChange={(e) => setNote(e.target.value)} placeholder={photo ? 'For example: the forklift is mostly out of frame' : 'For example: W3 looks like it is wearing a vest'} autoFocus /></Field>
            )}
            <div className="row">
              {!flagging ? (<>
                <Button variant="primary" icon={Check} loading={busy} onClick={() => act('confirm')}>Confirm</Button>
                <Button icon={Flag} onClick={() => setFlagging(true)}>Flag a problem</Button>
              </>) : (<>
                <Button variant="danger" icon={Flag} loading={busy} disabled={!note.trim()} onClick={() => act('flag')}>Flag and set aside</Button>
                <Button variant="ghost" onClick={() => setFlagging(false)}>Cancel</Button>
              </>)}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

export default function Suite() {
  const { id } = useParams();
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'overview';
  const { data: s, error, reload, setData } = useApi(`/api/suites/${id}`, {
    poll: (d) => (['queued', 'generating', 'checking'].includes(d.status) || ['queued', 'running'].includes(d.eyes?.status) ? 2000 : 0),
  });
  const [busy, run] = useAction();
  const [confirm, setConfirm] = useState(null);
  const [inspector, setInspector] = useState(false);
  const [size, setSize] = useState(20);
  const photo = isPhotoTest(s);
  const { data: pd, reload: reloadPhotos } = useApi(photo ? `/api/suites/${id}/photos` : null);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!s || !cat) return <PageLoading />;
  const building = ['queued', 'generating', 'checking'].includes(s.status);
  const ready = s.status === 'ready';
  const usable = !photo || (s.counts.valid || 0) > 0;
  const refreshAll = () => { reload(); reloadPhotos(); };
  const startInspector = () => run('insp', async () => { const r = await api.post('/api/inspector', { suite_id: s.id, size }); nav(`/inspector/${r.id}`); });
  return (
    <>
      <PageHead crumbs={[{ label: 'Tests', to: '/tests' }, { label: s.name }]} title={s.name}
        actions={ready && usable && <>
          {can('review') && <Button icon={UserCheck} onClick={() => setInspector(true)}>Take it as an inspector</Button>}
          <Button icon={Download} loading={busy === 'exp'} onClick={() => run('exp', () => download(`/api/suites/${s.id}/export`, 'test.zip'), 'Download started.')}>Download</Button>
          {can('build') && !photo && <Button icon={RefreshCw} loading={busy === 'rerun'} onClick={() => run('rerun', async () => { const n = await api.post(`/api/suites/${s.id}/rerun`); nav(`/tests/${n.id}`); }, 'Building the same test with fresh scenes.')}>Fresh scenes</Button>}
          {can('build') && <Link to={`/evaluations/new?suite=${s.id}`} className="btn btn-primary"><PlayCircle size={17} />Evaluate models</Link>}
        </>}>
        <span className="row-sm" style={{ display: 'inline-flex' }}>
          {photo ? <Badge tone="outline">Your own photos</Badge> : <Badge tone={statusTone(s.status)}>{SUITE_STATUS[s.status]}</Badge>}
          {s.locked && <Badge tone="outline"><Lock size={12} />Locked</Badge>}
          <span>{s.rulebook_name} · version {s.rulebook_version} · {photo ? 'started' : 'built'} {when(s.created_at)}</span>
        </span>
      </PageHead>
      {building && (
        <section className="card card-pad stack" style={{ marginBottom: 28 }} data-reveal>
          <div className="spread"><h3 className="serif">{s.message || 'Building'}</h3><span className="num">{Math.round(s.progress * 100)}%</span></div>
          <Progress value={s.progress} tone="yellow" label="Build progress" />
          <p className="small muted">Drawing scenes, proving every answer from the layout and running the quality gate. You can leave this page; building continues.</p>
          {can('build') && <div><Button size="sm" onClick={() => run('cancel', async () => { setData(await api.post(`/api/suites/${s.id}/cancel`)); })}>Stop building</Button></div>}
        </section>
      )}
      {s.status === 'failed' && (
        <div style={{ marginBottom: 24 }}><Alert tone="danger" title="This test did not finish" action={can('build') && <Button size="sm" onClick={() => run('rb', async () => setData(await api.post(`/api/suites/${s.id}/rebuild`)))}>Try again</Button>}>{s.message}</Alert></div>
      )}
      {ready && (
        <>
          <div className="spread" style={{ marginBottom: 24 }}>
            <Tabs value={tab} onChange={(t) => setParams(t === 'overview' ? {} : { tab: t })} tabs={photo ? [
              { key: 'overview', label: 'Photos', count: s.counts.scenes },
              { key: 'tasks', label: 'Confirmed', count: s.counts.valid },
              { key: 'review', label: 'Confirm answers', count: s.locked ? 0 : s.counts.pending },
              { key: 'aside', label: 'Set aside', count: s.counts.quarantined },
              { key: 'runs', label: 'Evaluations', count: s.evaluations.length },
            ] : [
              { key: 'overview', label: 'Overview' },
              { key: 'tasks', label: 'Tasks', count: s.counts.valid },
              { key: 'review', label: 'Review', count: s.locked ? 0 : (s.counts.valid - s.counts.reviewed) },
              { key: 'aside', label: 'Set aside', count: s.counts.quarantined },
              { key: 'runs', label: 'Evaluations', count: s.evaluations.length },
            ]} />
            {can('build') && (
              <div className="row-sm">
                {!s.locked && usable && <Button size="sm" icon={Lock} onClick={() => setConfirm('lock')}>Lock</Button>}
                {!s.locked && s.evaluations.length === 0 && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setConfirm('delete')}>Delete</Button>}
              </div>
            )}
          </div>
          {tab === 'overview' && (photo ? (pd ? <PhotoBoard s={s} data={pd} reload={refreshAll} /> : <PageLoading />) : <Overview s={s} cat={cat} reload={reload} />)}
          {tab === 'tasks' && <TaskBrowser s={s} cat={cat} />}
          {tab === 'review' && (!photo || pd) && <ReviewQueue s={s} cat={cat} reloadSuite={refreshAll} solo={pd?.solo} />}
          {tab === 'aside' && (
            <div className="stack">
              {(s.quality?.fail_reasons || []).length > 0 && (
                <section className="card card-pad">
                  <h3 style={{ marginBottom: 10 }}>Most common reasons</h3>
                  <div className="stack-sm">{s.quality.fail_reasons.map((r, i) => <div key={i} className="spread small"><span>{cat.gates[r.gate]?.name}: {r.detail}</span><span className="num">{r.count}</span></div>)}</div>
                </section>
              )}
              <TaskBrowser s={s} cat={cat} status="quarantined" />
            </div>
          )}
          {tab === 'runs' && (
            s.evaluations.length === 0 ? <Empty title="No evaluations yet" action={can('build') && usable && <Link to={`/evaluations/new?suite=${s.id}`} className="btn btn-primary">Evaluate models</Link>}>{usable ? 'Run one or more models on this test to see how they do.' : 'Once a colleague confirms some answers, you can run models on this test.'}</Empty> : (
              <div className="card"><div className="list" style={{ padding: 8 }}>
                {s.evaluations.map((e) => (
                  <Link key={e.id} to={e.kind === 'inspector' ? `/inspector/${e.id}` : `/evaluations/${e.id}`} className="list-item">
                    <span className="round-icon">{e.kind === 'inspector' ? <UserCheck size={17} /> : <Sparkles size={17} />}</span>
                    <span className="grow"><strong>{e.name}</strong><br /><span className="small muted">{when(e.created_at)}</span></span>
                    <Badge tone={statusTone(e.status)}>{e.status === 'completed' ? 'Finished' : e.status}</Badge>
                  </Link>
                ))}
              </div></div>
            )
          )}
        </>
      )}
      <Confirm open={confirm === 'lock'} title="Lock this test?" confirmLabel="Lock test" busy={busy === 'lock'} onClose={() => setConfirm(null)}
        onConfirm={() => run('lock', async () => { setData(await api.post(`/api/suites/${s.id}/lock`)); setConfirm(null); }, 'Test locked.')}>
        {photo ? 'A locked photo test cannot change: no photos, questions or answers can be added or removed, and answers still waiting for a second look are left out. Every model measured on it is compared fairly.' : 'A locked test cannot change, so every model measured on it is compared fairly. Reviews close. Tests lock on their own when the first evaluation starts.'}
      </Confirm>
      <Confirm open={confirm === 'delete'} title="Delete this test?" confirmLabel="Delete" tone="danger" busy={busy === 'del'} onClose={() => setConfirm(null)}
        onConfirm={() => run('del', async () => { await api.del(`/api/suites/${s.id}`); nav('/tests'); }, 'Test deleted.')}>
        {photo ? 'Its photos, questions and answers will be removed.' : 'Its scenes and tasks will be removed.'} This cannot be undone.
      </Confirm>
      <Modal open={inspector} onClose={() => setInspector(false)} title="Take the test as an inspector"
        footer={<><Button onClick={() => setInspector(false)}>Cancel</Button><Button variant="primary" loading={busy === 'insp'} onClick={startInspector}>Start</Button></>}>
        <div className="stack">
          <p className="text-2">Answer a random sample of the same tasks the models see. Your score becomes the human bar that model results are compared with.</p>
          <Field label={`Number of tasks: ${size}`}><input type="range" min={5} max={60} step={5} value={size} onChange={(e) => setSize(Number(e.target.value))} aria-label="Number of tasks" /></Field>
          <p className="small muted">About {Math.round(size * 0.4)} minutes. You see whether you were right after each answer.</p>
        </div>
      </Modal>
    </>
  );
}
