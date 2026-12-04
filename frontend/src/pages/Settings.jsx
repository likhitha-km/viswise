import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Laptop, LogOut, Moon, Plug, Sun, Trash2, UserPlus } from 'lucide-react';
import { api, useApi } from '../api.js';
import { ROLE_NAMES, useAuth, useCatalog } from '../auth.jsx';
import { HBars } from '../components/Charts.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Alert, Badge, Button, Confirm, CopyField, ErrorState, Field, Modal, PageLoading, Progress, Seg, Tabs, useAction, useToast } from '../components/ui.jsx';
import { useTheme } from '../hooks/motion.js';
import { initials, money, when } from '../format.js';

function SpendChart() {
  const { data } = useApi('/api/evaluations');
  const rows = (data || []).filter((e) => e.cost_usd > 0).sort((a, b) => b.cost_usd - a.cost_usd).slice(0, 8)
    .map((e) => ({ label: e.name.length > 30 ? `${e.name.slice(0, 29).trim()}…` : e.name, cost: e.cost_usd }));
  if (!rows.length) return null;
  return (
    <section className="card card-pad stack">
      <div className="spread"><h3 className="serif">Where the spending went</h3><span className="small muted">Largest evaluations first</span></div>
      <HBars data={rows} series={[{ key: 'cost', name: 'Cost' }]} format="money" labelWidth={250} rowHeight={36} />
    </section>
  );
}

function Workspace() {
  const { can, refresh } = useAuth();
  const { data, error, reload, setData } = useApi('/api/workspace');
  const [form, setForm] = useState(null);
  const [busy, run] = useAction();
  useEffect(() => { if (data) setForm({ name: data.name, spend_limit_usd: data.spend_limit_usd }); }, [data]);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data || !form) return <PageLoading />;
  const admin = can('admin');
  const dirty = form.name !== data.name || Number(form.spend_limit_usd) !== data.spend_limit_usd;
  return (
    <div className="stack-lg">
      <section className="card card-pad stack">
        <h3 className="serif">Workspace</h3>
        <Field label="Name" htmlFor="ws-name"><input id="ws-name" className="input" value={form.name} disabled={!admin} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Spending limit for model use" htmlFor="ws-lim" hint="Evaluations pause on their own before going over this amount.">
          <div className="row-sm" style={{ flexWrap: 'nowrap', maxWidth: 240 }}><span>$</span><input id="ws-lim" className="input" type="number" min={0} step={5} value={form.spend_limit_usd} disabled={!admin} onChange={(e) => setForm({ ...form, spend_limit_usd: e.target.value })} /></div>
        </Field>
        <div className="stack-sm" style={{ maxWidth: 420 }}>
          <div className="spread small"><span>Spent so far</span><span className="num">{money(data.spent_usd)} of {money(data.spend_limit_usd)}</span></div>
          <Progress value={data.spend_limit_usd ? data.spent_usd / data.spend_limit_usd : 0} label="Spending" />
        </div>
        {admin && <div><Button variant="primary" disabled={!dirty || !form.name.trim()} loading={busy === 'save'}
          onClick={() => run('save', async () => { setData(await api.patch('/api/workspace', { name: form.name.trim(), spend_limit_usd: Number(form.spend_limit_usd) })); refresh(); }, 'Saved.')}>Save changes</Button></div>}
        {!admin && <p className="small muted">Only owners can change workspace settings.</p>}
      </section>
      {(admin || can('build')) && <SpendChart />}
      <section className="card card-pad">
        <div className="spread">
          <div className="row" style={{ flexWrap: 'nowrap' }}><span className="round-icon"><Plug size={18} /></span>
            <div><strong>Nebius AI Factory</strong><div className="small muted">{data.connection.connected ? `Connected, key ending ${data.connection.hint}` : 'Not connected'}</div></div></div>
          <Link to="/models" className="btn btn-sm">Manage</Link>
        </div>
      </section>
    </div>
  );
}

function Members() {
  const { can } = useAuth();
  const cat = useCatalog();
  const toast = useToast();
  const { data, error, reload } = useApi('/api/members');
  const [busy, run] = useAction();
  const [invite, setInvite] = useState(null);
  const [link, setLink] = useState(null);
  const [remove, setRemove] = useState(null);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data || !cat) return <PageLoading />;
  const admin = can('admin');
  const setRole = (m, role) => run(`r${m.id}`, async () => {
    try { await api.patch(`/api/members/${m.id}`, { role }); reload(); } catch (e) { toast.error(e); reload(); }
  }, `${m.name} is now ${ROLE_NAMES[role]}.`);
  return (
    <div className="stack-lg">
      <section className="card">
        <header className="card-head"><h3>Members</h3>{admin && <Button size="sm" variant="primary" icon={UserPlus} onClick={() => setInvite({ email: '', role: 'engineer' })}>Invite</Button>}</header>
        <div className="list" style={{ padding: 8 }}>
          {data.members.map((m) => (
            <div key={m.id} className="list-item">
              <span className="avatar">{initials(m.name)}</span>
              <span className="grow"><strong>{m.name}</strong>{m.you && <span className="muted"> (you)</span>}<br /><span className="small muted">{m.email}</span></span>
              {admin && !m.you ? (
                <select className="select" style={{ width: 'auto', minHeight: 36 }} value={m.role} onChange={(e) => setRole(m, e.target.value)} aria-label={`Role for ${m.name}`}>
                  {Object.entries(cat.roles).map(([k, r]) => <option key={k} value={k}>{r.name}</option>)}
                </select>
              ) : <Badge tone={m.role === 'owner' ? 'ink' : ''}>{ROLE_NAMES[m.role]}</Badge>}
              {admin && !m.you && <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Remove ${m.name}`} onClick={() => setRemove(m)} />}
            </div>
          ))}
        </div>
      </section>
      {admin && data.invites?.length > 0 && (
        <section className="card">
          <header className="card-head"><h3>Waiting invitations</h3></header>
          <div className="list" style={{ padding: 8 }}>
            {data.invites.map((i) => (
              <div key={i.id} className="list-item">
                <span className="grow"><strong>{i.email || 'Anyone with the link'}</strong><br /><span className="small muted">{ROLE_NAMES[i.role]} · expires {when(i.expires_at)}</span></span>
                <Button size="sm" variant="ghost" loading={busy === `i${i.id}`} onClick={() => run(`i${i.id}`, async () => { await api.del(`/api/invites/${i.id}`); reload(); }, 'Invitation cancelled.')}>Cancel</Button>
              </div>
            ))}
          </div>
        </section>
      )}
      <section className="card card-pad stack">
        <h3>What each role can do</h3>
        <div className="grid grid-2" style={{ gap: 14 }}>
          {Object.entries(cat.roles).map(([k, r]) => <div key={k} className="inset" style={{ padding: 14 }}><strong>{r.name}</strong><p className="small muted" style={{ marginTop: 4 }}>{r.description}</p></div>)}
        </div>
      </section>
      <Modal open={!!invite} onClose={() => setInvite(null)} title="Invite someone"
        footer={<><Button onClick={() => setInvite(null)}>Cancel</Button><Button variant="primary" loading={busy === 'inv'}
          onClick={() => run('inv', async () => { const r = await api.post('/api/invites', { email: invite.email.trim() || null, role: invite.role }); setInvite(null); setLink(`${window.location.origin}${r.path}`); reload(); })}>Create invitation</Button></>}>
        {invite && (
          <div className="stack">
            <Field label="Email (optional)" htmlFor="inv-e" hint="If you add an email, only that person can use the link."><input id="inv-e" className="input" type="email" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></Field>
            <div className="stack-sm"><span className="label">Role</span>
              <Seg label="Role" value={invite.role} onChange={(role) => setInvite({ ...invite, role })} options={Object.entries(cat.roles).map(([k, r]) => ({ value: k, label: r.name }))} />
              <span className="small muted">{cat.roles[invite.role]?.description}</span>
            </div>
          </div>
        )}
      </Modal>
      <Modal open={!!link} onClose={() => setLink(null)} title="Invitation ready" footer={<Button variant="dark" onClick={() => setLink(null)}>Done</Button>}>
        <div className="stack"><p className="text-2">Send this link to the person you are inviting. It works for 7 days.</p><CopyField value={link || ''} /><p className="small muted">For safety the link is shown only once.</p></div>
      </Modal>
      <Confirm open={!!remove} title={`Remove ${remove?.name}?`} confirmLabel="Remove" tone="danger" busy={busy === 'rm'} onClose={() => setRemove(null)}
        onConfirm={() => run('rm', async () => { try { await api.del(`/api/members/${remove.id}`); } finally { setRemove(null); reload(); } }, 'Member removed.')}>
        They lose access to this workspace straight away. Their past work stays.
      </Confirm>
    </div>
  );
}

function Account() {
  const { me, signOut } = useAuth();
  const [theme, setTheme] = useTheme();
  const { data: sessions, reload } = useApi('/api/auth/sessions');
  const [pw, setPw] = useState({ current: '', new: '', confirm: '' });
  const [err, setErr] = useState({});
  const [busy, run] = useAction();
  const save = () => {
    if (pw.new !== pw.confirm) { setErr({ confirm: 'The two new passwords do not match.' }); return; }
    setErr({});
    run('pw', async () => {
      try { await api.post('/api/auth/password', { current: pw.current, new: pw.new }); setPw({ current: '', new: '', confirm: '' }); reload(); } catch (e) { setErr({ [e.field || 'new']: e.message }); throw e; }
    }, 'Password changed. Other devices were signed out.');
  };
  return (
    <div className="stack-lg">
      <section className="card card-pad stack">
        <h3 className="serif">Profile</h3>
        <div className="row"><span className="avatar lg">{initials(me.user.name)}</span><div><strong>{me.user.name}</strong><div className="small muted">{me.user.email}</div></div></div>
        <div className="stack-sm"><span className="label">Appearance</span>
          <Seg label="Appearance" value={theme} onChange={setTheme} options={[{ value: 'light', label: <><Sun size={14} /> Light</> }, { value: 'dark', label: <><Moon size={14} /> Dark</> }, { value: 'system', label: <><Laptop size={14} /> Match my device</> }]} />
        </div>
      </section>
      {me.demo ? <Alert>Demo accounts share a password, so it cannot be changed here. Create your own workspace to get a private account.</Alert> : (
        <section className="card card-pad stack">
          <h3 className="serif">Password</h3>
          <Field label="Current password" htmlFor="pw-c" error={err.current}><input id="pw-c" className="input" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
          <Field label="New password" htmlFor="pw-n" error={err.new} hint="At least 10 characters with a letter and a number."><input id="pw-n" className="input" type="password" autoComplete="new-password" value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} /></Field>
          <Field label="New password again" htmlFor="pw-r" error={err.confirm}><input id="pw-r" className="input" type="password" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
          <div><Button variant="primary" loading={busy === 'pw'} disabled={!pw.current || !pw.new} onClick={save}>Change password</Button></div>
        </section>
      )}
      <section className="card">
        <header className="card-head"><h3>Where you are signed in</h3></header>
        <div className="list" style={{ padding: 8 }}>
          {(sessions || []).map((s) => (
            <div key={s.id} className="list-item">
              <span className="round-icon"><Laptop size={16} /></span>
              <span className="grow"><strong>{s.device}</strong>{s.current && <Badge tone="ok">This device</Badge>}<br /><span className="small muted">Last active {when(s.last_seen)} · signed in {when(s.created_at)}</span></span>
              {s.current ? <Button size="sm" variant="ghost" icon={LogOut} onClick={signOut}>Sign out</Button>
                : <Button size="sm" variant="ghost" loading={busy === s.id} onClick={() => run(s.id, async () => { await api.del(`/api/auth/sessions/${s.id}`); reload(); }, 'Signed out of that device.')}>Sign out</Button>}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'workspace';
  return (
    <div className="content narrow" style={{ padding: 0 }}>
      <PageHead title="Settings" />
      <div style={{ marginBottom: 24 }}>
        <Tabs value={tab} onChange={(t) => setParams(t === 'workspace' ? {} : { tab: t })} tabs={[{ key: 'workspace', label: 'Workspace' }, { key: 'members', label: 'Members' }, { key: 'account', label: 'Your account' }]} />
      </div>
      {tab === 'workspace' && <Workspace />}
      {tab === 'members' && <Members />}
      {tab === 'account' && <Account />}
    </div>
  );
}
