import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Archive, BookOpen, Plus } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Badge, Button, Empty, ErrorState, Field, Modal, Seg, SkeletonCards, useToast } from '../components/ui.jsx';
import { when } from '../format.js';

export function NewRulebook({ open, onClose, copyFrom }) {
  const cat = useCatalog();
  const nav = useNavigate();
  const toast = useToast();
  const [name, setName] = useState('');
  const [template, setTemplate] = useState('warehouse');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  useEffect(() => { if (open) { setName(copyFrom ? `${copyFrom.name} (copy)` : ''); setErr(null); } }, [open, copyFrom]);
  const create = async () => {
    if (!name.trim()) { setErr('Give the rulebook a name.'); return; }
    setBusy(true);
    try {
      const rb = await api.post('/api/rulebooks', { name, template, copy_from: copyFrom?.id });
      toast.ok('Rulebook created.');
      onClose(); nav(`/rulebooks/${rb.id}`);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title={copyFrom ? 'Copy rulebook' : 'New rulebook'}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={create}>Create rulebook</Button></>}>
      <div className="stack">
        <Field label="Name" htmlFor="rb-name" error={err}>
          <input id="rb-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="North site, night shift" autoFocus
            onKeyDown={(e) => e.key === 'Enter' && create()} />
        </Field>
        {!copyFrom && cat && (
          <div className="stack-sm">
            <span className="label">Start from</span>
            <div className="stack-sm">
              {Object.values(cat.templates).map((t) => (
                <button key={t.key} type="button" className={`option-card ${template === t.key ? 'on' : ''}`} onClick={() => setTemplate(t.key)}>
                  <span className="tick">{template === t.key && '✓'}</span>
                  <span><strong>{t.name}</strong><br /><span className="small muted">{t.description}</span></span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default function Rulebooks() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [archived, setArchived] = useState(false);
  const { data, error, reload } = useApi(`/api/rulebooks?archived=${archived}`);
  const [open, setOpen] = useState(params.get('new') === '1');
  return (
    <>
      <PageHead title="Rulebooks" actions={can('build') && <Button variant="primary" icon={Plus} onClick={() => setOpen(true)}>New rulebook</Button>}>
        A rulebook holds your site rules and the targets a model must meet to be trusted. Every test is built from one.
      </PageHead>
      <div className="spread" style={{ marginBottom: 20 }}>
        <Seg label="Show" value={archived ? 'archived' : 'active'} onChange={(v) => setArchived(v === 'archived')} options={[{ value: 'active', label: 'In use' }, { value: 'archived', label: 'Archived' }]} />
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <SkeletonCards /> : data.length === 0 ? (
        <Empty art="empty-watchlist" title={archived ? 'No archived rulebooks' : 'No rulebooks yet'} action={!archived && can('build') && <Button variant="primary" onClick={() => setOpen(true)}>Create a rulebook</Button>}>
          {archived ? 'Rulebooks you archive will appear here.' : 'Start from a warehouse, dock or production template.'}
        </Empty>
      ) : (
        <div className="grid grid-3" data-reveal-stagger>
          {data.map((rb) => (
            <Link key={rb.id} to={`/rulebooks/${rb.id}`} className="card card-pad stack" style={{ gap: 12 }}>
              <div className="spread"><span className="round-icon"><BookOpen size={18} /></span><span className="small muted">Version {rb.version}</span></div>
              <h3 className="serif">{rb.name}</h3>
              <p className="small muted" style={{ minHeight: '3.1em' }}>{rb.description || 'No description.'}</p>
              <div className="row-sm">
                <Badge>{rb.enabled} rules on</Badge>
                {rb.critical > 0 && <Badge tone="danger">{rb.critical} critical</Badge>}
                <Badge tone="outline">{rb.suites} {rb.suites === 1 ? 'test' : 'tests'}</Badge>
                {rb.archived && <Badge><Archive size={12} />Archived</Badge>}
              </div>
              <span className="tiny muted">Updated {when(rb.updated_at)}</span>
            </Link>
          ))}
        </div>
      )}
      <NewRulebook open={open} onClose={() => { setOpen(false); if (params.get('new')) setParams({}); reload(); }} />
    </>
  );
}
