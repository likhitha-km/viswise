import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Braces, ChevronDown, Download, FileSpreadsheet, Link2, Link2Off, Pencil, Printer, SlidersHorizontal, Trash2 } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import ReportBody from '../components/ReportBody.jsx';
import ReportCustomise from '../components/ReportCustomise.jsx';
import { Button, Confirm, CopyField, Dropdown, ErrorState, Modal, PageLoading, useAction } from '../components/ui.jsx';

export function DownloadMenu({ base }) {
  return (
    <Dropdown label="Download report" trigger={(p) => <Button icon={Download} onClick={p.toggle} aria-expanded={p['aria-expanded']} aria-haspopup="menu">Download<ChevronDown size={15} /></Button>}>
      <button type="button" className="menu-item" onClick={() => window.print()}><Printer size={16} />PDF (print or save)</button>
      <a className="menu-item" href={`${base}?fmt=csv`} download><FileSpreadsheet size={16} />Spreadsheet (CSV)</a>
      <a className="menu-item" href={`${base}?fmt=json`} download><Braces size={16} />Data (JSON)</a>
    </Dropdown>
  );
}

export default function Report() {
  const { id } = useParams();
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const { data, error, reload, setData } = useApi(`/api/reports/${id}`);
  const [busy, run] = useAction();
  const [link, setLink] = useState(null);
  const [edit, setEdit] = useState(null);
  const [del, setDel] = useState(false);
  const [params, setParams] = useSearchParams();
  const [custom, setCustom] = useState(params.get('customise') === '1');
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data || !cat) return <PageLoading />;
  return (
    <>
      <div className="spread no-print" style={{ maxWidth: 980, margin: '0 auto 20px' }}>
        <Button variant="ghost" onClick={() => nav('/reports')}>All reports</Button>
        <div className="row-sm">
          {can('share') && <Button icon={SlidersHorizontal} onClick={() => setCustom(true)}>Customise</Button>}
          <DownloadMenu base={`/api/reports/${id}/export`} />
          {can('share') && <Button icon={Pencil} onClick={() => setEdit({ title: data.title, narrative: data.narrative })}>Edit</Button>}
          {can('share') && (data.shared
            ? <Button icon={Link2Off} loading={busy === 'un'} onClick={() => run('un', async () => { await api.del(`/api/reports/${id}/share`); setData({ ...data, shared: false }); setLink(null); }, 'Share link turned off.')}>Turn off link</Button>
            : <Button variant="primary" icon={Link2} loading={busy === 'sh'} onClick={() => run('sh', async () => { const r = await api.post(`/api/reports/${id}/share`); setData({ ...data, shared: true }); setLink(`${window.location.origin}${r.path}`); })}>Share</Button>)}
          {can('share') && <Button variant="ghost" icon={Trash2} aria-label="Delete report" onClick={() => setDel(true)} />}
        </div>
      </div>
      {data.shared && can('share') && !link && (
        <div className="no-print" style={{ maxWidth: 980, margin: '0 auto 20px' }}>
          <div className="alert"><Link2 size={18} /><div className="grow">This report has an active share link. For safety the link is shown only once. Create a new one to copy it again; the old one stops working.</div>
            <Button size="sm" onClick={() => run('sh', async () => { const r = await api.post(`/api/reports/${id}/share`); setLink(`${window.location.origin}${r.path}`); })}>New link</Button></div>
        </div>
      )}
      <ReportBody report={data} cat={cat} imageBase="/api/images/" />
      <Modal open={!!link} onClose={() => setLink(null)} title="Share this report" footer={<Button variant="dark" onClick={() => setLink(null)}>Done</Button>}>
        <div className="stack">
          <p className="text-2">Anyone with this link can read the report without signing in. They cannot see anything else in your workspace.</p>
          <CopyField value={link || ''} />
          <p className="small muted">Copy it now. You can turn the link off at any time.</p>
        </div>
      </Modal>
      <Modal open={!!edit} onClose={() => setEdit(null)} title="Edit report" wide
        footer={<><Button onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" loading={busy === 'ed'} onClick={() => run('ed', async () => { setData({ ...data, ...(await api.patch(`/api/reports/${id}`, edit)) }); setEdit(null); }, 'Report updated.')}>Save</Button></>}>
        {edit && (
          <div className="stack">
            <div className="field"><label htmlFor="r-t">Title</label><input id="r-t" className="input" value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></div>
            <div className="field"><label htmlFor="r-n">Summary</label><textarea id="r-n" className="textarea" rows={10} value={edit.narrative} onChange={(e) => setEdit({ ...edit, narrative: e.target.value })} /></div>
            <p className="small muted">Results and examples cannot be edited. They are frozen from the evaluation.</p>
          </div>
        )}
      </Modal>
      {custom && <ReportCustomise report={data} onClose={() => { setCustom(false); if (params.get('customise')) setParams({}, { replace: true }); }} onSaved={(r) => { setData({ ...data, ...r }); setCustom(false); setParams({}, { replace: true }); }} />}
      <Confirm open={del} title="Delete this report?" confirmLabel="Delete" tone="danger" busy={busy === 'del'} onClose={() => setDel(false)}
        onConfirm={() => run('del', async () => { await api.del(`/api/reports/${id}`); nav('/reports'); }, 'Report deleted.')}>Any share link stops working. The evaluation is not affected.</Confirm>
    </>
  );
}
