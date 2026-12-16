const CACHE = 'gridshift-shell-v8';
const SHELL = ['/', '/manifest.webmanifest', '/data/trustbridge-summary.json', '/data/esmi-summary.json'];
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(SHELL);
    const page = await cache.match('/');
    const html = await page.text();
    const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^\"]+)"/g)].map(([, path]) => path);
    if (assets.length) await cache.addAll([...new Set(assets)]);
    // Lazily loaded chunks (the /app section, animation features) are not referenced by index.html;
    // precache everything in Vite's build manifest so the app opens offline after any first visit.
    try {
      const manifest = JSON.parse(await (await fetch('/.vite/manifest.json')).text());
      const files = Object.values(manifest).flatMap(entry => [entry.file, ...(entry.css || [])]).filter(Boolean).map(file => `/${file}`);
      if (files.length) await cache.addAll([...new Set(files)]);
    } catch { /* No manifest (dev or an older build): runtime caching still covers visited chunks. */ }
  })());
  self.skipWaiting();
});
self.addEventListener('activate', event => { event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))); self.clients.claim(); });
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
  if (event.request.mode === 'navigate') {
    // Network first for pages so a new deploy is picked up; the cached shell keeps the app usable offline.
    event.respondWith((async () => {
      try {
        const response = await fetch(event.request);
        if (response.ok) await (await caches.open(CACHE)).put('/', response.clone());
        return response;
      } catch {
        return await caches.match('/') || Response.error();
      }
    })());
    return;
  }
  event.respondWith((async () => {
    const cached = await caches.match(event.request, { ignoreVary: true });
    if (cached) return cached;
    try {
      const response = await fetch(event.request);
      if (response.ok) await (await caches.open(CACHE)).put(event.request, response.clone());
      return response;
    } catch {
      return event.request.mode === 'navigate' ? await caches.match('/') || Response.error() : Response.error();
    }
  })());
});
