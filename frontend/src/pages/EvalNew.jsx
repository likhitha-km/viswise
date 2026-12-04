import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Check, PlayCircle } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Alert, Badge, Button, Empty, Field, PageLoading, Seg, useToast } from '../components/ui.jsx';
import { money } from '../format.js';

function Pick({ on, onClick, title, text, badge, disabled }) {
  return (
    <button type="button" className={`option-card ${on ? 'on' : ''}`} onClick={onClick} aria-pressed={on} disabled={disabled} style={disabled ? { opacity: 0.5, cursor: 'not-allowed' } : undefined}>
      <span className="tick">{on && <Check size={13} strokeWidth={3} />}</span>
      <span className="grow"><span className="row-sm"><strong>{title}</strong>{badge}</span>{text && <span className="small muted" style={{ display: 'block', marginTop: 2 }}>{text}</span>}</span>
    </button>
  );
}

export default function EvalNew() {
  const { can } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const { data: suites } = useApi('/api/suites');
  const { data: models } = useApi('/api/models');
  const [suiteId, setSuiteId] = useState(params.get('suite') || '');
  const [picked, setPicked] = useState([]);
  const [think, setThink] = useState('think');
  const [style, setStyle] = useState('steady');
  const [name, setName] = useState('');
  const [est, setEst] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const ready = useMemo(() => (suites || []).filter((s) => s.status === 'ready' && s.counts.valid > 0), [suites]);
  const usable = useMemo(() => (models?.models || []).filter((m) => m.enabled && (m.provider === 'baseline' || m.kind === 'vision')), [models]);
  useEffect(() => { if (!suiteId && ready[0]) setSuiteId(ready[0].id); }, [ready, suiteId]);
  useEffect(() => {
    if (!models || picked.length) return;
    const vis = usable.filter((m) => m.remote && m.status === 'ready').slice(0, 3).map((m) => m.id);
    const rnd = usable.find((m) => m.model_id === 'random');
    setPicked([...vis, ...(rnd ? [rnd.id] : [])]);
  }, [models]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!suiteId || !picked.length) { setEst(null); return undefined; }
    const t = setTimeout(() => api.get(`/api/evaluations/estimate?suite_id=${suiteId}&model_ids=${picked.join(',')}&thinking=${think === 'think'}`).then(setEst).catch((e) => setEst({ error: e.message })), 200);
    return () => clearTimeout(t);
  }, [suiteId, picked, think]);
  if (!can('build')) return <Empty title="Only engineers and owners can start evaluations">Ask a workspace owner to change your role if you need to.</Empty>;
  if (!suites || !models) return <PageLoading />;
  if (!ready.length) return <Empty art="empty-investigations" title="Build a test first" action={<Link to="/tests/new" className="btn btn-primary">Build a test</Link>}>Evaluations run on a finished test.</Empty>;
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const nebius = usable.filter((m) => m.remote);
  const refs = usable.filter((m) => m.provider === 'baseline');
  const needsConn = !models.connection.connected && picked.some((id) => { const m = usable.find((x) => x.id === id); return m && (m.provider === 'nebius' || m.model_id === 'text_only'); });
  const multi = new Set(nebius.map((m) => m.source)).size > 1;
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      const e = await api.post('/api/evaluations', { suite_id: suiteId, model_ids: picked, name, temperature: style === 'steady' ? 0 : 0.7, thinking: think === 'think' });
      toast.ok('Evaluation started.');
      nav(`/evaluations/${e.id}`);
    } catch (e) { setErr(e.message); setBusy(false); }
  };
  const suite = ready.find((s) => s.id === suiteId);
  return (
    <div className="content narrow" style={{ padding: 0 }}>
      <PageHead crumbs={[{ label: 'Evaluations', to: '/evaluations' }, { label: 'New' }]} title="Start an evaluation">
        Every model answers the same locked test, so results can be compared fairly. You can pause or stop at any time and finished answers are kept.
      </PageHead>
      <div className="stack-lg">
        <section className="card card-pad stack">
          <h3 className="serif">Test</h3>
          <div className="stack-sm">
            {ready.map((s) => <Pick key={s.id} on={suiteId === s.id} onClick={() => setSuiteId(s.id)} title={s.name} text={`${s.counts.valid} ${s.config?.kind === 'photos' ? 'confirmed photo' : 'checked'} ${s.counts.valid === 1 ? 'task' : 'tasks'} · ${s.rulebook_name}`} badge={s.locked ? <Badge tone="outline">Locked</Badge> : null} />)}
          </div>
          {suite && !suite.locked && <p className="small muted">This test will lock when the evaluation starts, so it stays the same for every model you measure on it.</p>}
        </section>
        <section className="card card-pad stack">
          <div className="spread"><h3 className="serif">Models</h3><span className="small muted">{picked.length} chosen</span></div>
          {nebius.length === 0 ? (
            <Alert action={can('models') && <Link to="/models" className="btn btn-sm btn-dark">Connect</Link>}>
              {models.connection.connected || usable.some((m) => m.remote) ? 'No vision models are ready yet. Check them on the Models page.' : 'Connect Nebius AI Factory or another model service to test real vision models. You can still run the reference models now.'}
            </Alert>
          ) : (
            <div className="grid grid-2" style={{ gap: 10 }}>
              {nebius.map((m) => <Pick key={m.id} on={picked.includes(m.id)} onClick={() => toggle(m.id)} title={m.name} text={multi ? m.source : undefined} disabled={m.status === 'failed'}
                badge={m.status === 'ready' ? <Badge tone="ok">Ready</Badge> : m.status === 'failed' ? <Badge tone="danger">Not working</Badge> : <Badge>Not checked</Badge>} />)}
            </div>
          )}
          <h4 style={{ marginTop: 8 }}>Reference models</h4>
          <div className="grid grid-2" style={{ gap: 10 }}>
            {refs.map((m) => <Pick key={m.id} on={picked.includes(m.id)} onClick={() => toggle(m.id)} title={m.name} text={m.detail} disabled={m.status === 'failed'} />)}
          </div>
        </section>
        <section className="card card-pad stack">
          <h3 className="serif">Settings</h3>
          <Field label="Name (optional)" htmlFor="ev-name"><input id="ev-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Shortlist for the north warehouse" /></Field>
          <div className="stack-sm">
            <span className="label">Before answering</span>
            <Seg label="Before answering" value={think} onChange={setThink} options={[{ value: 'think', label: 'Think it through (recommended)' }, { value: 'quick', label: 'Answer straight away' }]} />
            <span className="small muted">{think === 'think' ? 'Models that can reason work through each scene first. Slower and costs more, but closer to their best.' : 'Models reply at once. Faster and cheaper, useful for a quick first look.'}</span>
          </div>
          <div className="stack-sm">
            <span className="label">Answer style</span>
            <Seg label="Answer style" value={style} onChange={setStyle} options={[{ value: 'steady', label: 'Steady (recommended)' }, { value: 'varied', label: 'Varied' }]} />
            <span className="small muted">{style === 'steady' ? 'Models give their most likely answer every time, so a re-run gives the same result.' : 'Models answer with some variety, closer to how they behave in some live systems.'}</span>
          </div>
        </section>
        <section className="card card-pad stack">
          <div className="spread"><h3 className="serif">Before you start</h3></div>
          {est?.error ? <Alert tone="danger">{est.error}</Alert> : est ? (
            <dl className="kv">
              <dt>Answers to collect</dt><dd className="num">{est.answers.toLocaleString()}</dd>
              <dt>Estimated cost</dt><dd className="num">{money(est.estimate_usd)} <span className="muted small">of {money(est.remaining_usd)} left in your spending limit</span></dd>
              <dt>Estimated time</dt><dd>{est.calls ? `About ${Math.max(1, Math.round(est.minutes))} minutes` : 'Under a minute'}</dd>
            </dl>
          ) : <p className="small muted">Choose a test and at least one model.</p>}
          {est && !est.error && !est.within_budget && <Alert tone="warn">This is more than the spending limit allows. An owner can raise it in Settings.</Alert>}
          {needsConn && <Alert tone="warn">Some chosen models need a Nebius AI Factory connection.</Alert>}
          {err && <Alert tone="danger">{err}</Alert>}
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <Button variant="primary" size="lg" icon={PlayCircle} loading={busy} disabled={!picked.length || !suiteId || needsConn || (est && !est.error && !est.within_budget)} onClick={start}>Start evaluation</Button>
          </div>
        </section>
      </div>
    </div>
  );
}
