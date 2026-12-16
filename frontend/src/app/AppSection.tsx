import { Navigate, Route, Routes, useLocation } from 'react-router';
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
  if (useLocation().hash === '#home') return <Navigate to="/" replace />;
  return <WorkspaceProvider>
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
