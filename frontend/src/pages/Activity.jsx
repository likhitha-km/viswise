import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity as Ico, BookOpen, ClipboardCheck, Cpu, FileText, KeyRound, Layers, UserCheck, Users } from 'lucide-react';
import { api } from '../api.js';
import { PageHead } from '../components/Layout.jsx';
import { Button, Empty, ErrorState, SkeletonCards } from '../components/ui.jsx';
import { dateTime, initials, toDate, when } from '../format.js';

const ICONS = { rulebook: BookOpen, suite: Layers, task: Layers, evaluation: ClipboardCheck, inspector: UserCheck, model: Cpu, report: FileText, member: Users, auth: KeyRound, workspace: KeyRound };
const LINKS = { rulebook: (id) => `/rulebooks/${id}`, suite: (id) => `/tests/${id}`, task: (id) => `/tasks/${id}`, evaluation: (id) => `/evaluations/${id}`, report: (id) => `/reports/${id}` };

function dayLabel(iso) {
  const d = toDate(iso);
  const today = new Date();
  const y = new Date(); y.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return 'Today';
  if (d.toDateString() === y.toDateString()) return 'Yesterday';
  return d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
}

export default function Activity() {
  const [items, setItems] = useState(null);
  const [next, setNext] = useState(null);
  const [error, setError] = useState(null);
  const [more, setMore] = useState(false);
  const load = async (before) => {
    try {
      const r = await api.get(`/api/activity?limit=40${before ? `&before=${before}` : ''}`);
      setItems((p) => (before ? [...(p || []), ...r.items] : r.items));
      setNext(r.next);
    } catch (e) { setError(e); }
  };
  useEffect(() => { load(); }, []);
  if (error) return <ErrorState error={error} onRetry={() => { setError(null); load(); }} />;
  const groups = [];
  (items || []).forEach((a) => {
    const k = dayLabel(a.at);
    if (!groups.length || groups[groups.length - 1].k !== k) groups.push({ k, rows: [] });
    groups[groups.length - 1].rows.push(a);
  });
  return (
    <div className="content narrow" style={{ padding: 0 }}>
      <PageHead title="Activity">Everything that changed in this workspace, who did it and when.</PageHead>
      {!items ? <SkeletonCards n={3} h={80} /> : items.length === 0 ? <Empty art="empty-data" title="Nothing yet">Changes to rulebooks, tests, evaluations and members appear here.</Empty> : (
        <div className="stack-lg">
          {groups.map((g) => (
            <section key={g.k} className="stack-sm">
              <h4 className="eyebrow">{g.k}</h4>
              <div className="card"><div className="list" style={{ padding: 8 }}>
                {g.rows.map((a) => {
                  const type = a.target_type || a.action.split('.')[0];
                  const Icon = ICONS[type] || Ico;
                  const to = a.target_id && LINKS[a.target_type]?.(a.target_id);
                  const body = (
                    <>
                      <span className="round-icon"><Icon size={16} /></span>
                      <span className="grow"><span>{a.summary}</span><br /><span className="small muted">{a.user ? <><span className="avatar-xs">{initials(a.user)}</span> {a.user}</> : 'Viswise'} · <span title={dateTime(a.at)}>{when(a.at)}</span></span></span>
                    </>
                  );
                  return to ? <Link key={a.id} to={to} className="list-item">{body}</Link> : <div key={a.id} className="list-item">{body}</div>;
                })}
              </div></div>
            </section>
          ))}
          {next && <div style={{ textAlign: 'center' }}><Button loading={more} onClick={async () => { setMore(true); await load(next); setMore(false); }}>Show older</Button></div>}
        </div>
      )}
    </div>
  );
}
