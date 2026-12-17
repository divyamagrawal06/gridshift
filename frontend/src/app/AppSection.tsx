import { useEffect } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router';
import { setAccount, useAccount } from './account';
import { WorkspaceProvider } from './workspace';
import { AppLayout } from './AppLayout';
import { OverviewView } from '../views/OverviewView';
import { WorkflowView } from '../views/WorkflowView';
import { ScheduleView } from '../views/ScheduleView';
import { EvaluationView } from '../views/EvaluationView';
import { DataView } from '../views/DataView';
import LivePage from '../LivePage';

/** Everything under /app, loaded as its own chunk so the landing page stays light. */
export default function AppSection() {
  // Home's own HomeLink (PR #4) points at #home; inside the app that means going back to the home page.
  const { hash, pathname } = useLocation();
  const account = useAccount();
  // The live page shows the demo bakery's day, so its address signs in to the bakery instead of turning people away.
  const live = pathname.startsWith('/app/live');
  useEffect(() => { if (live) setAccount('bakery'); }, [live]);
  if (hash === '#home') return <Navigate to="/" replace />;
  if (live && !account.phoneAgent) return null;
  return <WorkspaceProvider key={account.id} account={account}>
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<OverviewView />} />
        <Route path="workflow" element={<WorkflowView />} />
        <Route path="schedule" element={<ScheduleView />} />
        <Route path="live" element={<LivePage />} />
        <Route path="evaluation" element={<EvaluationView />} />
        <Route path="data" element={<DataView />} />
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Route>
    </Routes>
  </WorkspaceProvider>;
}
