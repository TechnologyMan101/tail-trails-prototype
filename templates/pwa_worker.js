const scope = self.registration.scope;
const offlineUrl = new URL('offline', scope).href;
const cachePrefix = 'tail-trails-offline:' + encodeURIComponent(scope) + ':';
const cacheName = cachePrefix + '{{ build|escapejs }}';

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    await cache.add(new Request(offlineUrl, {
      cache: 'reload',
      credentials: 'omit',
      redirect: 'error',
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith(cachePrefix) && name !== cacheName)
      .map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || request.mode !== 'navigate' || !request.url.startsWith(scope)) {
    return;
  }
  // Live navigations use the existing session and server permissions.
  event.respondWith(fetch(request).catch(async () => {
    const fallback = await caches.match(offlineUrl, {cacheName});
    return fallback || Response.error();
  }));
});
