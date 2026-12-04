import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Boxes, Camera, Lock, Plus, ShieldCheck } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Badge, Button, Empty, ErrorState, Field, Modal, Progress, SkeletonCards, useToast } from '../components/ui.jsx';
import { SUITE_STATUS, isPhotoTest, pct, statusTone, when } from '../format.js';

export function NewPhotoTest({ open, onClose }) {
  const nav = useNavigate();
  const toast = useToast();
  const { data: rbs } = useApi(open ? '/api/rulebooks' : null);
  const [name, setName] = useState('');
  const [rb, setRb] = useState('');
  const [busy, setBusy] = useState(false);
  const active = (rbs || []).filter((r) => !r.archived);
  const rid = rb || active[0]?.id || '';
  const create = async () => {
    setBusy(true);
    try { const s = await api.post('/api/photo-tests', { name: name.trim(), rulebook_id: rid }); onClose(); nav(`/tests/${s.id}`); }
    catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Test with your own photos"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!name.trim() || !rid} onClick={create}>Create</Button></>}>
      <div className="stack">
        <p className="text-2">Add photos from your own cameras, ask a question about each one and give the right answer. A colleague confirms each answer before it counts, then you can evaluate models on it like any other test.</p>
        <Field label="Name" htmlFor="pt-name"><input id="pt-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="North dock cameras, March" autoFocus /></Field>
        <Field label="Rulebook" hint="Its site rules and targets are used to judge the models." htmlFor="pt-rb">
          <select id="pt-rb" className="select" value={rid} onChange={(e) => setRb(e.target.value)}>{active.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
        </Field>
      </div>
    </Modal>
  );
}

export default function Suites() {
  const { can } = useAuth();
  const [photo, setPhoto] = useState(false);
  const { data, error, reload } = useApi('/api/suites', { poll: (d) => (d.some((s) => ['queued', 'generating', 'checking'].includes(s.status)) ? 2500 : 0) });
  return (
    <>
      <PageHead title="Tests" actions={can('build') && <><Button icon={Camera} onClick={() => setPhoto(true)}>Test your own photos</Button><Link to="/tests/new" className="btn btn-primary"><Plus size={17} />Build a test</Link></>}>
        Build a test of camera scenes and safety plans from a rulebook, where every answer is proven from the layout, or test models on your own site photos with answers your team confirms.
      </PageHead>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <SkeletonCards n={6} /> : data.length === 0 ? (
        <Empty art="empty-investigations" title="No tests yet" action={can('build') && <Link to="/tests/new" className="btn btn-primary">Build your first test</Link>}>
          A test takes about a minute to build and can be re-run with fresh scenes at any time.
        </Empty>
      ) : (
        <div className="grid grid-3" data-reveal-stagger>
          {data.map((s) => {
            const building = ['queued', 'generating', 'checking'].includes(s.status);
            return (
              <Link key={s.id} to={`/tests/${s.id}`} className="card card-pad stack" style={{ gap: 12 }}>
                <div className="spread">
                  <span className="round-icon">{isPhotoTest(s) ? <Camera size={18} /> : <Boxes size={18} />}</span>
                  <span className="row-sm">{s.locked && <Badge tone="outline"><Lock size={12} />Locked</Badge>}<Badge tone={statusTone(s.status)}>{SUITE_STATUS[s.status]}</Badge></span>
                </div>
                <h3 className="serif">{s.name}</h3>
                <p className="small muted">{isPhotoTest(s) ? 'Your own photos · ' : ''}{s.rulebook_name} · version {s.rulebook_version}</p>
                {building ? (
                  <div className="stack-sm"><Progress value={s.progress} label="Build progress" /><span className="tiny muted">{s.message}</span></div>
                ) : s.status === 'ready' ? (
                  <div className="row-sm">
                    <Badge>{s.counts.valid} {isPhotoTest(s) ? 'confirmed' : 'checked'} {s.counts.valid === 1 ? 'task' : 'tasks'}</Badge>
                    <Badge tone="outline">{s.counts.scenes} {isPhotoTest(s) ? (s.counts.scenes === 1 ? 'photo' : 'photos') : 'scenes'}</Badge>
                    {isPhotoTest(s) && s.counts.pending > 0 && <Badge tone="warn">{s.counts.pending} waiting for a second look</Badge>}
                    {s.integrity?.rate != null && <Badge tone={s.integrity.rate === 1 ? 'ok' : 'warn'}><ShieldCheck size={12} />{pct(s.integrity.rate)} of planted faults caught</Badge>}
                  </div>
                ) : <span className="small muted">{s.message}</span>}
                <span className="tiny muted">{isPhotoTest(s) ? 'Started' : 'Built'} {when(s.created_at)}</span>
              </Link>
            );
          })}
        </div>
      )}
      <NewPhotoTest open={photo} onClose={() => setPhoto(false)} />
    </>
  );
}
