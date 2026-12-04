import { useMemo, useState } from 'react';
import { Cloud, ListPlus, Pencil, Plus, Server, Trash2 } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { Alert, Badge, Button, Confirm, Empty, Field, Modal, Seg, useAction, useToast } from './ui.jsx';

const AUTH_OPTIONS = [
  { value: 'bearer', label: 'Standard' },
  { value: 'api-key', label: 'Azure style' },
  { value: 'none', label: 'No key' },
];
const AUTH_HINT = {
  bearer: 'Sent the usual way. Right for almost every service.',
  'api-key': 'Sent in an api-key header, as Azure OpenAI expects.',
  none: 'For a model running on your own machine or network without a key.',
};

function ConnectModal({ presets, editing, onClose, onDone }) {
  const toast = useToast();
  const [preset, setPreset] = useState(editing?.preset || 'openai');
  const p = presets.find((x) => x.id === preset) || presets[0];
  const [name, setName] = useState(editing?.name || '');
  const [url, setUrl] = useState(editing?.base_url || p.base_url);
  const [auth, setAuth] = useState(editing?.auth || p.auth);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const choose = (id) => { const x = presets.find((y) => y.id === id); setPreset(id); setUrl(x.base_url); setAuth(x.auth); };
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const r = editing
        ? await api.patch(`/api/endpoints/${editing.id}`, { name: name.trim() || editing.name, base_url: url, auth, ...(key ? { key } : {}) })
        : await api.post('/api/endpoints', { preset, name, base_url: url, auth, key });
      toast.ok(r.message || 'Saved.');
      onDone(r);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const needsKey = auth !== 'none' && !editing;
  return (
    <Modal open onClose={onClose} title={editing ? `Edit ${editing.name}` : 'Connect another model service'}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={url.trim().length < 8 || (needsKey && key.trim().length < 4)} onClick={save}>{editing ? 'Save' : 'Connect'}</Button></>}>
      <div className="stack">
        {!editing && (
          <Field label="Service" htmlFor="ep-preset">
            <select id="ep-preset" className="select" value={preset} onChange={(e) => choose(e.target.value)}>
              {presets.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </Field>
        )}
        <Field label="Name shown in Viswise" htmlFor="ep-name"><input id="ep-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={editing?.name || p.name} maxLength={80} /></Field>
        <Field label="Address" htmlFor="ep-url" hint={preset === 'azure' ? 'Replace YOUR-RESOURCE with your Azure resource name.' : 'Where the service accepts requests. Filled in for you; change it only if your provider gave you another.'}>
          <input id="ep-url" className="input mono" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-service.example.com/v1/" />
        </Field>
        <div className="stack-sm">
          <span className="label">Key</span>
          <Seg label="How the key is sent" value={auth} onChange={setAuth} options={AUTH_OPTIONS} />
          <span className="small muted">{AUTH_HINT[auth]}</span>
        </div>
        {auth !== 'none' && (
          <Field htmlFor="ep-key" hint="Stored encrypted. It is never shown again, only its last four characters.">
            <input id="ep-key" className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={editing ? `Leave empty to keep the key ending ${editing.hint}` : 'Your key for this service'} aria-label="Key" />
          </Field>
        )}
        {err && <Alert tone="danger">{err}</Alert>}
      </div>
    </Modal>
  );
}

function PickModels({ ep, initial, onClose, onDone }) {
  const toast = useToast();
  const { data } = useApi(initial ? null : `/api/endpoints/${ep.id}/available`);
  const list = initial || data?.models;
  const [picked, setPicked] = useState({});
  const [q, setQ] = useState('');
  const [manual, setManual] = useState('');
  const [manualKind, setManualKind] = useState('vision');
  const [pin, setPin] = useState('');
  const [pout, setPout] = useState('');
  const [busy, setBusy] = useState(false);
  const shown = useMemo(() => (list || []).filter((m) => m.model_id.toLowerCase().includes(q.toLowerCase())).slice(0, 120), [list, q]);
  const chosen = [...Object.entries(picked).filter(([, k]) => k).map(([id, kind]) => ({ model_id: id, kind })),
    ...(manual.trim() ? [{ model_id: manual.trim(), kind: manualKind }] : [])];
  const add = async () => {
    setBusy(true);
    try {
      const r = await api.post(`/api/endpoints/${ep.id}/models`, { models: chosen, ...(pin !== '' ? { price_in: Number(pin) } : {}), ...(pout !== '' ? { price_out: Number(pout) } : {}) });
      toast.ok(r.message); onDone();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} wide title={`Add models from ${ep.name}`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={Plus} loading={busy} disabled={!chosen.length} onClick={add}>Add {chosen.length || ''} {chosen.length === 1 ? 'model' : 'models'}</Button></>}>
      <div className="stack">
        {list === undefined ? <p className="muted">Asking the service for its models…</p> : list.length === 0 ? (
          <Alert>This service did not list any models. Add one by its exact name below.</Alert>
        ) : (
          <>
            <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${list.length} models`} aria-label="Search models" />
            <div className="pick-list">
              {shown.map((m) => (
                <label key={m.model_id} className={`pick-row ${m.added ? 'off' : ''}`}>
                  <input type="checkbox" disabled={m.added} checked={!!picked[m.model_id]} onChange={(e) => setPicked({ ...picked, [m.model_id]: e.target.checked ? m.kind : null })} />
                  <span className="grow mono small">{m.model_id}</span>
                  {m.added ? <Badge tone="outline">Added</Badge> : <Badge tone={m.kind === 'vision' ? 'ok' : ''}>{m.kind === 'vision' ? 'Reads images' : 'Text only'}</Badge>}
                </label>
              ))}
            </div>
            <p className="tiny muted">Whether a model reads images is a best guess from its name. Checking a model confirms it.</p>
          </>
        )}
        <div className="grid grid-2" style={{ gap: 12 }}>
          <Field label="Or add by exact name" htmlFor="pm-name"><input id="pm-name" className="input mono" value={manual} onChange={(e) => setManual(e.target.value)} placeholder="model-name" /></Field>
          <Field label="It can"><Seg label="Model kind" value={manualKind} onChange={setManualKind} options={[{ value: 'vision', label: 'Read images' }, { value: 'text', label: 'Text only' }]} /></Field>
        </div>
        <div className="grid grid-2" style={{ gap: 12 }}>
          <Field label="Price per million input tokens (optional)" htmlFor="pm-pin" hint="Used for cost estimates and the spending limit."><input id="pm-pin" className="input" type="number" min={0} step="0.01" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="$" /></Field>
          <Field label="Price per million output tokens (optional)" htmlFor="pm-pout"><input id="pm-pout" className="input" type="number" min={0} step="0.01" value={pout} onChange={(e) => setPout(e.target.value)} placeholder="$" /></Field>
        </div>
      </div>
    </Modal>
  );
}

export default function Endpoints({ onChange }) {
  const { can } = useAuth();
  const { data, reload } = useApi('/api/endpoints');
  const [busy, run] = useAction();
  const [connect, setConnect] = useState(false);
  const [edit, setEdit] = useState(null);
  const [pick, setPick] = useState(null); // { ep, initial }
  const [remove, setRemove] = useState(null);
  if (!data) return null;
  if (!can('models') && data.endpoints.length === 0) return null; // nothing a viewer can act on
  const refresh = () => { reload(); onChange(); };
  return (
    <section className="card">
      <header className="card-head">
        <h3><span className="card-icon"><Cloud size={16} /></span>Other model services</h3>
        {can('models') && <Button size="sm" icon={Plus} onClick={() => setConnect(true)}>Connect a service</Button>}
      </header>
      {data.endpoints.length === 0 ? (
        <div className="card-body"><Empty art={null} title="Only Nebius AI Factory so far">
          {can('models') ? 'Connect OpenAI, Anthropic, Google Gemini, Azure, Together, Groq, OpenRouter, a model on your own server, or any other service that speaks the OpenAI format. Its models are tested side by side with the rest.' : 'An owner can connect other services, such as OpenAI, Anthropic or a model on your own server.'}
        </Empty></div>
      ) : (
        <div className="list" style={{ padding: 8 }}>
          {data.endpoints.map((ep) => (
            <div key={ep.id} className="list-item" style={{ alignItems: 'flex-start' }}>
              <span className="round-icon">{ep.preset === 'ollama' || ep.preset === 'vllm' ? <Server size={17} /> : <Cloud size={17} />}</span>
              <div className="grow stack-sm" style={{ gap: 4 }}>
                <div className="row-sm"><strong>{ep.name}</strong><Badge tone={ep.status === 'ready' ? 'ok' : 'danger'}>{ep.status === 'ready' ? 'Connected' : 'Not working'}</Badge><Badge tone="outline">{ep.models} {ep.models === 1 ? 'model' : 'models'}</Badge></div>
                <span className="tiny muted mono">{ep.base_url}{ep.hint ? ` · key ending ${ep.hint}` : ''}</span>
                {ep.detail && <span className="small muted">{ep.detail}</span>}
              </div>
              {can('models') && (
                <div className="row-sm" style={{ flexWrap: 'nowrap' }}>
                  <Button size="sm" icon={ListPlus} onClick={() => setPick({ ep })}>Add models</Button>
                  <Button size="sm" variant="ghost" icon={Pencil} aria-label={`Edit ${ep.name}`} onClick={() => setEdit(ep)} />
                  <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Remove ${ep.name}`} onClick={() => setRemove(ep)} />
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {connect && <ConnectModal presets={data.presets} onClose={() => setConnect(false)} onDone={(r) => { setConnect(false); refresh(); setPick({ ep: r, initial: r.available?.length ? r.available : undefined }); }} />}
      {edit && <ConnectModal presets={data.presets} editing={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); refresh(); }} />}
      {pick && <PickModels ep={pick.ep} initial={pick.initial} onClose={() => setPick(null)} onDone={() => { setPick(null); refresh(); }} />}
      <Confirm open={!!remove} title={`Remove ${remove?.name}?`} confirmLabel="Remove" tone="danger" busy={busy === 'rm'} onClose={() => setRemove(null)}
        onConfirm={() => run('rm', async () => { await api.del(`/api/endpoints/${remove.id}`); setRemove(null); refresh(); }, 'Connection removed.')}>
        Its models leave your list. Models that already have results are kept but turned off, so past evaluations still read correctly.
      </Confirm>
    </section>
  );
}
