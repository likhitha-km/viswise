import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, Hammer } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Alert, Button, Empty, Field, PageLoading, Switch, useToast } from '../components/ui.jsx';
import { BAND, COND } from '../format.js';

const STEPS = ['Rulebook', 'Scenes', 'Questions', 'Twins', 'Review'];
const BAND_COL = { easy: 'var(--surface-3)', medium: 'var(--yellow)', hard: 'var(--solid)', expert: 'var(--danger)' };

function Toggle({ on, onClick, title, text }) {
  return (
    <button type="button" className={`option-card ${on ? 'on' : ''}`} onClick={onClick} aria-pressed={on}>
      <span className="tick">{on && <Check size={13} strokeWidth={3} />}</span>
      <span><strong>{title}</strong>{text && <><br /><span className="small muted">{text}</span></>}</span>
    </button>
  );
}

export default function SuiteNew() {
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const { data: rulebooks } = useApi('/api/rulebooks');
  const [step, setStep] = useState(0);
  const [cfg, setCfg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  useEffect(() => {
    if (!cat || !rulebooks || cfg) return;
    const pre = rulebooks.find((r) => r.id === params.get('rulebook')) || rulebooks[0];
    const d = cat.default_suite;
    setCfg({ ...structuredClone(d), rulebook_id: pre?.id, environments: pre ? (cat.templates[pre.template]?.environments || ['warehouse']) : ['warehouse'], name: '', seed: '' });
    if (pre && params.get('rulebook')) setStep(1);
  }, [cat, rulebooks]); // eslint-disable-line react-hooks/exhaustive-deps
  const rb = useMemo(() => rulebooks?.find((r) => r.id === cfg?.rulebook_id), [rulebooks, cfg]);
  if (!can('build')) return <Empty title="Only engineers and owners can build tests">Ask a workspace owner to change your role if you need to.</Empty>;
  if (!cat || !rulebooks || !cfg) return <PageLoading />;
  if (rulebooks.length === 0) return <Empty title="Create a rulebook first" action={<Link to="/rulebooks?new=1" className="btn btn-primary">New rulebook</Link>}>Tests are built from your site rules.</Empty>;
  const set = (k, v) => setCfg((c) => ({ ...c, [k]: v }));
  const flip = (k, v) => setCfg((c) => ({ ...c, [k]: c[k].includes(v) ? c[k].filter((x) => x !== v) : [...c[k], v] }));
  const mixTotal = Object.values(cfg.difficulty_mix).reduce((a, b) => a + b, 0) || 1;
  const estTasks = Math.round(cfg.scenes * cfg.questions_per_scene * (1 + (cfg.twins.length ? cfg.twin_rate * 0.75 : 0)) * 0.95);
  const problems = [
    !cfg.rulebook_id && 'Choose a rulebook.',
    cfg.environments.length === 0 && 'Choose at least one site.',
    cfg.views.length === 0 && 'Choose at least one view.',
    cfg.categories.length === 0 && 'Choose at least one question type.',
    cfg.conditions.length === 0 && 'Choose at least one camera condition.',
  ].filter(Boolean);
  const build = async () => {
    setBusy(true); setErr(null);
    try {
      const body = { ...cfg, name: cfg.name.trim() || `${rb.name} test`, seed: cfg.seed === '' ? undefined : Number(cfg.seed) };
      const s = await api.post('/api/suites', body);
      toast.ok('Building your test. This usually takes about a minute.');
      nav(`/tests/${s.id}`);
    } catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <div className="content narrow" style={{ padding: 0 }}>
      <PageHead crumbs={[{ label: 'Tests', to: '/tests' }, { label: 'New test' }]} title="Build a test">
        Choose the rules, the kinds of scenes and the questions. Viswise draws the scenes, proves each answer from the layout and checks every task.
      </PageHead>
      <nav className="wizard-steps" aria-label="Steps">
        {STEPS.map((s, i) => (
          <button key={s} type="button" className={`${i === step ? 'on' : ''} ${i < step ? 'done' : ''}`} onClick={() => setStep(i)} aria-current={i === step ? 'step' : undefined}>
            <span className="n">{i < step ? <Check size={13} strokeWidth={3} /> : i + 1}</span>{s}
          </button>
        ))}
      </nav>
      <div className="card card-pad stack-lg" key={step} data-reveal>
        {step === 0 && (
          <div className="stack">
            <h2>Which rules should the test judge?</h2>
            <div className="stack-sm">
              {rulebooks.map((r) => (
                <Toggle key={r.id} on={cfg.rulebook_id === r.id} onClick={() => setCfg((c) => ({ ...c, rulebook_id: r.id, environments: cat.templates[r.template]?.environments || c.environments }))}
                  title={r.name} text={`${r.enabled} rules on${r.critical ? `, ${r.critical} critical` : ''} · version ${r.version}`} />
              ))}
            </div>
            <Link to="/rulebooks?new=1" className="small">Make a new rulebook</Link>
          </div>
        )}
        {step === 1 && (
          <div className="stack-lg">
            <h2>What should the scenes look like?</h2>
            <Field label={`Number of scenes: ${cfg.scenes}`} hint="More scenes give tighter results. 24 to 60 is a good start.">
              <input type="range" min={4} max={cat.limits.max_scenes} step={2} value={cfg.scenes} onChange={(e) => set('scenes', Number(e.target.value))} aria-label="Number of scenes" />
            </Field>
            <Field label={`Questions per scene: ${cfg.questions_per_scene}`}>
              <input type="range" min={1} max={6} value={cfg.questions_per_scene} onChange={(e) => set('questions_per_scene', Number(e.target.value))} aria-label="Questions per scene" />
            </Field>
            <div className="stack-sm"><span className="label">Sites</span>
              <div className="grid grid-3" style={{ gap: 10 }}>{Object.values(cat.environments).map((e) => <Toggle key={e.key} on={cfg.environments.includes(e.key)} onClick={() => flip('environments', e.key)} title={e.name} />)}</div>
            </div>
            <div className="stack-sm"><span className="label">How scenes are shown</span>
              <div className="grid grid-2" style={{ gap: 10 }}>{Object.values(cat.views).map((v) => <Toggle key={v.key} on={cfg.views.includes(v.key)} onClick={() => flip('views', v.key)} title={v.name} text={v.description} />)}</div>
            </div>
            <div className="stack-sm"><span className="label">Camera conditions</span>
              <div className="chips">{Object.keys(cat.conditions).map((k) => <button key={k} type="button" className={`chip ${cfg.conditions.includes(k) ? 'on' : ''}`} onClick={() => flip('conditions', k)} aria-pressed={cfg.conditions.includes(k)}>{COND[k]}</button>)}</div>
              <span className="hint small muted">Harder conditions are used more in harder scenes.</span>
            </div>
          </div>
        )}
        {step === 2 && (
          <div className="stack-lg">
            <h2>What should models be asked?</h2>
            <div className="stack-sm">
              <span className="label">Question types</span>
              <div className="grid grid-2" style={{ gap: 10 }}>
                {Object.values(cat.categories).map((c) => <Toggle key={c.key} on={cfg.categories.includes(c.key)} onClick={() => flip('categories', c.key)} title={c.name} text={c.description} />)}
              </div>
            </div>
            <div className="stack-sm">
              <span className="label">Difficulty mix</span>
              <div className="mix-bar" aria-hidden="true">{cat.bands.map((b) => <span key={b} style={{ width: `${(cfg.difficulty_mix[b] / mixTotal) * 100}%`, background: BAND_COL[b] }} />)}</div>
              <div className="grid grid-4" style={{ gap: 14, marginTop: 6 }}>
                {cat.bands.map((b) => (
                  <Field key={b} label={`${BAND[b]}: ${Math.round((cfg.difficulty_mix[b] / mixTotal) * 100)}%`}>
                    <input type="range" min={0} max={100} value={cfg.difficulty_mix[b]} onChange={(e) => set('difficulty_mix', { ...cfg.difficulty_mix, [b]: Number(e.target.value) })} aria-label={`${BAND[b]} share`} />
                  </Field>
                ))}
              </div>
              <span className="small muted">Harder scenes have more people, closer calls, more clutter and tougher lighting.</span>
            </div>
          </div>
        )}
        {step === 3 && (
          <div className="stack-lg">
            <h2>Add twin scenes</h2>
            <p className="text-2">A twin is a copy of a task with one controlled change. Twins show whether a model really understands the scene or got lucky.</p>
            <div className="stack-sm">
              {Object.values(cat.twin_kinds).map((t) => (
                <div key={t.key} className="option-card" style={{ cursor: 'default', alignItems: 'center' }}>
                  <Switch checked={cfg.twins.includes(t.key)} onChange={() => flip('twins', t.key)} label={t.name} />
                  <span><strong>{t.name}</strong><br /><span className="small muted">{t.description}</span></span>
                </div>
              ))}
            </div>
            <Field label={`How often to add a twin: ${Math.round(cfg.twin_rate * 100)}% of tasks`}>
              <input type="range" min={0} max={0.8} step={0.05} value={cfg.twin_rate} onChange={(e) => set('twin_rate', Number(e.target.value))} disabled={!cfg.twins.length} aria-label="Twin share" />
            </Field>
          </div>
        )}
        {step === 4 && (
          <div className="stack-lg">
            <h2>Ready to build</h2>
            <Field label="Test name" htmlFor="s-name"><input id="s-name" className="input" value={cfg.name} onChange={(e) => set('name', e.target.value)} placeholder={`${rb?.name || 'Site'} test`} /></Field>
            <dl className="kv">
              <dt>Rulebook</dt><dd>{rb?.name} (version {rb?.version})</dd>
              <dt>Scenes</dt><dd>{cfg.scenes} across {cfg.environments.map((e) => cat.environments[e].name).join(', ')}</dd>
              <dt>Views</dt><dd>{cfg.views.map((v) => cat.views[v].name).join(' and ')}</dd>
              <dt>Question types</dt><dd>{cfg.categories.length} of {Object.keys(cat.categories).length}</dd>
              <dt>Twins</dt><dd>{cfg.twins.length ? cfg.twins.map((t) => cat.twin_kinds[t].name).join(', ') : 'None'}</dd>
              <dt>About</dt><dd>{estTasks} tasks before checks</dd>
            </dl>
            <Field label="Repeat code (optional)" htmlFor="s-seed" hint="Enter the same code with the same settings to rebuild an identical test. Leave empty for brand new scenes.">
              <input id="s-seed" className="input" inputMode="numeric" value={cfg.seed} onChange={(e) => set('seed', e.target.value.replace(/\D/g, '').slice(0, 9))} placeholder="Leave empty" />
            </Field>
            {problems.length > 0 && <Alert tone="warn" title="A few things to fix">{problems.join(' ')}</Alert>}
            {err && <Alert tone="danger">{err}</Alert>}
          </div>
        )}
        <div className="spread">
          <Button icon={ArrowLeft} onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>Back</Button>
          {step < STEPS.length - 1
            ? <Button variant="dark" iconRight={ArrowRight} onClick={() => setStep((s) => s + 1)}>Next</Button>
            : <Button variant="primary" icon={Hammer} loading={busy} disabled={problems.length > 0} onClick={build}>Build test</Button>}
        </div>
      </div>
    </div>
  );
}
