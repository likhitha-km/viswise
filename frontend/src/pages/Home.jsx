import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, BookOpen, Boxes, ClipboardCheck, Cpu, FileText, PlayCircle } from 'lucide-react';
import { useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { HBars } from '../components/Charts.jsx';
import { ChapterHead, RevealHeading } from '../components/motion.jsx';
import { Badge, ErrorState, PageLoading, Progress } from '../components/ui.jsx';
import { EVAL_STATUS, SUITE_STATUS, VERDICT, pct, statusTone, when } from '../format.js';
import { useActiveChapter, useCountUp, useInView } from '../hooks/motion.js';

function Stat({ value, label, start }) {
  const v = useCountUp(value, start);
  return <div><div className="big">{v}</div><div className="lbl">{label}</div></div>;
}

const CHAPTERS = [['today', '01', 'Today'], ['work', '02', 'Workload'], ['verdicts', '03', 'Verdicts']];

export default function Home() {
  const { me, can } = useAuth();
  const { data, error, reload } = useApi('/api/overview', { poll: (d) => (d.counts.running ? 3000 : 0) });
  const bandRef = useRef(null);
  const bandIn = useInView(bandRef, { rootMargin: '0px 0px -20% 0px' });
  const active = useActiveChapter(CHAPTERS.map((c) => c[0]));
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <PageLoading />;
  const c = data.counts;
  const first = me.user.name.split(' ')[0];
  const hour = new Date().getHours();
  const greet = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const steps = [
    { done: data.connection.connected, title: 'Connect Nebius AI Factory', text: 'Add your key once to test real vision models.', to: '/models', perm: 'models' },
    { done: c.rulebooks > 0, title: 'Set your site rules', text: 'Tune distances, severities and the targets a model must meet.', to: '/rulebooks', perm: 'build' },
    { done: c.suites > 0, title: 'Build a test', text: 'Fresh scenes with answers proven from the layout.', to: '/tests/new', perm: 'build' },
    { done: c.evaluations > 0, title: 'Run an evaluation', text: 'Compare models side by side on the same test.', to: '/evaluations/new', perm: 'build' },
    { done: c.reports > 0, title: 'Share a readiness report', text: 'A plain verdict your safety board can read.', to: '/reports', perm: 'share' },
  ];
  const nextIdx = steps.findIndex((s) => !s.done && can(s.perm));
  return (
    <div className="stack-lg">
      <nav className="chapter-rail" aria-label="Sections">
        {CHAPTERS.map(([id, n, label]) => (
          <a key={id} href={`#${id}`} aria-current={active === id ? 'true' : undefined}
            onClick={(e) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }}>
            <span className="tick" /><span>{n}</span><span className="lbl">{label}</span>
          </a>
        ))}
      </nav>

      <section id="today" style={{ textAlign: 'center', padding: '40px 0 24px' }}>
        <span className="pill-kicker" data-reveal="fade">{greet}, {first}</span>
        <RevealHeading as="h1" delay={120} underlineEm style={{ fontSize: 'clamp(40px, 5.2vw, 64px)', lineHeight: 1.02, maxWidth: '18ch', margin: '0 auto' }}
          parts={[{ text: 'Is your next vision model ' }, { text: 'ready for the floor?', em: true }]} />
        <p className="lead" data-reveal style={{ '--d': '420ms', maxWidth: '60ch', margin: '20px auto 0' }}>
          Build a test from your own site rules, run the models you are considering and get a verdict you can stand behind.
        </p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 28, '--d': '560ms' }} data-reveal>
          {can('build') ? (<>
            <Link to="/tests/new" className="btn btn-primary btn-lg">Build a test<ArrowRight size={17} className="arrow" /></Link>
            <Link to="/evaluations/new" className="btn btn-lg">Start an evaluation</Link>
          </>) : can('review') ? (<>
            <Link to="/tests" className="btn btn-primary btn-lg">Review tasks<ArrowRight size={17} className="arrow" /></Link>
            <Link to="/reports" className="btn btn-lg">Read reports</Link>
          </>) : (
            <Link to="/reports" className="btn btn-primary btn-lg">Read the latest reports<ArrowRight size={17} className="arrow" /></Link>
          )}
        </div>
      </section>

      {nextIdx >= 0 && (
        <section className="card card-pad" data-reveal>
          <div className="spread" style={{ marginBottom: 12 }}>
            <h3 className="serif">Getting set up</h3>
            <span className="small muted">{steps.filter((s) => s.done).length} of {steps.length} done</span>
          </div>
          <div className="steps grid grid-2" style={{ gap: 4 }}>
            {steps.map((s, i) => (
              <Link key={s.title} to={s.to} className={`step ${s.done ? 'done' : i === nextIdx ? 'next' : ''}`}>
                <span className="n">{s.done ? '✓' : i + 1}</span>
                <span><strong>{s.title}</strong><br /><span className="small muted">{s.text}</span></span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section id="work" style={{ paddingTop: 32 }}>
        <ChapterHead num="02" kicker="Workload" title="Where your testing stands" lede="Tests, runs and reports across the workspace, updated as work finishes." />
        <div className="stats-band" ref={bandRef} data-reveal>
          <Stat value={c.suites} label="Tests built" start={bandIn} />
          <Stat value={c.evaluations} label="Evaluations run" start={bandIn} />
          <Stat value={c.models} label="Vision models connected" start={bandIn} />
          <Stat value={c.reports} label="Readiness reports" start={bandIn} />
        </div>
        <div className="grid grid-2" style={{ marginTop: 24 }}>
          <section className="card">
            <header className="card-head"><h3><span className="card-icon"><Boxes size={16} /></span>Recent tests</h3><Link to="/tests" className="btn btn-ghost btn-sm">All tests</Link></header>
            <div className="list" style={{ padding: 8 }} data-reveal-stagger>
              {data.suites.length === 0 && <p className="small muted" style={{ padding: 16 }}>No tests yet.</p>}
              {data.suites.map((s) => (
                <Link key={s.id} to={`/tests/${s.id}`} className="list-item">
                  <span className="grow"><strong>{s.name}</strong><br /><span className="small muted">{s.status === 'ready' ? `${s.valid} checked tasks` : s.status === 'failed' ? 'Stopped' : `${Math.round(s.progress * 100)}% built`} · {when(s.created_at)}</span>
                    {['queued', 'generating', 'checking'].includes(s.status) && <div style={{ marginTop: 8 }}><Progress value={s.progress} label="Build progress" /></div>}
                  </span>
                  <Badge tone={statusTone(s.status)}>{SUITE_STATUS[s.status]}</Badge>
                </Link>
              ))}
            </div>
          </section>
          <section className="card">
            <header className="card-head"><h3><span className="card-icon"><ClipboardCheck size={16} /></span>Recent evaluations</h3><Link to="/evaluations" className="btn btn-ghost btn-sm">All evaluations</Link></header>
            <div className="list" style={{ padding: 8 }} data-reveal-stagger>
              {data.evaluations.length === 0 && <p className="small muted" style={{ padding: 16 }}>No evaluations yet.</p>}
              {data.evaluations.map((e) => (
                <Link key={e.id} to={e.kind === 'inspector' ? `/inspector/${e.id}` : `/evaluations/${e.id}`} className="list-item">
                  <span className="grow"><strong>{e.name}</strong><br /><span className="small muted">{e.done} of {e.total} answers · {when(e.created_at)}</span>
                    {['running', 'queued', 'paused'].includes(e.status) && <div style={{ marginTop: 8 }}><Progress value={e.total ? e.done / e.total : 0} label="Run progress" /></div>}
                  </span>
                  <Badge tone={statusTone(e.status)}>{EVAL_STATUS[e.status]}</Badge>
                </Link>
              ))}
            </div>
          </section>
        </div>
      </section>

      <section id="verdicts" style={{ paddingTop: 32 }}>
        <ChapterHead num="03" kicker="Verdicts" title="Latest word on each model" lede="The most recent readiness verdict for every model you have tested." />
        {data.verdicts.length === 0 ? (
          <div className="card card-pad stack" data-reveal>
            <div className="row"><span className="round-icon"><Cpu size={18} /></span><div className="grow"><h3 className="serif">No model verdicts yet</h3>
              <p className="small muted">{data.connection.connected ? 'Run an evaluation with a vision model to see its verdict here.' : 'Connect Nebius AI Factory, then run an evaluation to see verdicts for real models. The demo already includes a reference run you can open.'}</p></div>
              {can('models') && !data.connection.connected && <Link to="/models" className="btn btn-dark">Connect models</Link>}
              {data.evaluations[0] && <Link to={`/evaluations/${data.evaluations.find((e) => e.kind !== 'inspector')?.id || data.evaluations[0].id}`} className="btn"><PlayCircle size={16} />Open the latest run</Link>}
            </div>
          </div>
        ) : (
          <div className="grid grid-3" data-reveal-stagger>
            {data.verdicts.map((v) => (
              <Link key={v.model} to={`/evaluations/${v.evaluation_id}`} className={`card card-pad card-accent ${v.verdict === 'ready' ? 'ok' : v.verdict === 'not_ready' ? 'danger' : 'warn'}`}>
                <span className={`vbadge ${v.verdict}`}>{VERDICT[v.verdict]}</span>
                <h3 className="serif" style={{ marginTop: 12 }}>{v.model}</h3>
                <p className="small muted" style={{ marginTop: 6 }}>{pct(v.acc)} correct · {pct(v.recall)} of hazards caught</p>
                <p className="tiny muted" style={{ marginTop: 10 }}>{v.evaluation}</p>
              </Link>
            ))}
          </div>
        )}
        {data.verdicts.length > 1 && (
          <section className="card card-pad stack" style={{ marginTop: 24 }}>
            <div className="spread"><h3 className="serif">Models side by side</h3><span className="small muted">From each model's latest evaluation</span></div>
            <HBars data={data.verdicts.map((v) => ({ label: v.model, acc: v.acc, recall: v.recall }))}
              series={[{ key: 'acc', name: 'Right answers' }, { key: 'recall', name: 'Hazards caught' }]} labelWidth={190} />
          </section>
        )}
        <div className="grid grid-4" style={{ marginTop: 24 }} data-reveal-stagger>
          {[[BookOpen, 'Rulebooks', '/rulebooks', `${c.rulebooks} active`], [Boxes, 'Tests', '/tests', `${c.suites} built`], [Cpu, 'Models', '/models', data.connection.connected ? 'Connected' : 'Not connected'], [FileText, 'Reports', '/reports', `${c.reports} saved`]].map(([I, t, to, sub]) => (
            <Link key={t} to={to} className="card card-pad-sm row" style={{ flexWrap: 'nowrap' }}>
              <span className="round-icon"><I size={18} /></span><span className="grow"><strong>{t}</strong><br /><span className="small muted">{sub}</span></span><ArrowRight size={16} />
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
