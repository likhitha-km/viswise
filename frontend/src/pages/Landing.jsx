import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, BadgeCheck, BookOpen, Boxes, Building2, Check, ClipboardCheck, Eye, FileCheck2, Footprints, Forklift, Gauge, HardHat, Layers, Minus, Repeat, Scale, ShieldCheck, Shuffle, SunDim, Users, Warehouse } from 'lucide-react';
import { useAuth } from '../auth.jsx';
import Logo from '../components/Logo.jsx';
import { CursorTrail, FitWordmark, RevealHeading } from '../components/motion.jsx';
import ThemeToggle from '../components/ThemeToggle.jsx';
import SceneView from '../components/SceneView.jsx';
import { useToast } from '../components/ui.jsx';
import '../styles/app.css';

function useScenes() {
  const [m, setM] = useState(null);
  useEffect(() => { fetch('/img/scenes/manifest.json').then((r) => r.json()).then(setM).catch(() => setM({})); }, []);
  return m;
}

const STEPS = [
  { icon: BookOpen, title: 'Write down your rules', text: 'Start from a warehouse, dock or production template. Set how close a forklift may come, how wide an exit must stay and what counts as critical.', img: 'plan' },
  { icon: Boxes, title: 'Build a fresh test', text: 'Viswise draws hundreds of realistic overhead scenes and asks questions with answers proven from the layout. Every task passes ten checks before it counts.', img: 'dock' },
  { icon: Gauge, title: 'Run the models you are considering', text: 'Connect Nebius AI Factory once. Run several vision models side by side, with reference guessers and your own inspectors for comparison.', img: 'night' },
  { icon: FileCheck2, title: 'Get a verdict you can share', text: 'Each model is judged against your own targets: ready, ready with a person checking alerts, or not ready. The report explains every miss.', img: 'rule' },
];

const CATCHES = [
  { icon: HardHat, title: 'Missed hazards', text: 'A worker inside the forklift zone, a blocked exit or a spill the model says is not there.' },
  { icon: Footprints, title: 'Walking through walls', text: 'Picking the exit that looks closest in a straight line when the real walk around the racks is longer.' },
  { icon: SunDim, title: 'Breaking under bad light', text: 'The same scene in glare, low light, haze, a dirty lens or blocky video. A trustworthy model gives the same answer.' },
  { icon: Shuffle, title: 'Missing the moment that matters', text: 'One worker moved just across your distance limit. The answer must change, and many models do not notice.' },
  { icon: Eye, title: 'Answering without looking', text: 'Questions a language model can answer from the wording alone are removed, so scores reflect real sight.' },
  { icon: Users, title: 'Pointing at the wrong person', text: 'Right verdict, wrong worker. Viswise checks who, not only whether.' },
];

const TRUST = [
  { icon: Scale, title: 'Answers proven, not guessed', text: 'Every reference answer is calculated from the scene layout, then calculated again before the task is accepted.' },
  { icon: ShieldCheck, title: 'We test our own checker', text: 'Before any results are shown, deliberately broken tasks are slipped in. The quality gate has to catch every one.' },
  { icon: Repeat, title: 'Fresh scenes every time', text: 'A model cannot have memorised a test that did not exist yesterday. Re-run the same recipe with new scenes whenever you like.' },
  { icon: BadgeCheck, title: 'Honest numbers', text: 'Results come with ranges that show how sure we can be, and head-to-head comparisons say when a gap is just chance.' },
  { icon: Users, title: 'People in the loop', text: 'Reviewers can confirm or flag any task, and your inspectors can take the same test to set a human bar.' },
  { icon: Layers, title: 'Camera and plan views', text: 'Each scene can be shown from a ceiling camera, an angled wall camera or as a drafted safety plan, so you see if a model understands the site or just the picture.' },
];

const COMPARE = [
  ['Judged against your own site rules', true, false, false, 'partly'],
  ['Every answer provable from the scene', true, 'partly', false, false],
  ['New scenes for every test', true, false, false, true],
  ['Clear verdict against your targets', true, false, false, false],
  ['Compared with your own inspectors', true, false, false, true],
  ['Ready in an afternoon', true, true, true, false],
];

function Cell({ v }) {
  if (v === true) return <Check size={18} strokeWidth={2.6} aria-label="Yes" />;
  if (v === false) return <Minus size={18} aria-label="No" style={{ opacity: 0.45 }} />;
  return <span className="small muted">{v}</span>;
}

export default function Landing() {
  const scenes = useScenes();
  const { me, demo, liveDemo } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const tryDemo = async () => {
    setBusy(true);
    try { await demo('owner'); nav('/'); } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  const hero = scenes?.hero;
  return (
    <div className="landing">
      <CursorTrail />
      <header className="l-nav">
        <Logo to="/welcome" height={40} />
        <nav className="links" aria-label="Sections">
          <a href="#how">How it works</a>
          <a href="#catches">What it catches</a>
          <a href="#trust">Why trust it</a>
          <a href="#plans">Plans</a>
        </nav>
        <div className="acts row-sm">
          <ThemeToggle />
          {me ? <Link to="/" className="btn btn-dark">Open Viswise</Link> : (<>
            <Link to="/signin" className="btn btn-ghost">Sign in</Link>
            <Link to="/signup" className="btn btn-dark">Create a workspace</Link>
          </>)}
        </div>
      </header>

      <section className="l-hero">
        <div>
          <span className="pill-kicker" data-reveal="fade"><ShieldCheck size={15} />Acceptance testing for safety cameras</span>
          <RevealHeading as="h1" delay={100} underlineEm parts={[{ text: 'Know if a vision model can be ' }, { text: 'trusted on your floor.', em: true }]} />
          <p className="lead" data-reveal style={{ '--d': '380ms' }}>
            Viswise turns your site safety rules into a fresh, fully checked exam of realistic camera scenes, runs the models you are considering, and tells you plainly which ones are ready to watch your people.
          </p>
          <div className="row" style={{ marginTop: 30, '--d': '500ms' }} data-reveal>
            <button type="button" className="btn btn-primary btn-lg" onClick={tryDemo} disabled={busy}>Explore the demo workspace<ArrowRight size={17} className="arrow" /></button>
            <a href="#how" className="btn btn-lg">See how it works</a>
          </div>
          <p className="small muted" style={{ marginTop: 16, '--d': '620ms' }} data-reveal="fade">{liveDemo ? 'No setup needed. The demo is connected to Nebius AI Factory, so you can run real vision models on a test right away.' : 'No setup needed for the demo. Bring your own Nebius AI Factory key when you are ready to test real models.'}</p>
        </div>
        <div className="l-hero-art" data-reveal="fade" style={{ '--d': '200ms' }}>
          <div className="frame">
            {hero ? <SceneView src={hero.src} frame={hero.frame} tags={hero.tags} evidence={hero.evidence} defaultOn showToggle={false} zoom={false} alt="Overhead warehouse camera with the walking route to the nearest exit drawn on it" />
              : <div className="skeleton" style={{ width: '100%', height: '100%' }} />}
          </div>
          <div className="satellite">
            <span className="round-icon ink"><Footprints size={18} /></span>
            <div className="small"><strong>Nearest exit on foot</strong><br />The straight-line guess is a trap. The walk around the racks decides.</div>
          </div>
          <div className="satellite two">
            <span className="round-icon"><BadgeCheck size={18} /></span>
            <div className="small"><strong>Ten checks passed</strong><br />before this task counts</div>
          </div>
        </div>
      </section>

      <div className="strip" data-reveal="fade">
        <div className="l-wrap items" data-reveal-stagger>
          {[[Warehouse, 'Warehouses'], [Forklift, 'Loading docks'], [Building2, 'Production floors'], [ClipboardCheck, 'Safety and EHS teams'], [Gauge, 'Vision AI buyers and builders']].map(([I, t]) => (
            <span className="item" key={t}><span className="ico"><I size={17} /></span>{t}</span>
          ))}
        </div>
      </div>

      <section className="l-section l-wrap" id="how">
        <div className="kicker">How it works</div>
        <RevealHeading as="h2" text="From your rulebook to a verdict in four steps" />
        <p className="lede" data-reveal>Public scores tell you how a model does on someone else’s photos. Viswise tells you how it does on your rules, your layouts and your worst lighting.</p>
        <div className="grid grid-4" style={{ marginTop: 40 }} data-reveal-stagger>
          {STEPS.map((s, i) => (
            <article className="pillar" key={s.title}>
              <div className="art">{scenes?.[s.img] && <img src={scenes[s.img].src} alt="" loading="lazy" />}</div>
              <div className="spread"><span className="no">0{i + 1}</span><span className="round-icon"><s.icon size={18} /></span></div>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="l-section l-wrap" id="catches">
        <div className="kicker">What it catches</div>
        <RevealHeading as="h2" text="The mistakes that matter on a real site" />
        <p className="lede" data-reveal>A model that is right most of the time can still miss the one hazard that hurts someone. Viswise is built to find those misses before your people do.</p>
        <div className="grid grid-3" style={{ marginTop: 40 }} data-reveal-stagger>
          {CATCHES.map((c) => (
            <article className="feature" key={c.title}>
              <span className="round-icon"><c.icon size={18} /></span>
              <h3>{c.title}</h3>
              <p>{c.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="figures">
        <div className="l-wrap cols" data-reveal-stagger>
          <div className="col"><span className="ico"><BookOpen size={20} /></span><span className="big">9</span><span className="lbl">safety rules you can tune, from forklift distance to walking distance to an exit</span></div>
          <div className="col"><span className="ico"><ShieldCheck size={20} /></span><span className="big">10</span><span className="lbl">checks every task must pass before it can judge a model</span></div>
          <div className="col"><span className="ico"><Layers size={20} /></span><span className="big">3</span><span className="lbl">kinds of twin scene that reveal whether a model really understands what it sees</span></div>
        </div>
      </section>

      <section className="l-section l-wrap" id="trust">
        <div className="kicker">Why trust it</div>
        <RevealHeading as="h2" text="A test you can defend to your safety board" />
        <div className="grid grid-3" style={{ marginTop: 40 }} data-reveal-stagger>
          {TRUST.map((c) => (
            <article className="feature" key={c.title}>
              <span className="round-icon"><c.icon size={18} /></span>
              <h3>{c.title}</h3>
              <p>{c.text}</p>
            </article>
          ))}
        </div>
        <div className="card" style={{ marginTop: 40 }} data-reveal>
          <div className="table-wrap">
            <table className="table compare-table">
              <thead><tr><th>What you get</th><th>Viswise</th><th>Public scoreboards</th><th>Vendor demos</th><th>On-site pilot</th></tr></thead>
              <tbody>{COMPARE.map(([label, ...vals]) => <tr key={label}><td>{label}</td>{vals.map((v, i) => <td key={i}><Cell v={v} /></td>)}</tr>)}</tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="l-section l-wrap" id="plans">
        <div className="kicker">Plans</div>
        <RevealHeading as="h2" text="Start free, then test as often as you change" />
        <div className="grid grid-3" style={{ marginTop: 40 }} data-reveal-stagger>
          {[
            { name: 'Pilot', price: 'Free', note: 'For a first look', items: ['One workspace', 'Tests up to 60 scenes', 'Reference models and inspector tests', 'Bring your own Nebius AI Factory key'], tone: '' },
            { name: 'Team', price: '$490', unit: 'per month', note: 'For safety and AI teams', items: ['Unlimited tests and evaluations', 'All site templates and custom rulebooks', 'Shareable readiness reports', 'Roles, activity history and spending limits'], tone: 'warn' },
            { name: 'Assurance', price: 'Custom', note: 'For vendors and large sites', items: ['Private deployment', 'Your own floor plans as scene layouts', 'Scheduled re-tests after every model update', 'Signed reports for procurement'], tone: 'ok' },
          ].map((p) => (
            <article className={`card card-pad card-accent ${p.tone}`} key={p.name}>
              <h3 className="serif">{p.name}</h3>
              <div style={{ margin: '14px 0 4px' }}><span className="serif" style={{ fontSize: 40 }}>{p.price}</span>{p.unit && <span className="muted small"> {p.unit}</span>}</div>
              <p className="small muted">{p.note}</p>
              <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: '18px 0 0' }}>
                {p.items.map((it) => <li key={it} className="row-sm small" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}><Check size={16} style={{ flex: 'none', marginTop: 2 }} />{it}</li>)}
              </ul>
            </article>
          ))}
        </div>
      </section>

      <section className="l-wrap">
        <div className="final-cta" data-reveal>
          <h2>See a model fail safely, before it fails on your floor.</h2>
          <p>{liveDemo ? 'Open the demo workspace to see real vision models from Nebius AI Factory tested against site rules, or create your own workspace in a minute.' : 'Open the demo workspace with a finished test and results, or create your own workspace in a minute.'}</p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 30 }}>
            <button type="button" className="btn btn-primary btn-lg" onClick={tryDemo} disabled={busy}>Explore the demo<ArrowRight size={17} className="arrow" /></button>
            <Link to="/signup" className="btn btn-lg btn-on-dark">Create a workspace</Link>
          </div>
        </div>
      </section>

      <footer className="l-foot l-wrap">
        <FitWordmark text="viswise" />
        <div className="line">
          <span>Acceptance testing for workplace safety vision. Models served by Nebius AI Factory.</span>
          <span className="row-sm"><Link to="/signin" style={{ color: 'inherit' }}>Sign in</Link><span>·</span><Link to="/signup" style={{ color: 'inherit' }}>Create a workspace</Link></span>
        </div>
      </footer>
    </div>
  );
}
