import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { Activity, BookOpen, Boxes, ClipboardCheck, Cpu, FileText, Home, LogOut, Menu, Monitor, Moon, Plus, Search, Settings, Sun, X } from 'lucide-react';
import { api } from '../api.js';
import { ROLE_NAMES, useAuth } from '../auth.jsx';
import { initials } from '../format.js';
import { useTheme } from '../hooks/motion.js';
import ThemeToggle from './ThemeToggle.jsx';
import Helper from './Helper.jsx';
import Logo from './Logo.jsx';
import { ReadingProgress, SceneBackdrop } from './motion.jsx';
import { Dropdown, Seg, useToast } from './ui.jsx';

const LINKS = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/rulebooks', label: 'Rulebooks', icon: BookOpen },
  { to: '/tests', label: 'Tests', icon: Boxes },
  { to: '/models', label: 'Models', icon: Cpu },
  { to: '/evaluations', label: 'Evaluations', icon: ClipboardCheck },
  { to: '/reports', label: 'Reports', icon: FileText },
];

function sceneFor(path) {
  if (path.startsWith('/rulebooks') || path.startsWith('/tests') || path.startsWith('/tasks')) return 'build';
  if (path.startsWith('/evaluations') || path.startsWith('/reports') || path.startsWith('/inspector')) return 'results';
  if (path.startsWith('/settings') || path.startsWith('/activity') || path.startsWith('/models')) return 'settings';
  return 'home';
}

function useFit(ref) {
  const [fit, setFit] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    let level = 0;
    const check = () => {
      level = 0;
      el.dataset.fit = '0';
      const inner = el.querySelector('.navbar-inner');
      while (level < 5 && inner.scrollWidth > inner.clientWidth + 1) { level += 1; el.dataset.fit = String(level); }
      const links = el.querySelector('.nav-links');
      while (level < 5 && links && links.scrollWidth > links.clientWidth + 1) { level += 1; el.dataset.fit = String(level); }
      setFit(level);
    };
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    document.fonts?.ready?.then(check);
    // the logo image and the signed-in name arrive after the first measure, so measure again when they do
    let raf = 0;
    const later = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(check); };
    const mo = new MutationObserver(later);
    mo.observe(el, { childList: true, subtree: true, characterData: true });
    el.addEventListener('load', later, true);
    return () => { ro.disconnect(); mo.disconnect(); el.removeEventListener('load', later, true); cancelAnimationFrame(raf); };
  }, [ref]);
  return fit;
}

function Palette({ onClose }) {
  const nav = useNavigate();
  const { can } = useAuth();
  const [q, setQ] = useState('');
  const [items, setItems] = useState([]);
  const [sel, setSel] = useState(0);
  const inputRef = useRef(null);
  useEffect(() => {
    inputRef.current?.focus();
    Promise.all([api.get('/api/suites').catch(() => []), api.get('/api/rulebooks').catch(() => []), api.get('/api/evaluations').catch(() => []), api.get('/api/reports').catch(() => [])])
      .then(([s, r, e, p]) => setItems([
        ...s.map((x) => ({ label: x.name, meta: 'Test', to: `/tests/${x.id}` })),
        ...r.map((x) => ({ label: x.name, meta: 'Rulebook', to: `/rulebooks/${x.id}` })),
        ...e.map((x) => ({ label: x.name, meta: x.kind === 'inspector' ? 'Inspector test' : 'Evaluation', to: x.kind === 'inspector' ? `/inspector/${x.id}` : `/evaluations/${x.id}` })),
        ...p.map((x) => ({ label: x.title, meta: 'Report', to: `/reports/${x.id}` })),
      ]));
  }, []);
  const actions = useMemo(() => [
    can('build') && { label: 'Build a new test', meta: 'Action', to: '/tests/new' },
    can('build') && { label: 'Start an evaluation', meta: 'Action', to: '/evaluations/new' },
    can('build') && { label: 'Create a rulebook', meta: 'Action', to: '/rulebooks?new=1' },
    can('models') && { label: 'Connect models', meta: 'Action', to: '/models' },
    { label: 'Workspace settings', meta: 'Go to', to: '/settings' },
    { label: 'Activity', meta: 'Go to', to: '/activity' },
  ].filter(Boolean), [can]);
  const ql = q.trim().toLowerCase();
  const results = [...actions, ...items].filter((x) => !ql || x.label.toLowerCase().includes(ql) || x.meta.toLowerCase().includes(ql)).slice(0, 12);
  useEffect(() => setSel(0), [q]);
  const go = (x) => { onClose(); nav(x.to); };
  return (
    <div className="overlay palette-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search">
        <div className="palette-input">
          <Search size={18} />
          <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tests, rulebooks, evaluations and reports"
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
              if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(results.length - 1, s + 1)); }
              if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
              if (e.key === 'Enter' && results[sel]) go(results[sel]);
            }} aria-label="Search" />
          <kbd>Esc</kbd>
        </div>
        <div className="palette-results" role="listbox">
          {results.length === 0 && <div className="small muted" style={{ padding: 16 }}>Nothing matches “{q}”.</div>}
          {results.map((x, i) => (
            <div key={`${x.to}${i}`} role="option" aria-selected={i === sel} className={`palette-item ${i === sel ? 'on' : ''}`} onMouseEnter={() => setSel(i)} onClick={() => go(x)}>
              <span>{x.label}</span><span className="meta">{x.meta}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function DemoStrip() {
  const { me, demo } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  if (!me?.user?.email?.endsWith('@demo.viswise.local')) return null;
  return (
    <div className="demo-strip no-print">
      <span>You are exploring the demo workspace. See it as</span>
      <Seg label="Demo role" value={me.role} onChange={async (r) => { try { await demo(r); toast.ok(`Now viewing as ${ROLE_NAMES[r]}.`); nav('/'); } catch (e) { toast.error(e); } }}
        options={['owner', 'engineer', 'reviewer', 'viewer'].map((r) => ({ value: r, label: ROLE_NAMES[r] }))} />
    </div>
  );
}

export default function Layout({ children }) {
  const { me, signOut, can, switchWorkspace } = useAuth();
  const loc = useLocation();
  const nav = useNavigate();
  const ref = useRef(null);
  const fit = useFit(ref);
  const [palette, setPalette] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [theme, setTheme] = useTheme();
  useEffect(() => {
    const onKey = (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette((p) => !p); } };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  useEffect(() => { setMobile(false); window.scrollTo(0, 0); }, [loc.pathname]);
  const ws = me?.workspaces?.find((w) => w.id === me.workspace_id);
  return (
    <>
      <a href="#main" className="skip-link">Skip to content</a>
      <SceneBackdrop scene={sceneFor(loc.pathname)} />
      <header className="navbar" ref={ref}>
        <div className="navbar-inner">
          <Logo height={40} />
          <nav className="nav-links" aria-label="Main">
            {LINKS.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.end} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <l.icon size={16} strokeWidth={2.1} aria-hidden="true" /><span className="lbl">{l.label}</span>
              </NavLink>
            ))}
          </nav>
          <div className="nav-actions">
            <button type="button" className="nav-search" onClick={() => setPalette(true)} aria-label="Search">
              <Search size={16} /><span className="lbl">Search</span>
            </button>
            <ThemeToggle />
            {can('build') && <Link to="/tests/new" className="btn btn-dark btn-sm nav-new"><Plus size={15} /><span className="lbl">New test</span></Link>}
            <button type="button" className="btn btn-ghost btn-icon menu-toggle" onClick={() => setMobile((m) => !m)} aria-label="Open menu" aria-expanded={mobile}>
              {mobile ? <X size={18} /> : <Menu size={18} />}
            </button>
            <Dropdown label="Account menu" trigger={(p) => (
              <button type="button" className="user-btn" onClick={p.toggle} aria-expanded={p['aria-expanded']} aria-haspopup="menu" aria-label="Account menu">
                <span className="avatar">{initials(me?.user?.name)}</span>
                <span className="uname">{me?.user?.name}</span>
                <span className="role-pill">{ROLE_NAMES[me?.role]}</span>
              </button>
            )}>
              <div className="menu-label">{ws?.name}</div>
              {me?.workspaces?.length > 1 && me.workspaces.filter((w) => w.id !== me.workspace_id).map((w) => (
                <button key={w.id} type="button" className="menu-item" onClick={async () => { await switchWorkspace(w.id); nav('/'); }}>Switch to {w.name}</button>
              ))}
              <Link to="/settings" className="menu-item"><Settings size={16} />Settings</Link>
              <Link to="/activity" className="menu-item"><Activity size={16} />Activity</Link>
              <div className="menu-sep" />
              <div className="menu-label">Appearance</div>
              <button type="button" className={`menu-item ${theme === 'light' ? 'active' : ''}`} onClick={() => setTheme('light')}><Sun size={16} />Light</button>
              <button type="button" className={`menu-item ${theme === 'dark' ? 'active' : ''}`} onClick={() => setTheme('dark')}><Moon size={16} />Dark</button>
              <button type="button" className={`menu-item ${theme === 'system' ? 'active' : ''}`} onClick={() => setTheme('system')}><Monitor size={16} />Match my device</button>
              <div className="menu-sep" />
              <button type="button" className="menu-item" onClick={async () => { await signOut(); nav('/welcome'); }}><LogOut size={16} />Sign out</button>
            </Dropdown>
          </div>
        </div>
        {mobile && fit >= 4 && (
          <nav className="mobile-nav" aria-label="Main">
            {LINKS.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.end} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <l.icon size={16} /><span>{l.label}</span>
              </NavLink>
            ))}
          </nav>
        )}
        <DemoStrip />
      </header>
      <ReadingProgress />
      <main id="main" className="content" tabIndex={-1}>{children}</main>
      <footer className="app-foot">
        <span>Viswise · acceptance testing for workplace safety vision</span>
        <span className="row-sm"><Link to="/activity">Activity</Link><span>·</span><Link to="/settings">Settings</Link><span>·</span><span>Models served by Nebius AI Factory</span></span>
      </footer>
      {palette && <Palette onClose={() => setPalette(false)} />}
      <Helper />
    </>
  );
}

export function PageHead({ crumbs, title, children, actions, kicker }) {
  return (
    <div className="page-head">
      <div className="grow">
        {crumbs && (
          <nav className="crumbs" aria-label="Breadcrumb">
            {crumbs.map((c, i) => (
              <span key={i} className="row-sm" style={{ gap: 6 }}>{c.to ? <Link to={c.to}>{c.label}</Link> : <span>{c.label}</span>}{i < crumbs.length - 1 && <span aria-hidden="true">/</span>}</span>
            ))}
          </nav>
        )}
        {kicker && <div className="kicker">{kicker}</div>}
        <h1 data-reveal>{title}</h1>
        {children && <p data-reveal style={{ '--d': '80ms' }}>{children}</p>}
      </div>
      {actions && <div className="row" data-reveal="fade" style={{ '--d': '120ms' }}>{actions}</div>}
    </div>
  );
}
