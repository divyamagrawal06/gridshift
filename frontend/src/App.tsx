import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router';
import { MotionConfig } from 'motion/react';
import Home from './Home';

const AppSection = lazy(() => import('./app/AppSection'));

/** Shown while the app chunk loads; matches the app background so there is no flash. */
function Loading() {
  return <div role="status" style={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', color: 'var(--ink-3)', fontSize: 'var(--fs-small)' }}>Opening GridShift…</div>;
}

/** The home page; old links to /#planner (from before routes existed) open the app. */
function HomeRoute() {
  const { hash } = useLocation();
  return hash === '#planner' ? <Navigate to="/app" replace /> : <Home />;
}

/** Routes without a router, so tests can mount them in a MemoryRouter. */
export function AppRoutes() {
  return <MotionConfig reducedMotion="user">
    <Routes>
      <Route path="/" element={<HomeRoute />} />
      <Route path="/app/*" element={<Suspense fallback={<Loading />}><AppSection /></Suspense>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  </MotionConfig>;
}

export default function App() {
  return <BrowserRouter><AppRoutes /></BrowserRouter>;
}
