const SHELL_CACHE = 'vidur-shell-v7';
const ASSET_CACHE = 'vidur-assets-v2';
const MAX_IMMUTABLE_ASSET_ENTRIES = 120;

const STATIC_ASSETS = [
  '/index.html',
  '/manifest.json',
  '/fonts/inter-latin.woff2',
  '/fonts/inter-symbols.woff2',
  '/logo.png',
  '/logo-320.webp',
  '/logo-480.webp',
  '/logo-dark.png',
  '/logo-dark-320.webp',
  '/logo-dark-480.webp',
  '/logo-icon-96.png',
  '/logo-icon-96.webp',
  '/pwa-icon-192.png',
  '/pwa-maskable-192.png',
  '/pwa-icon-512.png',
  '/pwa-maskable-512.png',
  '/apple-touch-icon.png',
];

function isImmutableAsset(pathname) {
  return pathname.startsWith('/assets/') || pathname.startsWith('/fonts/');
}

function isApiOrRealtimePath(pathname) {
  return (
    pathname === '/api' ||
    pathname.startsWith('/api/') ||
    pathname === '/ws' ||
    pathname.startsWith('/ws/') ||
    pathname === '/health'
  );
}

function isDevInternalPath(url) {
  return (
    url.pathname.startsWith('/@') ||
    url.pathname === '/src' ||
    url.pathname.startsWith('/src/') ||
    url.pathname.startsWith('/node_modules/') ||
    url.searchParams.has('t') ||
    url.searchParams.has('import')
  );
}

function isCacheableStaticResponse(pathname, response) {
  if (!response || response.status !== 200 || response.type !== 'basic') {
    return false;
  }
  if (pathname.endsWith('.mp4')) {
    return false;
  }
  const contentType = (response.headers.get('content-type') || '').toLowerCase();
  // Allow text/html only for /index.html; block SPA HTML rewrites from poisoning JS/CSS/font/image entries
  if (pathname !== '/index.html' && contentType.includes('text/html')) {
    return false;
  }
  return true;
}

async function pruneAssetCache() {
  const assetCache = await caches.open(ASSET_CACHE);
  const keys = await assetCache.keys();
  if (keys.length <= MAX_IMMUTABLE_ASSET_ENTRIES) {
    return;
  }
  const excessCount = keys.length - MAX_IMMUTABLE_ASSET_ENTRIES;
  await Promise.all(keys.slice(0, excessCount).map((req) => assetCache.delete(req)));
}

self.addEventListener('install', (event) => {
  const isFirstInstall = !self.registration.active;
  event.waitUntil(
    Promise.all([caches.open(SHELL_CACHE), caches.open(ASSET_CACHE)])
      .then(([shellCache, assetCache]) =>
        Promise.allSettled(
          STATIC_ASSETS.map(async (asset) => {
            const req = new Request(asset, {
              cache: 'reload',
              mode: asset.startsWith('/fonts/') ? 'cors' : 'same-origin',
            });
            const res = await fetch(req);
            if (!isCacheableStaticResponse(asset, res)) {
              return;
            }
            const bucket = isImmutableAsset(asset) ? assetCache : shellCache;
            await bucket.put(req, res);
          })
        )
      )
      .then(() => {
        // Activate immediately only on initial install; during updates keep active tabs stable
        if (isFirstInstall) {
          return self.skipWaiting();
        }
        return undefined;
      })
  );
});

self.addEventListener('activate', (event) => {
  const expectedCaches = new Set([SHELL_CACHE, ASSET_CACHE]);
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.map((key) => {
            if (!expectedCaches.has(key)) {
              return caches.delete(key);
            }
            return Promise.resolve(false);
          })
        )
      )
      .then(() => pruneAssetCache())
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

self.addEventListener('fetch', (event) => {
  let url;
  try {
    url = new URL(event.request.url);
  } catch {
    return;
  }

  // Never intercept non-GET requests, Range requests, or authenticated API calls
  if (
    event.request.method !== 'GET' ||
    event.request.headers.has('range') ||
    event.request.headers.has('authorization')
  ) {
    return;
  }

  // Only handle same-origin HTTP(S) traffic
  if (url.origin !== self.origin) {
    return;
  }

  // Never intercept or cache API routes, WebSockets, SW script itself, or browser extensions
  if (
    isApiOrRealtimePath(url.pathname) ||
    url.pathname === '/service-worker.js' ||
    url.protocol.startsWith('chrome-extension')
  ) {
    return;
  }

  // Bypass Vite dev-only module endpoints
  if (isDevInternalPath(url)) {
    return;
  }

  // SPA document navigations: strict Network-First with cached /index.html offline fallback
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request)
        .then((networkResponse) => {
          const contentType = (networkResponse.headers.get('content-type') || '').toLowerCase();
          if (
            networkResponse &&
            networkResponse.status === 200 &&
            networkResponse.type === 'basic' &&
            contentType.includes('text/html')
          ) {
            const responseToCache = networkResponse.clone();
            event.waitUntil(
              caches.open(SHELL_CACHE).then((cache) => cache.put('/index.html', responseToCache))
            );
          }
          return networkResponse;
        })
        .catch(async () => {
          const shellCache = await caches.open(SHELL_CACHE);
          const cached = await shellCache.match('/index.html');
          if (cached) return cached;
          return new Response(
            '<!doctype html><html><body style="font-family:sans-serif;padding:2rem;text-align:center"><h2>Offline</h2><p>You appear to be offline. Reconnect and try again.</p></body></html>',
            {
              status: 503,
              statusText: 'Service Unavailable',
              headers: { 'Content-Type': 'text/html; charset=utf-8' },
            }
          );
        })
    );
    return;
  }

  // Static & versioned assets: strict Cache-First (no redundant background network fetches)
  const targetCacheName = isImmutableAsset(url.pathname) ? ASSET_CACHE : SHELL_CACHE;

  event.respondWith(
    caches.open(targetCacheName).then((cache) =>
      cache.match(event.request, { ignoreVary: true }).then((cachedResponse) => {
        if (cachedResponse) {
          return cachedResponse;
        }

        return fetch(event.request)
          .then((networkResponse) => {
            if (isCacheableStaticResponse(url.pathname, networkResponse)) {
              const responseToCache = networkResponse.clone();
              event.waitUntil(
                cache.put(event.request, responseToCache).then(() =>
                  targetCacheName === ASSET_CACHE ? pruneAssetCache() : undefined
                )
              );
            }
            return networkResponse;
          })
          .catch(
            () =>
              new Response('Network offline or resource unavailable', {
                status: 503,
                statusText: 'Service Unavailable',
                headers: { 'Content-Type': 'text/plain' },
              })
          );
      })
    )
  );
});
