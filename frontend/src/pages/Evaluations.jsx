import { Link, useNavigate } from 'react-router-dom';
import { ClipboardCheck, Plus, UserCheck } from 'lucide-react';
import { useApi } from '../api.js';
import { useAuth } from '../auth.jsx';
import { PageHead } from '../components/Layout.jsx';
import { Badge, Empty, ErrorState, Progress, SkeletonCards } from '../components/ui.jsx';
import { EVAL_STATUS, VERDICT, money, statusTone, when } from '../format.js';

export default function Evaluations() {
  const { can } = useAuth();
  const nav = useNavigate();
  const { data, error, reload } = useApi('/api/evaluations', { poll: (d) => (d.some((e) => ['queued', 'running'].includes(e.status)) ? 2500 : 0) });
  return (
    <>
      <PageHead title="Evaluations" actions={can('build') && <Link to="/evaluations/new" className="btn btn-primary"><Plus size={17} />Start an evaluation</Link>}>
        Each evaluation runs one or more models on a locked test and turns their answers into a verdict against your rulebook.
      </PageHead>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <SkeletonCards n={4} h={120} /> : data.length === 0 ? (
        <Empty art="empty-data" title="No evaluations yet" action={can('build') && <Link to="/evaluations/new" className="btn btn-primary">Start an evaluation</Link>}>
          Pick a test and the models you are considering. Reference models are free and need no connection.
        </Empty>
      ) : (
        <div className="card">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Evaluation</th><th>Test</th><th>Verdicts</th><th>Progress</th><th className="r">Cost</th><th>Started</th></tr></thead>
              <tbody>
                {data.map((e) => (
                  <tr key={e.id} className="click" onClick={() => nav(e.kind === 'inspector' ? `/inspector/${e.id}` : `/evaluations/${e.id}`)}>
                    <td className="wrap">
                      <Link to={e.kind === 'inspector' ? `/inspector/${e.id}` : `/evaluations/${e.id}`} style={{ textDecoration: 'none', fontWeight: 600 }} onClick={(ev) => ev.stopPropagation()}>
                        <span className="row-sm" style={{ flexWrap: 'nowrap' }}>{e.kind === 'inspector' ? <UserCheck size={16} /> : <ClipboardCheck size={16} />}{e.name}</span>
                      </Link>
                    </td>
                    <td className="wrap small">{e.suite_name}</td>
                    <td className="wrap"><div className="stack-sm" style={{ gap: 4 }}>{e.verdicts.filter((v) => v.provider !== 'baseline').slice(0, 4).map((v) => <span key={v.name} className="row-sm" style={{ flexWrap: 'nowrap', gap: 6 }}><span className={`vbadge ${v.verdict}`}>{VERDICT[v.verdict]}</span><span className="tiny muted" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 160 }}>{v.name}</span></span>)}
                      {e.verdicts.filter((v) => v.provider !== 'baseline').length > 4 && <span className="tiny muted">and {e.verdicts.filter((v) => v.provider !== 'baseline').length - 4} more</span>}
                      {e.verdicts.length > 0 && e.verdicts.every((v) => v.provider === 'baseline') && <span className="small muted">Reference only</span>}</div></td>
                    <td style={{ minWidth: 160 }}>
                      {['running', 'queued', 'paused'].includes(e.status) ? <div className="stack-sm"><Progress value={e.total ? e.done / e.total : 0} label="Progress" /><span className="tiny muted">{e.done} of {e.total}</span></div>
                        : <Badge tone={statusTone(e.status)}>{EVAL_STATUS[e.status]}</Badge>}
                    </td>
                    <td className="r num">{money(e.cost_usd)}</td>
                    <td className="small muted">{when(e.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
