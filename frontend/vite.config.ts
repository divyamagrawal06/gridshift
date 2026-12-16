import { defineConfig, type Plugin } from 'vitest/config';
import react from '@vitejs/plugin-react';

// Older builds registered the offline service worker during development too, and it served Vite's
// source modules from its cache, so edits never showed. In dev, /sw.js is a worker that clears its
// caches, unregisters itself and reloads open tabs. Production builds keep the real public/sw.js.
const devServiceWorkerKillSwitch: Plugin = {
  name: 'dev-service-worker-kill-switch',
  apply: 'serve',
  configureServer(server) {
    server.middlewares.use('/sw.js', (_req, res) => {
      res.setHeader('Content-Type', 'text/javascript');
      res.setHeader('Cache-Control', 'no-store');
      res.end(`self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys()) await caches.delete(key);
  await self.registration.unregister();
  for (const client of await self.clients.matchAll({ type: 'window' })) client.navigate(client.url);
})()));`);
    });
  },
};

export default defineConfig({
  plugins: [react(), devServiceWorkerKillSwitch],
  // The service worker reads dist/.vite/manifest.json to precache lazily loaded chunks for offline use.
  build: { manifest: true },
  // Tests call the API at relative paths (as the BackupCard test expects), whatever a local .env.local says.
  test: { environment: 'jsdom', setupFiles: './src/test-setup.ts', env: { VITE_API_BASE_URL: '' } },
});
