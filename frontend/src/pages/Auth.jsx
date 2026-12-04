import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowRight, BadgeCheck, Building2, Eye, EyeOff, Lock, Mail, ShieldCheck, User } from 'lucide-react';
import { api } from '../api.js';
import { ROLE_NAMES, useAuth } from '../auth.jsx';
import Logo from '../components/Logo.jsx';
import { Alert, Field, Seg, useToast } from '../components/ui.jsx';
import ThemeToggle from '../components/ThemeToggle.jsx';

function Side() {
  return (
    <aside className="au-side" aria-hidden="true">
      <Logo to="/welcome" height={40} />
      <span className="pill-kicker"><ShieldCheck size={15} />Acceptance testing for safety cameras</span>
      <h2>Prove a model is safe <span className="hl">before</span> it watches your floor.</h2>
      <div className="au-preview">
        <div className="scene"><img src="/img/scenes/rule.jpg" alt="" /></div>
        <div className="au-float a"><span className="round-icon"><BadgeCheck size={17} /></span><span><strong>Answer re-derived</strong><br />from the scene layout</span></div>
        <div className="au-float b"><ShieldCheck size={17} color="#ffe228" /><span>Verdict against your rules</span></div>
      </div>
      <div className="au-points">
        <div><BadgeCheck size={18} /><span>Your own site rules and targets</span></div>
        <div><BadgeCheck size={18} /><span>Fresh scenes for every test</span></div>
        <div><BadgeCheck size={18} /><span>Several models side by side</span></div>
        <div><BadgeCheck size={18} /><span>Reports your safety board can read</span></div>
      </div>
    </aside>
  );
}

function Password({ value, onChange, autoComplete, id = 'password' }) {
  const [show, setShow] = useState(false);
  return (
    <div className="input-wrap">
      <Lock size={17} />
      <input id={id} className="input" type={show ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} required />
      <button type="button" className="btn btn-ghost btn-sm btn-icon eye" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'}>
        {show ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  );
}

export default function Auth({ mode }) {
  const { me, signIn, signUp, demo, refresh, liveDemo } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const { token } = useParams();
  const toast = useToast();
  const next = params.get('next') || '/';
  const [form, setForm] = useState({ name: '', email: '', password: '', workspace: '' });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [invite, setInvite] = useState(null);
  const [demoRole, setDemoRole] = useState('owner');
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: typeof v === 'string' ? v : v.target.value }));

  useEffect(() => {
    if (mode !== 'invite') return;
    api.get(`/api/auth/invite/${token}`).then((d) => { setInvite(d); if (d.email) setForm((f) => ({ ...f, email: d.email })); })
      .catch((e) => setInvite({ error: e.message }));
  }, [mode, token]);
  useEffect(() => { if (me && mode !== 'invite') nav(next, { replace: true }); }, [me]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (e) => {
    e.preventDefault();
    setErr(null); setBusy(true);
    try {
      if (mode === 'signin') await signIn(form.email, form.password);
      else await signUp({ ...form, invite: mode === 'invite' ? token : undefined });
      nav(mode === 'invite' ? '/' : next, { replace: true });
    } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  const acceptAsMe = async () => {
    setBusy(true);
    try { await api.post(`/api/auth/invite/${token}/accept`); await refresh(); toast.ok(`You joined ${invite.workspace}.`); nav('/'); } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };
  const tryDemo = async () => {
    setBusy(true);
    try { await demo(demoRole); nav('/'); } catch (ex) { setErr(ex); } finally { setBusy(false); }
  };

  const title = mode === 'signin' ? 'Welcome back' : mode === 'invite' ? 'Join your team' : 'Create your workspace';
  return (
    <div className="auth">
      <Side />
      <main className="au-main">
        <ThemeToggle className="au-theme" />
        <div className="au-card">
          <div className="stack">
            <div className="mobile-only" style={{ display: 'none' }}><Logo /></div>
            <h1>{title}</h1>
            {mode === 'signin' && <p className="muted">Sign in to see your tests, evaluations and reports.</p>}
            {mode === 'signup' && <p className="muted">You will be the owner. Invite your team once you are in.</p>}
            {mode === 'invite' && invite && !invite.error && <p className="muted">You have been invited to <strong>{invite.workspace}</strong> as {ROLE_NAMES[invite.role]}.</p>}
            {mode === 'invite' && invite?.error && <Alert tone="danger">{invite.error}</Alert>}
            {err && <Alert tone="danger">{err.message}</Alert>}
            {mode === 'invite' && me && invite && !invite.error ? (
              <div className="stack">
                <p className="small">You are signed in as {me.user.email}.</p>
                <button type="button" className="btn btn-primary btn-submit" onClick={acceptAsMe} disabled={busy}>Join {invite.workspace}<ArrowRight size={17} className="arrow" /></button>
              </div>
            ) : (mode !== 'invite' || (invite && !invite.error)) && (
              <form className="stack" onSubmit={submit} noValidate>
                {mode !== 'signin' && (
                  <Field label="Your name" htmlFor="name" error={err?.field === 'name' ? err.message : null}>
                    <div className="input-wrap"><User size={17} /><input id="name" className="input" value={form.name} onChange={set('name')} autoComplete="name" required /></div>
                  </Field>
                )}
                <Field label="Work email" htmlFor="email" error={err?.field === 'email' ? err.message : null}>
                  <div className="input-wrap"><Mail size={17} /><input id="email" className="input" type="email" value={form.email} onChange={set('email')} autoComplete="email" required readOnly={mode === 'invite' && !!invite?.email} /></div>
                </Field>
                <Field label="Password" htmlFor="password" hint={mode !== 'signin' ? 'At least 10 characters, with a letter and a number.' : null} error={err?.field === 'password' ? err.message : null}>
                  <Password value={form.password} onChange={set('password')} autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} />
                </Field>
                {mode === 'signup' && (
                  <Field label="Workspace name" htmlFor="ws" hint="Usually your company or site name.">
                    <div className="input-wrap"><Building2 size={17} /><input id="ws" className="input" value={form.workspace} onChange={set('workspace')} placeholder="Riverside Distribution" /></div>
                  </Field>
                )}
                <button type="submit" className="btn btn-primary btn-submit" disabled={busy}>
                  {mode === 'signin' ? 'Sign in' : mode === 'invite' ? 'Create account and join' : 'Create workspace'}<ArrowRight size={17} className="arrow" />
                </button>
              </form>
            )}
            {mode === 'signin' && <p className="small center">New here? <Link to="/signup">Create a workspace</Link></p>}
            {mode === 'signup' && <p className="small">Already have an account? <Link to="/signin">Sign in</Link></p>}
            {mode === 'invite' && !me && <p className="small">Already have an account? <Link to={`/signin?next=/invite/${token}`}>Sign in first</Link>, then open this link again.</p>}
            {mode !== 'invite' && me?.demo !== false && (
              <>
                <div className="au-or">or</div>
                <div className="stack-sm">
                  <span className="label">Explore the demo workspace as</span>
                  <Seg label="Demo role" value={demoRole} onChange={setDemoRole} options={['owner', 'engineer', 'reviewer', 'viewer'].map((r) => ({ value: r, label: ROLE_NAMES[r] }))} />
                  <button type="button" className="btn btn-dark" onClick={tryDemo} disabled={busy}>Open the demo</button>
                  {liveDemo && <span className="small muted">Connected to Nebius AI Factory, with real vision models ready to test.</span>}
                </div>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
