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
});
