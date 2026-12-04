import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowRight, Check, Plus, Trophy, X } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import SceneView from '../components/SceneView.jsx';
import { Alert, Button, ErrorState, Metric, PageLoading, Progress, useToast } from '../components/ui.jsx';
import { COND, VIEW, answerText, pct } from '../format.js';

function Pad({ task, value, setValue, ids, setIds, cat }) {
  const tags = task.tags;
  const workers = tags.filter((t) => t.startsWith('W'));
  const q = task.question.toLowerCase();
  const pool = /which (emergency )?exit|exit .*(nearest|closest)/.test(q) ? tags.filter((t) => t.startsWith('E')) : workers;
  const toggle = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v].sort());
  const [rule, setRule] = useState(task.rules[0] || '');
  const [who, setWho] = useState('');
  switch (task.answer_type) {
    case 'boolean':
      return <div className="answer-pad">{[[true, 'Yes'], [false, 'No']].map(([v, l]) => <button key={l} type="button" className={`chip ${value === v ? 'on' : ''}`} onClick={() => setValue(v)}>{l}</button>)}</div>;
    case 'verdict_ids':
      return (
        <div className="stack">
          <div className="answer-pad">{[[true, 'Yes, it is broken'], [false, 'No']].map(([v, l]) => <button key={l} type="button" className={`chip ${value === v ? 'on' : ''}`} onClick={() => { setValue(v); if (!v) setIds([]); }}>{l}</button>)}</div>
          {value === true && <div className="stack-sm"><span className="label">Who is involved?</span><div className="answer-pad">{tags.map((t) => <button key={t} type="button" className={`chip chip-sm ${ids.includes(t) ? 'on' : ''}`} onClick={() => setIds(toggle(ids, t))}>{t}</button>)}</div></div>}
        </div>
      );
    case 'integer':
      return <div className="answer-pad">{Array.from({ length: 9 }, (_, i) => <button key={i} type="button" className={`chip ${value === i ? 'on' : ''}`} onClick={() => setValue(i)}>{i}</button>)}</div>;
    case 'number':
      return (
        <div className="row" style={{ maxWidth: 260 }}>
          <input className="input" type="number" min={0} step={0.1} inputMode="decimal" value={value ?? ''} onChange={(e) => setValue(e.target.value === '' ? null : Number(e.target.value))} aria-label="Distance in metres" autoFocus />
          <span>metres</span>
        </div>
      );
    case 'id':
      return <div className="answer-pad">{pool.map((t) => <button key={t} type="button" className={`chip ${value === t ? 'on' : ''}`} onClick={() => setValue(t)}>{t}</button>)}</div>;
    case 'id_set':
      return (
        <div className="answer-pad">
          <button type="button" className={`chip ${Array.isArray(value) && value.length === 0 ? 'on' : ''}`} onClick={() => setValue([])}>Nobody</button>
          {workers.map((t) => <button key={t} type="button" className={`chip ${Array.isArray(value) && value.includes(t) ? 'on' : ''}`} onClick={() => setValue(toggle(Array.isArray(value) ? value : [], t))}>{t}</button>)}
        </div>
      );
    case 'rule_code':
      return <div className="answer-pad">{task.rules.map((r) => <button key={r} type="button" className={`chip ${value === r ? 'on' : ''}`} onClick={() => setValue(r)}>{cat.rules[r]?.name || r}</button>)}</div>;
    case 'violation_set': {
      const list = Array.isArray(value) ? value : [];
      return (
        <div className="stack">
          <div className="row-sm">
            <select className="select" style={{ width: 'auto' }} value={rule} onChange={(e) => setRule(e.target.value)} aria-label="Rule">{task.rules.map((r) => <option key={r} value={r}>{cat.rules[r]?.name}</option>)}</select>
            <select className="select" style={{ width: 'auto' }} value={who} onChange={(e) => setWho(e.target.value)} aria-label="Who or what"><option value="">Who or what</option>{tags.map((t) => <option key={t} value={t}>{t}</option>)}</select>
            <Button size="sm" icon={Plus} disabled={!rule || !who} onClick={() => { if (!list.some((p) => p[0] === rule && p[1] === who)) setValue([...list, [rule, who]]); setWho(''); }}>Add</Button>
          </div>
          <div className="stack-sm">
            {list.length === 0 ? <span className="small muted">No violations added. Leave it empty if the scene is safe.</span> : list.map((p, i) => (
              <div key={i} className="spread inset" style={{ padding: '8px 14px' }}><span className="small">{cat.rules[p[0]]?.name}: {p[1]}</span><Button size="sm" variant="ghost" icon={X} aria-label="Remove" onClick={() => setValue(list.filter((_, k) => k !== i))} /></div>
            ))}
          </div>
          {value == null && <Button size="sm" onClick={() => setValue([])}>The scene is safe</Button>}
        </div>
      );
    }
    default: return null;
  }
}

export default function Inspector() {
  const { id } = useParams();
  const cat = useCatalog();
  const toast = useToast();
  const { data, error, reload, setData } = useApi(`/api/inspector/${id}`);
  const [value, setValue] = useState(null);
  const [ids, setIds] = useState([]);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const t0 = useRef(Date.now());
  const taskId = data?.task?.id;
  useEffect(() => { setValue(null); setIds([]); setResult(null); t0.current = Date.now(); }, [taskId]);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data || !cat) return <PageLoading />;
  const submit = async () => {
    setBusy(true);
    try {
      const r = await api.post(`/api/inspector/${id}/answer`, { task_id: taskId, answer: value, ids, latency_ms: Date.now() - t0.current });
      setResult(r);
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  const finish = async () => { setBusy(true); try { setData(await api.post(`/api/inspector/${id}/finish`)); } catch (e) { toast.error(e); } finally { setBusy(false); } };
  const ready = value !== null && value !== undefined && !(typeof value === 'number' && Number.isNaN(value));
  if (data.status !== 'running') {
    const m = data.summary;
    return (
      <div className="content narrow" style={{ padding: 0 }}>
        <PageHead crumbs={[{ label: 'Evaluations', to: '/evaluations' }, { label: data.name }]} title="Inspector test finished" />
        {m ? (
          <div className="stack-lg">
            <div className="verdict ready" data-reveal><span className="v-icon"><Trophy size={28} /></span><div><h2>You got {pct(m.acc)} right</h2><p className="small" style={{ marginTop: 6 }}>{m.correct} of {m.n} tasks. Your result is now the human bar for this test.</p></div></div>
            <div className="grid grid-3" data-reveal-stagger>
              <Metric label="Hazards caught" value={pct(m.recall)} />
              <Metric label="False alarms on safe situations" value={pct(m.false_alarm_rate)} />
              <Metric label="Typical time per task" value={m.latency_p50 ? `${Math.round(m.latency_p50 / 1000)} s` : '–'} />
            </div>
            <p className="text-2">Open any evaluation on the same test to see the models side by side with your result.</p>
            <div className="row"><Link to="/evaluations" className="btn btn-primary">Go to evaluations</Link><Link to="/tests" className="btn">Back to tests</Link></div>
          </div>
        ) : <Alert>This inspector test was stopped before any answers were given.</Alert>}
      </div>
    );
  }
  const task = data.task;
  return (
    <>
      <PageHead crumbs={[{ label: 'Evaluations', to: '/evaluations' }, { label: data.name }]} title="Inspector test"
        actions={<Button variant="ghost" loading={busy && !task} onClick={finish}>Finish early</Button>}>
        Answer as you would on a site walk. You will see the right answer after each one.
      </PageHead>
      <div className="stack" style={{ marginBottom: 20 }}>
        <div className="spread small"><span>Task {Math.min(data.done + 1, data.total)} of {data.total}</span><span className="muted">{VIEW[task.view]} · {COND[task.condition]}</span></div>
        <Progress value={data.done / data.total} tone="yellow" label="Progress" />
      </div>
      <div className="split-wide" key={task.id}>
        <SceneView src={task.image} frame={result?.frame} tags={result?.tags} evidence={result?.evidence} showToggle={!!result} defaultOn alt="Task image" />
        <div className="stack-lg">
          <section className="card card-pad stack">
            <span className="eyebrow">{cat.categories[task.category]?.name}</span>
            <p style={{ fontSize: 17 }}>{task.question}</p>
            {Object.keys(task.rule_text || {}).length > 0 && task.category !== 'rule' && (
              <details><summary className="small" style={{ cursor: 'pointer' }}>Site rules for this task</summary>
                <ul className="small text-2" style={{ paddingLeft: 18, marginTop: 8 }}>{Object.entries(task.rule_text).map(([k, v]) => <li key={k}>{v}</li>)}</ul></details>
            )}
          </section>
          {!result ? (
            <section className="card card-pad stack">
              <span className="label">Your answer</span>
              <Pad task={task} value={value} setValue={setValue} ids={ids} setIds={setIds} cat={cat} />
              <div><Button variant="primary" icon={Check} loading={busy} disabled={!ready} onClick={submit}>Submit answer</Button></div>
            </section>
          ) : (
            <section className={`feedback ${result.correct ? 'right' : 'wrong'}`}>
              <span className="round-icon ink">{result.correct ? <Check size={18} /> : <X size={18} />}</span>
              <div className="stack-sm grow">
                <strong>{result.correct ? 'Right' : 'Not quite'}</strong>
                <span className="small">The answer is <strong>{answerText(task.answer_type, result.expected, cat.rules)}</strong>.{!result.correct && result.failure && ` ${cat.failures[result.failure]?.description || ''}`}</span>
                <span className="small muted">The evidence is now drawn on the image.</span>
                <div style={{ marginTop: 6 }}>{result.finished
                  ? <Button variant="dark" iconRight={ArrowRight} onClick={reload}>See your result</Button>
                  : <Button variant="dark" iconRight={ArrowRight} onClick={reload}>Next task</Button>}</div>
              </div>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
