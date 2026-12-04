import { Link } from 'react-router-dom';
import { FileText, Link2 } from 'lucide-react';
import { useApi } from '../api.js';
import { PageHead } from '../components/Layout.jsx';
import { Badge, Empty, ErrorState, SkeletonCards } from '../components/ui.jsx';
import { VERDICT, when } from '../format.js';

export default function Reports() {
  const { data, error, reload } = useApi('/api/reports');
  return (
    <>
      <PageHead title="Reports">Frozen, printable summaries of an evaluation. Share one with a private link; turn the link off at any time.</PageHead>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <SkeletonCards /> : data.length === 0 ? (
        <Empty art="empty-review" title="No reports yet" action={<Link to="/evaluations" className="btn btn-primary">Open an evaluation</Link>}>Create a report from any finished evaluation.</Empty>
      ) : (
        <div className="grid grid-3" data-reveal-stagger>
          {data.map((r) => (
            <Link key={r.id} to={`/reports/${r.id}`} className="card card-pad stack" style={{ gap: 12 }}>
              <div className="spread"><span className="round-icon"><FileText size={18} /></span>{r.shared && <Badge tone="yellow"><Link2 size={12} />Shared</Badge>}</div>
              <h3 className="serif">{r.title}</h3>
              <p className="small muted">{r.suite}</p>
              <div className="row-sm">{r.verdicts.length ? r.verdicts.map((v) => <span key={v.name} className={`vbadge ${v.verdict}`}>{v.name}: {VERDICT[v.verdict]}</span>) : <span className="small muted">Reference models only</span>}</div>
              <span className="tiny muted">Created {when(r.created_at)}</span>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
