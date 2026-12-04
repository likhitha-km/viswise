import { useState } from 'react';
import { CheckCircle2, Cpu, KeyRound, Plug, Plus, RefreshCw, Stethoscope, Unplug } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Alert, Badge, Button, Confirm, Empty, ErrorState, Field, Modal, PageLoading, Switch, useAction } from '../components/ui.jsx';
import { when } from '../format.js';
import Endpoints from '../components/Endpoints.jsx';

function ModelRow({ m, onChange }) {
  const { can } = useAuth();
  const [busy, run] = useAction();
  const status = { ready: ['ok', 'Ready'], failed: ['danger', 'Not working'], unchecked: ['', 'Not checked yet'] }[m.status] || ['', m.status];
  return (
    <div className="list-item" style={{ alignItems: 'flex-start' }}>
      <span className="round-icon"><Cpu size={17} /></span>
      <div className="grow stack-sm" style={{ gap: 4 }}>
        <div className="row-sm"><strong>{m.name}</strong><Badge tone={status[0]}>{status[1]}</Badge>{m.remote && <Badge tone="outline">{m.source}</Badge>}</div>
        {m.remote && <span className="tiny muted mono">{m.model_id}</span>}
        {m.detail && <span className="small muted">{m.detail}</span>}
        {m.remote && <span className="tiny muted">{m.price_in === 0 && m.price_out === 0 ? 'No price set, so it counts as free' : <>About ${(((1450 * m.price_in + 3200 * m.price_out) / 1e6) * 100).toFixed(2)} per 100 tasks{m.last_checked ? ` · checked ${when(m.last_checked)}` : ''}</>}</span>}
      </div>
      {can('models') && (
        <div className="row-sm" style={{ flexWrap: 'nowrap' }}>
          {(m.remote || m.model_id === 'text_only') && (
            <Button size="sm" icon={Stethoscope} loading={busy === 'chk'} onClick={() => run('chk', async () => { const r = await api.post(`/api/models/${m.id}/check`); onChange(); return r; }, (r) => r.message)}>Check</Button>
          )}
          <Switch checked={m.enabled} label={m.enabled ? `Hide ${m.name}` : `Show ${m.name}`} onChange={(v) => run('en', async () => { await api.patch(`/api/models/${m.id}`, { enabled: v }); onChange(); })} />
        </div>
      )}
    </div>
  );
}

export default function Models() {
  const { can } = useAuth();
  const { data, error, reload } = useApi('/api/models');
  const [busy, run] = useAction();
  const [key, setKey] = useState('');
  const [keyErr, setKeyErr] = useState(null);
  const [add, setAdd] = useState(false);
  const [newId, setNewId] = useState('');
  const [confirmRemove, setConfirmRemove] = useState(false);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <PageLoading />;
  const conn = data.connection;
  const vision = data.models.filter((m) => m.remote && m.kind === 'vision');
  const text = data.models.filter((m) => m.remote && m.kind === 'text');
  const refs = data.models.filter((m) => m.provider === 'baseline');
  const connect = async () => {
    setKeyErr(null);
    await run('key', async () => {
      try { const r = await api.put('/api/workspace/connection', { key }); setKey(''); reload(); return r; } catch (e) { setKeyErr(e.message); throw e; }
    }, (r) => r.message);
  };
  return (
    <>
      <PageHead title="Models" actions={can('models') && conn.connected && <>
        <Button icon={Plus} onClick={() => setAdd(true)}>Add from Nebius by name</Button>
        <Button variant="primary" icon={RefreshCw} loading={busy === 'disc'} onClick={() => run('disc', async () => { const r = await api.post('/api/models/discover'); reload(); return r; }, (r) => r.message)}>Find new models</Button>
      </>}>
        Vision models are reached through Nebius AI Factory or any other service you connect. Reference models need no connection and show the floor any useful model must clear.
      </PageHead>
      <div className="stack-lg">
        <section className={`card card-pad card-accent ${conn.connected ? 'ok' : 'warn'}`} data-reveal>
          <div className="spread" style={{ alignItems: 'flex-start' }}>
            <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
              <span className="round-icon lg">{conn.connected ? <Plug size={20} /> : <KeyRound size={20} />}</span>
              <div>
                <h3 className="serif">{conn.connected ? 'Connected to Nebius AI Factory' : 'Connect Nebius AI Factory'}</h3>
                <p className="small muted" style={{ marginTop: 4 }}>
                  {conn.connected ? `Key ending ${conn.hint}${conn.source === 'server' ? ', provided by your administrator' : ''}${conn.updated_at ? `, saved ${when(conn.updated_at)}` : ''}. It is stored encrypted and never shown again.`
                    : 'Paste your Nebius AI Factory key to test real vision models. It is stored encrypted and only owners can change it.'}
                </p>
              </div>
            </div>
            {conn.connected && conn.source === 'workspace' && can('models') && <Button size="sm" variant="ghost" icon={Unplug} onClick={() => setConfirmRemove(true)}>Disconnect</Button>}
          </div>
          {can('models') && (
            <div className="row" style={{ marginTop: 18, alignItems: 'flex-start' }}>
              <div className="grow" style={{ minWidth: 260 }}>
                <Field htmlFor="nb-key" error={keyErr}>
                  <input id="nb-key" className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={conn.connected ? 'Replace with a new key' : 'Your Nebius AI Factory key'} aria-label="Nebius AI Factory key" />
                </Field>
              </div>
              <Button variant={conn.connected ? 'dark' : 'primary'} loading={busy === 'key'} disabled={key.trim().length < 8} onClick={connect}>{conn.connected ? 'Replace key' : 'Connect'}</Button>
            </div>
          )}
          {!can('models') && !conn.connected && <div style={{ marginTop: 14 }}><Alert>Ask a workspace owner to connect Nebius AI Factory.</Alert></div>}
        </section>

        <Endpoints onChange={reload} />

        <section className="card">
          <header className="card-head"><h3><span className="card-icon"><Cpu size={16} /></span>Vision models</h3><span className="small muted">{vision.filter((m) => m.status === 'ready').length} ready</span></header>
          {vision.length === 0 ? <div className="card-body"><Empty art={null} title={conn.connected || data.models.some((x) => x.remote) ? 'No vision models found yet' : 'Nothing connected yet'}>{conn.connected ? 'Use Find new models, or add a model by its name.' : 'Connect Nebius AI Factory or another service to see the vision models you can test.'}</Empty></div>
            : <div className="list" style={{ padding: 8 }}>{vision.map((m) => <ModelRow key={m.id} m={m} onChange={reload} />)}</div>}
        </section>

        {text.length > 0 && (
          <section className="card">
            <header className="card-head"><h3><span className="card-icon"><Cpu size={16} /></span>Language models</h3><span className="small muted">Used to find questions that can be answered without the image</span></header>
            <div className="list" style={{ padding: 8 }}>{text.slice(0, 8).map((m) => <ModelRow key={m.id} m={m} onChange={reload} />)}</div>
          </section>
        )}

        <section className="card">
          <header className="card-head"><h3><span className="card-icon"><CheckCircle2 size={16} /></span>Reference models</h3><span className="small muted">Always available</span></header>
          <div className="list" style={{ padding: 8 }}>{refs.map((m) => <ModelRow key={m.id} m={m} onChange={reload} />)}</div>
        </section>
      </div>
      <Modal open={add} onClose={() => setAdd(false)} title="Add a model by name"
        footer={<><Button onClick={() => setAdd(false)}>Cancel</Button><Button variant="primary" loading={busy === 'add'} disabled={newId.trim().length < 3}
          onClick={() => run('add', async () => { await api.post('/api/models', { model_id: newId.trim() }); setAdd(false); setNewId(''); reload(); }, 'Model added. Check it to make sure it works.')}>Add model</Button></>}>
        <Field label="Model name on Nebius AI Factory" htmlFor="m-id" hint="As shown in the Nebius AI Factory catalogue, for example Qwen/Qwen2.5-VL-72B-Instruct.">
          <input id="m-id" className="input mono" value={newId} onChange={(e) => setNewId(e.target.value)} autoFocus />
        </Field>
      </Modal>
      <Confirm open={confirmRemove} title="Disconnect Nebius AI Factory?" confirmLabel="Disconnect" tone="danger" busy={busy === 'rm'} onClose={() => setConfirmRemove(false)}
        onConfirm={() => run('rm', async () => { await api.del('/api/workspace/connection'); setConfirmRemove(false); reload(); }, 'Disconnected.')}>
        Running evaluations will stop reaching models. Finished results are kept.
      </Confirm>
    </>
  );
}
