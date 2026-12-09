// Lineup's service worker, emitted at build time by vite.config.ts (`serviceWorker()`), which
// fills in the version and the files to precache.
//
// - The app shell (index.html, the hashed scripts and styles, the manifest, the icons) is
//   cached at install, so the window opens offline.
// - Navigations are network-first and fall back to the cached index.html.
// - Hashed assets are cache-first: their names change with their content.
// - The Hub API (/hub/v1) is network-first. Only successful GETs are kept, in their own
//   cache, so the app can show what it showed last when offline. The page empties that
//   cache when the device signs out or the server answers 401 ("lineup-api" below).

const VERSION = '__LINEUP_VERSION__';
const PRECACHE = __LINEUP_PRECACHE__;
const SHELL_CACHE = `lineup-shell-${VERSION}`;
const API_CACHE = 'lineup-api';
const SCOPE = new URL(self.registration.scope);
const API_PREFIX = '/hub/v1/';
// Never kept: the pairing secrets, and the position history and its passkeys (§2.7), which
// the app shows only after a passkey check.
const NO_CACHE_API = ['/hub/v1/devices/pair', '/hub/v1/pairing-codes', '/hub/v1/location/history', '/hub/v1/passkeys', '/hub/v1/accounts/flows'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE.map((path) => new URL(path, SCOPE).href)))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith('lineup-shell-') && key !== SHELL_CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'lineup:forget-api') {
    event.waitUntil(caches.delete(API_CACHE));
  }
});

// A timer's notification (features/timers/alarm.ts): a click brings the app back on Minuteurs.
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.path ?? 'timers', SCOPE).href;
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windows) => {
      const open = windows.find((client) => client.url.startsWith(SCOPE.href));
      if (!open) return self.clients.openWindow(target);
      open.postMessage({ type: 'lineup:open', path: event.notification.data?.path ?? 'timers' });
      return open.focus();
    }),
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith(API_PREFIX)) {
    if (NO_CACHE_API.some((path) => url.pathname.startsWith(path))) return;
    // Read with a passkey check: what it unlocked (a reply saying where the user was) is
    // never kept for later.
    if (request.headers.has('X-Hub-Step-Up')) return;
    event.respondWith(apiNetworkFirst(request));
    return;
  }
  if (!url.pathname.startsWith(SCOPE.pathname)) return;

  if (request.mode === 'navigate') {
    event.respondWith(shellNetworkFirst(request));
    return;
  }
  if (url.pathname.startsWith(`${SCOPE.pathname}assets/`)) {
    event.respondWith(cacheFirst(request));
    return;
  }
  event.respondWith(staleWhileRevalidate(request));
});

async function shellNetworkFirst(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(SHELL_CACHE);
      await cache.put(new URL('./', SCOPE).href, response.clone());
    }
    return response;
  } catch (error) {
    const cached = await caches.match(new URL('./', SCOPE).href);
    if (cached) return cached;
    throw error;
  }
}

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) {
    const cache = await caches.open(SHELL_CACHE);
    await cache.put(request, response.clone());
  }
  return response;
}

async function staleWhileRevalidate(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request);
  const network = fetch(request)
    .then((response) => {
      if (response.ok) cache.put(request, response.clone());
      return response;
    })
    .catch(() => cached);
  return cached || network;
}

async function apiNetworkFirst(request) {
  try {
    const response = await fetch(request);
    if (response.status === 200) {
      const cache = await caches.open(API_CACHE);
      await cache.put(request.url, response.clone());
    } else if (response.status === 401) {
      await caches.delete(API_CACHE);
    }
    return response;
  } catch (error) {
    const cached = await caches.match(request.url, { cacheName: API_CACHE });
    if (cached) {
      const headers = new Headers(cached.headers);
      headers.set('X-Lineup-Offline', '1');
      return new Response(cached.body, { status: 200, headers });
    }
    throw error;
  }
}
