import React from 'react';
import { createRoot } from 'react-dom/client';
import { preloadFeatures } from 'motion/react';
import App from './App';
import './styles/base.css';
import './styles/merged-components.css';
import './styles/merged-components-theme.css';

// Production only: in dev the worker would cache Vite's source modules and serve stale code.
if (import.meta.env.PROD && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => undefined);
// Older builds registered the worker in dev too. Remove any left behind so it cannot serve stale modules.
if (import.meta.env.DEV && 'serviceWorker' in navigator) {
  navigator.serviceWorker.getRegistrations().then(async registrations => {
    if (!registrations.length) return;
    await Promise.all(registrations.map(r => r.unregister()));
    if ('caches' in window) await Promise.all((await caches.keys()).map(key => caches.delete(key)));
    window.location.reload();
  }).catch(() => undefined);
}

// motion 15 loads its animation features lazily. Without this, anything that starts at opacity 0
// (route transitions, scroll reveals) stays invisible for up to a second until they arrive.
const render = () => createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
preloadFeatures().catch(() => undefined).finally(render);
