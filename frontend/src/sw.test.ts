import { describe, expect, it } from 'vitest';
import workerSource from '../public/sw.js?raw';

type CachedResponse = { text: () => Promise<string>; clone: () => CachedResponse };

function makeResponse(body: string): CachedResponse {
  return { text: async () => body, clone: () => makeResponse(body) };
}

describe('service worker release upgrade', () => {
  it('removes stale hashed assets and precaches the current release', async () => {
    const origin = 'https://gridshift.example';
    const oldCacheName = 'gridshift-shell-v4';
    const storage = new Map<string, Map<string, CachedResponse>>();
    const oldCache = new Map<string, CachedResponse>([
      [`${origin}/`, makeResponse('<script src="/assets/index-old.js"></script>')],
      [`${origin}/assets/index-old.js`, makeResponse('old release')],
    ]);
    storage.set(oldCacheName, oldCache);
    const currentHtml = '<script type="module" src="/assets/index-new.js"></script><link href="/assets/index-new.css">';
    const fetchAsset = async (input: string | URL | { url: string }) => {
      const url = typeof input === 'string' ? new URL(input, origin) : input instanceof URL ? input : new URL(input.url);
      return makeResponse(url.pathname === '/' ? currentHtml : 'current release asset');
    };
    const caches = {
      open: async (name: string) => {
        if (!storage.has(name)) storage.set(name, new Map());
        const entries = storage.get(name)!;
        return {
          addAll: async (paths: string[]) => {
            for (const path of paths) entries.set(new URL(path, origin).href, (await fetchAsset(path)).clone());
          },
          match: async (request: string) => entries.get(new URL(request, origin).href),
          put: async (request: string | URL, response: CachedResponse) => entries.set(new URL(request.toString(), origin).href, response),
        };
      },
      keys: async () => [...storage.keys()],
      delete: async (name: string) => storage.delete(name),
      match: async (request: string) => {
        for (const entries of storage.values()) {
          const hit = entries.get(new URL(request, origin).href);
          if (hit) return hit;
        }
        return undefined;
      },
    };
    const listeners = new Map<string, (event: { waitUntil: (promise: Promise<unknown>) => void }) => void>();
    const self = {
      location: { origin },
      clients: { claim: async () => undefined },
      addEventListener: (name: string, listener: (event: { waitUntil: (promise: Promise<unknown>) => void }) => void) => listeners.set(name, listener),
      skipWaiting: () => undefined,
    };
    new Function('self', 'caches', 'fetch', 'URL', 'Response', workerSource)(self, caches, fetchAsset, URL, {});

    const installWaits: Promise<unknown>[] = [];
    listeners.get('install')!({ waitUntil: promise => installWaits.push(promise) });
    await Promise.all(installWaits);
    const activateWaits: Promise<unknown>[] = [];
    listeners.get('activate')!({ waitUntil: promise => activateWaits.push(promise) });
    await Promise.all(activateWaits);

    expect(storage.has(oldCacheName)).toBe(false);
    expect(storage.size).toBe(1);
    const currentCache = [...storage.values()][0];
    expect(currentCache.has(`${origin}/assets/index-old.js`)).toBe(false);
    expect(currentCache.has(`${origin}/assets/index-new.js`)).toBe(true);
    expect(currentCache.has(`${origin}/assets/index-new.css`)).toBe(true);
  });

  it('precaches lazily loaded chunks from the build manifest so the app opens offline', async () => {
    const origin = 'https://gridshift.example';
    const cached = new Set<string>();
    const manifest = JSON.stringify({ 'index.html': { file: 'assets/index-a.js', css: ['assets/index-a.css'] }, 'src/app/AppSection.tsx': { file: 'assets/AppSection-b.js', isDynamicEntry: true } });
    const fetchAsset = async (input: string) => { const path = new URL(input, origin).pathname; return makeResponse(path === '/.vite/manifest.json' ? manifest : path === '/' ? '<script src="/assets/index-a.js"></script>' : 'asset'); };
    const cacheApi = {
      open: async () => ({ addAll: async (paths: string[]) => paths.forEach(p => cached.add(new URL(p, origin).pathname)), match: async (p: string) => makeResponse(new URL(p, origin).pathname === '/' ? '<script src="/assets/index-a.js"></script>' : ''), put: async () => undefined }),
      keys: async () => [], delete: async () => true, match: async () => undefined,
    };
    const listeners = new Map<string, (event: { waitUntil: (p: Promise<unknown>) => void }) => void>();
    const self = { location: { origin }, clients: { claim: async () => undefined }, skipWaiting: () => undefined, addEventListener: (name: string, fn: (event: { waitUntil: (p: Promise<unknown>) => void }) => void) => listeners.set(name, fn) };
    new Function('self', 'caches', 'fetch', 'URL', 'Response', workerSource)(self, cacheApi, fetchAsset, URL, {});
    const waits: Promise<unknown>[] = [];
    listeners.get('install')!({ waitUntil: p => waits.push(p) });
    await Promise.all(waits);
    expect(cached.has('/assets/AppSection-b.js')).toBe(true);
    expect(cached.has('/assets/index-a.css')).toBe(true);
  });

  it('serves the network page on navigation so a new deploy is picked up, and the cached page offline', async () => {
    const origin = 'https://gridshift.example';
    const cache = new Map<string, CachedResponse>([[`${origin}/`, makeResponse('old page')]]);
    let online = true;
    const network = async () => { if (!online) throw new TypeError('offline'); return { ...makeResponse('new page'), ok: true }; };
    const caches = {
      open: async () => ({ put: async (request: { url: string } | string, response: CachedResponse) => { cache.set(typeof request === 'string' ? new URL(request, origin).href : request.url, response); } }),
      match: async (request: { url: string } | string) => cache.get(typeof request === 'string' ? new URL(request, origin).href : request.url),
    };
    const listeners = new Map<string, (event: unknown) => void>();
    const self = { location: { origin }, clients: { claim: async () => undefined }, skipWaiting: () => undefined, addEventListener: (name: string, fn: (event: unknown) => void) => listeners.set(name, fn) };
    new Function('self', 'caches', 'fetch', 'URL', 'Response', workerSource)(self, caches, network, URL, { error: () => makeResponse('error') });
    const navigate = async () => {
      let responded: Promise<CachedResponse> | undefined;
      listeners.get('fetch')!({ request: { method: 'GET', mode: 'navigate', url: `${origin}/` }, respondWith: (p: Promise<CachedResponse>) => { responded = p; } });
      return (await responded!).text();
    };
    expect(await navigate()).toBe('new page');
    online = false;
    expect(await navigate()).toBe('new page');
  });
});
