import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera, Check, Minus, X } from 'lucide-react';
import { useApi } from '../api.js';
import { VERDICT, pct } from '../format.js';
import { Alert, Badge, Empty, Metric } from './ui.jsx';

const STATUS = {
  agree: ['ok', 'Rankings agree'],
  mostly: ['ok', 'Rankings mostly agree'],
  disagree: ['danger', 'Rankings differ'],
  unclear: ['warn', 'Too close to call'],
  not_enough: ['', 'Not enough models in common'],
  too_few_photos: ['', 'Too few photo answers'],
};

const pts = (v) => (v == null ? '–' : `${v > 0 ? '+' : ''}${Math.round(v * 100)} pts`);

export default function Realism({ id }) {
  const [other, setOther] = useState('');
  const { data } = useApi(`/api/evaluations/${id}/realism${other ? `?other=${other}` : ''}`);
  if (!data) return null;
  const photoSide = data.kind === 'photos';
  if (!data.candidates.length) {
    return (
      <Empty art="empty-data" title={photoSide ? 'Compare with a generated test' : 'Check against your own site photos'}>
        {photoSide
          ? 'Run some of the same models on a generated test. This page then shows whether the generated test ranks them the way these photos do.'
          : <>Generated scenes are exact, but they are not your site. Make a <Link to="/tests">photo test</Link> from your own camera images and run some of the same models on it. This page then shows whether the two tests rank the models the same way, so you know how far to trust generated results.</>}
      </Empty>
    );
  }
  const r = data.result;
  const [tone, label] = STATUS[r?.status] || STATUS.not_enough;
  const names = Object.fromEntries((r?.models || []).map((m) => [m.id, m.name]));
  return (
    <div className="stack-lg">
      <div className="spread" style={{ gap: 12, flexWrap: 'wrap' }}>
        <span className="small muted">{photoSide ? 'Compared with the generated test run' : 'Compared with the photo test run'}</span>
        <select className="select" style={{ width: 'auto', maxWidth: 520 }} aria-label="Run to compare with" value={data.other?.id || ''} onChange={(e) => setOther(e.target.value)}>
          {data.candidates.map((c) => <option key={c.id} value={c.id}>{c.name} · {c.shared} {c.shared === 1 ? 'model' : 'models'} in common{c.same_site ? ' · same kind of site' : ''}</option>)}
        </select>
      </div>
      {r && (
        <>
          <section className="card card-pad stack">
            <div className="row-sm"><Camera size={20} /><Badge tone={tone}>{label}</Badge>{r.limited && r.status !== 'too_few_photos' && <Badge tone="outline">Early evidence</Badge>}</div>
            <p style={{ fontSize: 16.5, lineHeight: 1.6 }}>{r.headline}</p>
            {r.limited && r.status !== 'too_few_photos' && <p className="small muted">The photo test has {r.photo_tasks} checked {r.photo_tasks === 1 ? 'question' : 'questions'}. With fewer than 30, small differences can be luck; add more photos to firm this up.</p>}
            {data.other && !data.other.same_site && <p className="small muted">The two tests use different rulebooks, so some hazards appear in only one of them. A test of the same kind of site gives a fairer comparison.</p>}
          </section>
          <div className="grid grid-4" data-reveal-stagger>
            <Metric label="Model pairs in the same order" value={r.decided ? `${r.same} of ${r.decided}` : '–'} sub={r.pairs.length > r.decided ? `${r.pairs.length - r.decided} too close to call` : null} />
            <Metric label="Rank agreement" value={r.tau == null || r.status === 'too_few_photos' ? '–' : r.tau.toFixed(2)} sub="1 is the same order, −1 the reverse" />
            <Metric label="Photo scores compared with generated" value={pts(r.offset)} sub="Average across models" />
            <Metric label="Same verdict on both" value={`${r.verdicts_match} of ${r.models.length}`} />
          </div>
          <section className="card">
            <header className="card-head"><h3>Each model on both tests</h3></header>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Model</th><th className="r">Right on generated</th><th className="r">Right on photos</th><th className="r">Difference</th><th className="r">Hazards caught, generated</th><th className="r">Hazards caught, photos</th><th>Verdict, generated</th><th>Verdict, photos</th></tr></thead>
                <tbody>
                  {r.models.map((m) => (
                    <tr key={m.id}>
                      <td>{m.name}</td>
                      <td className="r num">{pct(m.generated)}<span className="tiny muted"> of {m.generated_n}</span></td>
                      <td className="r num">{pct(m.photos)}<span className="tiny muted"> of {m.photos_n}</span></td>
                      <td className="r num">{pts(m.gap)}</td>
                      <td className="r num">{pct(m.generated_hazards)}</td><td className="r num">{pct(m.photos_hazards)}</td>
                      <td><span className={`vbadge ${m.generated_verdict}`}>{VERDICT[m.generated_verdict]}</span></td>
                      <td><span className={`vbadge ${m.photos_verdict}`}>{VERDICT[m.photos_verdict]}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {r.pairs.length > 0 && (
            <section className="card">
              <header className="card-head"><h3>Which model came out ahead</h3></header>
              <div className="list" style={{ padding: 8 }}>
                {r.pairs.map((p) => (
                  <div key={`${p.a}${p.b}`} className="list-item">
                    <span className="round-icon">{p.state === 'same' ? <Check size={16} /> : p.state === 'different' ? <X size={16} /> : <Minus size={16} />}</span>
                    <div className="grow small">
                      <strong>{names[p.a]}</strong> <span className="muted">and</span> <strong>{names[p.b]}</strong>
                      <div className="muted">{p.state === 'close' ? 'On at least one test the gap is small enough to be chance, so no order is claimed.'
                        : p.state === 'same' ? `${names[p.generated_leader]} is ahead on both.`
                          : `${names[p.generated_leader]} is ahead on generated scenes, ${names[p.photos_leader]} on your photos.`}</div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
          {r.hazards.length > 0 && (
            <section className="card">
              <header className="card-head"><h3>Hazards caught, by hazard</h3><span className="small muted">Average across the models in common</span></header>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Hazard</th><th className="r">Generated</th><th className="r">Photos</th><th className="r">Difference</th><th>What it means</th></tr></thead>
                  <tbody>
                    {r.hazards.map((h) => (
                      <tr key={h.rule}>
                        <td>{h.name}</td><td className="r num">{pct(h.generated)}</td><td className="r num">{pct(h.photos)}<span className="tiny muted"> on {h.photo_examples}</span></td><td className="r num">{pts(h.gap)}</td>
                        <td className="wrap small">{h.flag === 'easier' ? <><Badge tone="warn">Generated looks easier</Badge> Models catch this less often on your photos. Treat generated scores for it as optimistic.</>
                          : h.flag === 'harder' ? <><Badge>Generated looks harder</Badge> Your photos show this hazard more plainly than the generated scenes.</>
                            : <span className="muted">Similar on both</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          <Alert>
            Both tests are scored by the same rules. Generated tests change one thing at a time and can be repeated exactly; your photos show what your cameras really see. When the two agree, generated tests are a reliable way to screen new models before testing them on site.
          </Alert>
        </>
      )}
    </div>
  );
}
