import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, Flag, RotateCcw, XCircle } from 'lucide-react';
import { api, useApi } from '../api.js';
import { useAuth, useCatalog } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { photoAnswer } from '../components/PhotoBoard.jsx';
import SceneView from '../components/SceneView.jsx';
import { Alert, Badge, Button, ErrorState, Field, PageLoading, useAction } from '../components/ui.jsx';
import { BAND, COND, TWIN, VIEW, answerText, when } from '../format.js';

const FACTORS = [
  ['question', 'Question type'], ['clutter', 'How busy the scene is'], ['condition', 'Camera condition'], ['tightness', 'How close the call is'], ['subjects', 'People or objects involved'],
];

export default function Task() {
  const { id } = useParams();
  const cat = useCatalog();
  const { can } = useAuth();
  const nav = useNavigate();
  const { data: t, error, reload, setData } = useApi(`/api/tasks/${id}`);
  const [busy, run] = useAction();
  const [note, setNote] = useState('');
  const [flag, setFlag] = useState(false);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!t || !cat) return <PageLoading />;
  const review = (verdict) => run('rev', async () => { const r = await api.post(`/api/tasks/${id}/review`, { verdict, note }); setFlag(false); setNote(''); reload(); return r; }, verdict === 'confirm' ? 'Confirmed.' : 'Flagged and set aside.');
  const failed = Object.entries(t.gates || {}).filter(([, g]) => !g.ok);
  const photo = t.view === 'photo';
  const STATUS = photo ? { valid: ['ok', 'Confirmed answer'], pending: ['warn', 'Waiting for a second look'], quarantined: ['danger', 'Set aside'] }
    : { valid: ['ok', 'Passed the quality gate'], quarantined: ['danger', 'Set aside'], pending: ['warn', 'Being checked'] };
  const [tone, statusLabel] = STATUS[t.status] || STATUS.quarantined;
  const GATE_NAMES = { answer: 'Answer confirmed by a second person', review: 'Reviewer' };
  return (
    <>
      <PageHead crumbs={[{ label: 'Tests', to: '/tests' }, { label: t.suite.name, to: `/tests/${t.suite.id}?tab=tasks` }, { label: t.code }]} title={cat.categories[t.category]?.name}
        actions={<>
          <Button icon={ArrowLeft} disabled={!t.prev} onClick={() => nav(`/tasks/${t.prev}`)} aria-label="Previous task">Previous</Button>
          <Button iconRight={ArrowRight} disabled={!t.next} onClick={() => nav(`/tasks/${t.next}`)} aria-label="Next task">Next</Button>
        </>}>
        <span className="row-sm" style={{ display: 'inline-flex' }}>
          <Badge tone={tone}>{statusLabel}</Badge>
          <Badge tone="outline">{VIEW[t.view]}</Badge>{!photo && <><Badge tone="outline">{COND[t.condition]}</Badge><Badge tone="outline">{BAND[t.band]}</Badge></>}
          {t.twin_kind && t.twin_kind !== 'base' && <Badge tone="yellow">{TWIN[t.twin_kind]}</Badge>}
        </span>
      </PageHead>
      <div className="split-wide">
        <div className="stack-lg">
          <SceneView src={t.image} frame={t.frame} tags={t.tags} evidence={t.evidence} defaultOn alt={`Image for ${t.code}`} />
          {t.twins.length > 0 && (
            <section className="card">
              <header className="card-head"><h3>Twin tasks</h3></header>
              <div className="list" style={{ padding: 8 }}>
                {t.twins.map((p) => (
                  <Link key={p.id} to={`/tasks/${p.id}`} className="list-item">
                    <span className="grow"><strong>{p.relation === 'original' ? 'The original task' : TWIN[p.relation]}</strong><br />
                      <span className="small muted">{VIEW[p.view]} · {COND[p.condition]} · answer: {answerText(t.answer_type, p.answer, cat.rules)}</span></span>
                    <ArrowRight size={16} />
                  </Link>
                ))}
              </div>
              <div className="card-body" style={{ paddingTop: 0 }}><p className="small muted">
                {t.twin_kind === 'threshold' || t.twins.some((p) => p.relation === 'threshold') ? 'In a threshold twin one worker is moved just across the limit, so the right answer flips. A model that understands the rule changes its answer too.'
                  : 'The scene is the same, so the right answer is the same. A reliable model gives the same answer on both.'}
              </p></div>
            </section>
          )}
        </div>
        <div className="stack-lg">
          <section className="card card-pad stack">
            <span className="eyebrow">{t.code}</span>
            <p style={{ fontSize: 17 }}>{t.question}</p>
            <div className="answer-box"><div className="lbl">{photo ? 'Right answer, given by your team' : 'Reference answer'}</div><div className="val">{photo ? photoAnswer({ ...t, kind: t.meta?.photo_kind }) : answerText(t.answer_type, t.answer, cat.rules)}</div></div>
            {t.rules?.length > 0 && <div className="chips">{t.rules.map((r) => <Badge key={r}>{cat.rules[r]?.name}</Badge>)}</div>}
          </section>
          <section className="card">
            <header className="card-head"><h3>{photo ? 'Checks' : 'Quality checks'}</h3>{failed.length === 0 ? <Badge tone="ok">All passed</Badge> : <Badge tone="danger">{failed.length} failed</Badge>}</header>
            <div className="card-body" style={{ paddingTop: 8 }}>
              {Object.entries(t.gates || {}).map(([g, v]) => (
                <div className="gate-row" key={g}>
                  {v.ok ? <Check size={18} className="ok-ico" /> : <XCircle size={18} className="bad-ico" />}
                  <div><strong className="small">{cat.gates[g]?.name || GATE_NAMES[g] || 'Reviewer'}</strong>{(!v.ok || v.detail) && <div className="small muted">{v.detail}</div>}</div>
                </div>
              ))}
            </div>
          </section>
          {!photo && <section className="card card-pad">
            <h3 style={{ marginBottom: 14 }}>Why it is {BAND[t.band].toLowerCase()}</h3>
            <div className="stack-sm">
              {FACTORS.map(([k, label]) => (
                <div key={k} className="bar-row" style={{ gridTemplateColumns: 'minmax(120px, 190px) 1fr 40px' }}>
                  <span className="small">{label}</span>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${(t.difficulty_factors?.[k] || 0) * 100}%` }} /></div>
                  <span className="small num" style={{ textAlign: 'right' }}>{Math.round((t.difficulty_factors?.[k] || 0) * 100)}</span>
                </div>
              ))}
              {t.difficulty_factors?.trap && <Badge tone="warn">Includes a trap answer</Badge>}
            </div>
          </section>}
          {can('review') && !t.suite.locked && (
            <section className="card card-pad stack">
              <h3>Your review</h3>
              {t.review === 'unreviewed' ? (
                <>
                  {flag && <Field label="What is wrong?" htmlFor="note"><textarea id="note" className="textarea" value={note} onChange={(e) => setNote(e.target.value)} autoFocus /></Field>}
                  <div className="row">
                    {!flag ? (<><Button variant="dark" icon={Check} loading={busy === 'rev'} onClick={() => review('confirm')}>Confirm</Button><Button icon={Flag} onClick={() => setFlag(true)}>Flag a problem</Button></>)
                      : (<><Button variant="danger" icon={Flag} loading={busy === 'rev'} disabled={!note.trim()} onClick={() => review('flag')}>Flag and set aside</Button><Button variant="ghost" onClick={() => setFlag(false)}>Cancel</Button></>)}
                  </div>
                </>
              ) : (
                <div className="row">
                  <Badge tone={t.review === 'confirmed' ? 'ok' : 'danger'}>{t.review === 'confirmed' ? 'Confirmed' : 'Flagged'}</Badge>
                  <Button size="sm" icon={RotateCcw} loading={busy === 'restore'} onClick={() => run('restore', async () => { setData({ ...t, ...(await api.post(`/api/tasks/${id}/restore`)) }); reload(); }, 'Review cleared.')}>Clear review</Button>
                </div>
              )}
              {t.reviews.length > 0 && <div className="stack-sm">{t.reviews.map((r, i) => <div key={i} className="small muted">{r.verdict === 'confirm' ? 'Confirmed' : 'Flagged'} {when(r.at)}{r.note && `: ${r.note}`}</div>)}</div>}
            </section>
          )}
          {t.suite.locked && <Alert>This test is locked, so its tasks can no longer change.</Alert>}
        </div>
      </div>
    </>
  );
}
