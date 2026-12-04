import { useRef, useState } from 'react';
import { Camera, Check, Clock, Flag, ImagePlus, Plus, Trash2, Upload } from 'lucide-react';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import SceneView from './SceneView.jsx';
import { Alert, Badge, Button, Confirm, Empty, Field, Metric, Modal, Seg, useToast } from './ui.jsx';

const ACCEPT = 'image/jpeg,image/png,image/webp';
const STATE = {
  pending: { label: 'Waiting for a second look', tone: 'warn', icon: Clock },
  valid: { label: 'Confirmed', tone: 'ok', icon: Check },
  quarantined: { label: 'Set aside', tone: 'danger', icon: Flag },
};

export function QuestionState({ q }) {
  const st = STATE[q.status] || STATE.pending;
  const Icon = st.icon;
  return <Badge tone={st.tone}><Icon size={12} />{st.label}</Badge>;
}

export function photoAnswer(q) {
  if (q.answer_type === 'integer') return String(q.answer?.value);
  if (q.kind === 'rule') return q.answer?.value ? 'Yes, the rule is broken' : 'No, the rule is kept';
  return q.answer?.value ? 'Yes' : 'No';
}

function Uploader({ suiteId, onDone, left }) {
  const toast = useToast();
  const input = useRef(null);
  const [drag, setDrag] = useState(false);
  const [run, setRun] = useState(null); // { done, total, failed: [{name, message}] }
  const send = async (files) => {
    const list = [...files].filter((f) => f.type.startsWith('image/') || /\.(jpe?g|png|webp)$/i.test(f.name)).slice(0, Math.max(0, left));
    if (!list.length) { toast.error(left <= 0 ? 'This test already has as many photos as it can hold.' : 'Choose JPEG, PNG or WebP photos.'); return; }
    const state = { done: 0, total: list.length, failed: [] };
    setRun({ ...state });
    for (const f of list) {
      try { await api.upload(`/api/suites/${suiteId}/photos?name=${encodeURIComponent(f.name.replace(/\.[^.]+$/, ''))}`, f); }
      catch (e) { state.failed.push({ name: f.name, message: e.message }); }
      state.done += 1;
      setRun({ ...state });
    }
    const ok = state.total - state.failed.length;
    if (ok) toast.ok(ok === 1 ? 'Photo added.' : `${ok} photos added.`);
    onDone();
  };
  const busy = run && run.done < run.total;
  return (
    <div className="stack-sm">
      <label className={`dropzone ${drag ? 'over' : ''} ${busy ? 'busy' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); if (!busy) send(e.dataTransfer.files); }}>
        <input ref={input} type="file" accept={ACCEPT} multiple className="sr-only" disabled={busy}
          onChange={(e) => { send(e.target.files); e.target.value = ''; }} />
        <span className="round-icon"><Upload size={18} /></span>
        <span className="stack-xs">
          <strong>{busy ? `Adding photos: ${run.done} of ${run.total}` : 'Drop site photos here, or choose files'}</strong>
          <span className="small muted">JPEG, PNG or WebP, up to 12 MB each. Location and camera details are removed from every photo.</span>
        </span>
      </label>
      {run?.failed?.length > 0 && !busy && (
        <Alert tone="danger" title={run.failed.length === 1 ? 'One photo was not added' : `${run.failed.length} photos were not added`}>
          {run.failed.slice(0, 5).map((f) => <div key={f.name} className="small">{f.name}: {f.message}</div>)}
        </Alert>
      )}
    </div>
  );
}

function AddQuestion({ photo, rules, onAdded }) {
  const toast = useToast();
  const [kind, setKind] = useState(rules.length ? 'rule' : 'count');
  const [rule, setRule] = useState(rules[0]?.code || '');
  const [thing, setThing] = useState('people');
  const [text, setText] = useState('');
  const [yes, setYes] = useState(null);
  const [count, setCount] = useState('');
  const [busy, setBusy] = useState(false);
  const picked = rules.find((r) => r.code === rule);
  const ready = kind === 'count' ? thing.trim().length > 1 && count !== '' : (kind === 'rule' ? !!rule : text.trim().length >= 8) && yes !== null;
  const add = async () => {
    setBusy(true);
    try {
      const answer = kind === 'count' ? Number(count) : yes;
      await api.post(`/api/photos/${photo.id}/questions`, { kind, rule, thing, text, answer });
      toast.ok('Question added. A colleague can now confirm the answer.');
      setYes(null); setCount(''); setText('');
      onAdded();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <section className="card card-pad stack" style={{ background: 'var(--surface-2)' }}>
      <h4>Add a question</h4>
      <Seg label="Kind of question" value={kind} onChange={(k) => { setKind(k); setYes(null); }} options={[
        ...(rules.length ? [{ value: 'rule', label: 'Site rule' }] : []),
        { value: 'count', label: 'Count' }, { value: 'yesno', label: 'Yes or no' }]} />
      {kind === 'rule' && (
        <>
          <Field label="Rule" htmlFor="pq-rule">
            <select id="pq-rule" className="select" value={rule} onChange={(e) => setRule(e.target.value)}>
              {rules.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
            </select>
          </Field>
          {picked && <p className="small muted">{picked.statement}</p>}
          <Field label="Does anything in this photo break this rule?">
            <Seg label="Right answer" value={yes} onChange={setYes} options={[{ value: true, label: 'Yes, it is broken' }, { value: false, label: 'No, it is kept' }]} />
          </Field>
        </>
      )}
      {kind === 'count' && (
        <div className="grid grid-2" style={{ gap: 12 }}>
          <Field label="What to count" htmlFor="pq-thing"><input id="pq-thing" className="input" value={thing} onChange={(e) => setThing(e.target.value)} placeholder="people, forklifts, pallets" maxLength={80} /></Field>
          <Field label="How many there are" htmlFor="pq-count"><input id="pq-count" className="input" type="number" min={0} max={200} value={count} onChange={(e) => setCount(e.target.value)} /></Field>
        </div>
      )}
      {kind === 'yesno' && (
        <>
          <Field label="Question" htmlFor="pq-text"><input id="pq-text" className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Is the fire exit blocked?" maxLength={300} /></Field>
          <Field label="Right answer"><Seg label="Right answer" value={yes} onChange={setYes} options={[{ value: true, label: 'Yes' }, { value: false, label: 'No' }]} /></Field>
        </>
      )}
      <div><Button variant="primary" icon={Plus} loading={busy} disabled={!ready} onClick={add}>Add question</Button></div>
    </section>
  );
}

function PhotoDetail({ photo, data, editable, onClose, reload }) {
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(null);
  if (!photo) return null;
  const removeQ = async (q) => {
    setBusy(q.id);
    try { await api.del(`/api/photo-questions/${q.id}`); reload(); } catch (e) { toast.error(e); } finally { setBusy(null); }
  };
  const removePhoto = async () => {
    setBusy('photo');
    try { await api.del(`/api/photos/${photo.id}`); toast.ok('Photo removed.'); setConfirm(false); onClose(); reload(); }
    catch (e) { toast.error(e); } finally { setBusy(null); }
  };
  const full = photo.questions.length >= data.max_questions;
  return (
    <Modal open onClose={onClose} wide title={photo.name}
      footer={editable ? <><Button variant="ghost" icon={Trash2} onClick={() => setConfirm(true)}>Remove photo</Button><Button onClick={onClose}>Done</Button></> : <Button onClick={onClose}>Close</Button>}>
      <div className="split-wide photo-detail">
        <SceneView src={photo.image} frame={{ width: photo.width, height: photo.height }} alt={photo.name} showToggle={false} />
        <div className="stack">
          {photo.questions.length === 0 ? <p className="text-2">No questions yet. Add one below and give the answer you would expect a careful inspector to give.</p> : (
            <div className="stack-sm">
              {photo.questions.map((q) => (
                <div key={q.id} className="photo-q">
                  <div className="grow stack-xs">
                    <span>{q.question}</span>
                    <span className="small muted">Right answer: <strong className="text">{photoAnswer(q)}</strong></span>
                    <span><QuestionState q={q} /></span>
                  </div>
                  {editable && <Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove question" loading={busy === q.id} onClick={() => removeQ(q)} />}
                </div>
              ))}
            </div>
          )}
          {editable && (full ? <p className="small muted">This photo has as many questions as it can hold.</p> : <AddQuestion photo={photo} rules={data.rules} onAdded={reload} />)}
        </div>
      </div>
      <Confirm open={confirm} title="Remove this photo?" confirmLabel="Remove" tone="danger" busy={busy === 'photo'} onClose={() => setConfirm(false)} onConfirm={removePhoto}>
        The photo and its questions will be removed from this test.
      </Confirm>
    </Modal>
  );
}

export default function PhotoBoard({ s, data, reload }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(null);
  const editable = can('build') && !s.locked;
  const photos = data.photos;
  const qs = photos.flatMap((p) => p.questions);
  const count = (st) => qs.filter((q) => q.status === st).length;
  const current = photos.find((p) => p.id === open);
  return (
    <div className="stack-lg">
      <div className="grid grid-4" data-reveal-stagger>
        <Metric label="Photos" value={photos.length} sub={`Up to ${data.limit}`} />
        <Metric label="Questions" value={qs.length} sub={`Up to ${data.max_questions} on each photo`} />
        <Metric label="Confirmed answers" value={count('valid')} sub="Models are tested on these" tone={count('valid') ? 'ok' : undefined} />
        <Metric label="Waiting for a second look" value={count('pending')} sub="A colleague confirms each answer" tone={count('pending') ? 'warn' : undefined} />
      </div>
      {editable && <Uploader suiteId={s.id} onDone={reload} left={data.limit - photos.length} />}
      {s.locked && <Alert>This test is locked, so its photos and answers stay exactly as they were when models were measured on it.</Alert>}
      {photos.length === 0 ? (
        <Empty art="empty-data" title="No photos yet">{editable ? 'Add a few photos from your own cameras to get started. Ten to twenty is plenty for a first look.' : 'Photos added by your team will appear here.'}</Empty>
      ) : (
        <div className="task-grid">
          {photos.map((p) => {
            const ok = p.questions.filter((q) => q.status === 'valid').length;
            const wait = p.questions.filter((q) => q.status === 'pending').length;
            const aside = p.questions.filter((q) => q.status === 'quarantined').length;
            return (
              <button key={p.id} type="button" className="task-card photo-card" onClick={() => setOpen(p.id)}>
                <div className="thumb"><img src={`${p.image}?w=480`} alt="" loading="lazy" /></div>
                <div className="meta">
                  {p.questions.length === 0 ? <Badge tone="outline"><ImagePlus size={12} />Needs a question</Badge> : <Badge>{p.questions.length} {p.questions.length === 1 ? 'question' : 'questions'}</Badge>}
                  {ok > 0 && <Badge tone="ok"><Check size={12} />{ok} confirmed</Badge>}
                  {wait > 0 && <Badge tone="warn"><Clock size={12} />{wait} waiting</Badge>}
                  {aside > 0 && <Badge tone="danger"><Flag size={12} />{aside} set aside</Badge>}
                </div>
                <div className="q"><Camera size={14} style={{ verticalAlign: '-2px', marginRight: 6 }} />{p.name}</div>
              </button>
            );
          })}
        </div>
      )}
      {current && <PhotoDetail photo={current} data={data} editable={editable} onClose={() => setOpen(null)} reload={reload} />}
    </div>
  );
}
