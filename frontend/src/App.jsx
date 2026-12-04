import { lazy, Suspense, useEffect } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useAuth } from './auth.jsx';
import Layout from './components/Layout.jsx';
import { PageLoading } from './components/ui.jsx';
import { useRevealObserver } from './hooks/motion.js';

const Landing = lazy(() => import('./pages/Landing.jsx'));
const Auth = lazy(() => import('./pages/Auth.jsx'));
const Home = lazy(() => import('./pages/Home.jsx'));
const Rulebooks = lazy(() => import('./pages/Rulebooks.jsx'));
const RulebookEdit = lazy(() => import('./pages/RulebookEdit.jsx'));
const Suites = lazy(() => import('./pages/Suites.jsx'));
const SuiteNew = lazy(() => import('./pages/SuiteNew.jsx'));
const Suite = lazy(() => import('./pages/Suite.jsx'));
const Task = lazy(() => import('./pages/Task.jsx'));
const Models = lazy(() => import('./pages/Models.jsx'));
const Evaluations = lazy(() => import('./pages/Evaluations.jsx'));
const EvalNew = lazy(() => import('./pages/EvalNew.jsx'));
const Evaluation = lazy(() => import('./pages/Evaluation.jsx'));
const Inspector = lazy(() => import('./pages/Inspector.jsx'));
const Reports = lazy(() => import('./pages/Reports.jsx'));
const Report = lazy(() => import('./pages/Report.jsx'));
const PublicReport = lazy(() => import('./pages/PublicReport.jsx'));
const ActivityPage = lazy(() => import('./pages/Activity.jsx'));
const SettingsPage = lazy(() => import('./pages/Settings.jsx'));
const NotFound = lazy(() => import('./pages/NotFound.jsx'));

const TITLES = [
  [/^\/$/, 'Home'], [/^\/rulebooks/, 'Rulebooks'], [/^\/tests\/new/, 'New test'], [/^\/tests/, 'Tests'], [/^\/tasks/, 'Task'],
  [/^\/models/, 'Models'], [/^\/evaluations\/new/, 'New evaluation'], [/^\/evaluations/, 'Evaluations'], [/^\/inspector/, 'Inspector test'],
  [/^\/reports/, 'Reports'], [/^\/activity/, 'Activity'], [/^\/settings/, 'Settings'], [/^\/signin/, 'Sign in'], [/^\/signup/, 'Create a workspace'],
  [/^\/welcome/, 'Acceptance testing for safety vision'], [/^\/r\//, 'Readiness report'],
];

function Private({ children }) {
  const { me } = useAuth();
  const loc = useLocation();
  if (me === undefined) return <div className="content"><PageLoading /></div>;
  if (me === null) return <Navigate to={`/signin?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  return <Layout><Suspense fallback={<PageLoading />}>{children}</Suspense></Layout>;
}

function RootRoute() {
  const { me } = useAuth();
  if (me === undefined) return null;
  if (me === null) return <Landing />;
  return <Private><Home /></Private>;
}

export default function App() {
  useRevealObserver();
  const loc = useLocation();
  useEffect(() => {
    const t = TITLES.find(([rx]) => rx.test(loc.pathname));
    document.title = t ? `${t[1]} · Viswise` : 'Viswise';
  }, [loc.pathname]);
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route path="/" element={<RootRoute />} />
        <Route path="/welcome" element={<Landing />} />
        <Route path="/signin" element={<Auth mode="signin" />} />
        <Route path="/signup" element={<Auth mode="signup" />} />
        <Route path="/invite/:token" element={<Auth mode="invite" />} />
        <Route path="/r/:token" element={<PublicReport />} />
        <Route path="/rulebooks" element={<Private><Rulebooks /></Private>} />
        <Route path="/rulebooks/:id" element={<Private><RulebookEdit /></Private>} />
        <Route path="/tests" element={<Private><Suites /></Private>} />
        <Route path="/tests/new" element={<Private><SuiteNew /></Private>} />
        <Route path="/tests/:id" element={<Private><Suite /></Private>} />
        <Route path="/tasks/:id" element={<Private><Task /></Private>} />
        <Route path="/models" element={<Private><Models /></Private>} />
        <Route path="/evaluations" element={<Private><Evaluations /></Private>} />
        <Route path="/evaluations/new" element={<Private><EvalNew /></Private>} />
        <Route path="/evaluations/:id" element={<Private><Evaluation /></Private>} />
        <Route path="/inspector/:id" element={<Private><Inspector /></Private>} />
        <Route path="/reports" element={<Private><Reports /></Private>} />
        <Route path="/reports/:id" element={<Private><Report /></Private>} />
        <Route path="/activity" element={<Private><ActivityPage /></Private>} />
        <Route path="/settings" element={<Private><SettingsPage /></Private>} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
