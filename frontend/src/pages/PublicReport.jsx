import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api.js';
import { useCatalog } from '../auth.jsx';
import Logo from '../components/Logo.jsx';
import ReportBody from '../components/ReportBody.jsx';
import { DownloadMenu } from './Report.jsx';
import ThemeToggle from '../components/ThemeToggle.jsx';
import { Button, Empty, PageLoading } from '../components/ui.jsx';

export default function PublicReport() {
  const { token } = useParams();
  const cat = useCatalog();
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { api.get(`/api/public/reports/${token}`).then(setData).catch(setErr); }, [token]);
  return (
    <>
      <div className="public-top no-print">
        <Logo to="/welcome" />
        <div className="row-sm"><ThemeToggle />{data && <DownloadMenu base={`/api/public/reports/${token}/export`} />}</div>
      </div>
      <main className="content">
        {err ? <Empty art="empty-review" title="This link is no longer active">Ask the person who shared it for a new link.</Empty>
          : !data || !cat ? <PageLoading /> : <ReportBody report={data} cat={cat} imageBase={`/api/public/reports/${token}/images/`} />}
      </main>
      <footer className="app-foot"><span>Shared from Viswise. Acceptance testing for workplace safety vision.</span></footer>
    </>
  );
}
