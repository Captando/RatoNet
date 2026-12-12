/**
 * RatoNet GPS Tracker — Service Worker
 * Cache shell. The client persists GPS points in IndexedDB.
 */

const CACHE_NAME = 'ratonet-pwa-v4';  // v4: apaga o v3, que pode ter gravado /pwa/?key=…
const SHELL_URLS = [
  '/pwa/',
  '/pwa/tracker.html',
  '/pwa/queue.js',
  '/static/pwa/manifest.json',
  '/static/css/tokens.css',
  '/static/css/base.css',
  '/static/js/ui.js',
  '/static/js/dom.js',
  '/static/icons/icons.svg',
  '/static/fonts/atkinson-hyperlegible-next-var-latin.woff2',
  '/static/fonts/atkinson-hyperlegible-mono-var-latin.woff2',
  '/static/fonts/barlow-semi-condensed-700-latin.woff2',
  '/static/brand/favicon.svg',
  '/static/brand/favicon-32.png',
  '/static/brand/icon-192.png',
];
// Só estes caminhos passam pelo cache; /api/* e /ws/* ficam de fora e vão sempre à rede.
const CACHED_PREFIXES = ['/pwa/', '/static/pwa/', '/static/css/', '/static/js/', '/static/icons/', '/static/fonts/', '/static/brand/'];

// --- Install: cacheia shell ---
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_URLS))
  );
  self.skipWaiting();
});

// --- Activate: limpa caches antigos ---
self.addEventListener('activate', (event) => {
  event.waitUntil(Promise.all([
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k.startsWith('ratonet-pwa-') && k !== CACHE_NAME).map((k) => caches.delete(k)))
    ),
    self.clients.claim(),
  ]));
});

// --- Fetch: network-first com fallback para cache ---
self.addEventListener('fetch', (event) => {
  const { request } = event;

  // API calls: network only (não cacheia dados dinâmicos)
  const url = new URL(request.url);
  // Nada com query vai ao cache: uma URL com segredo (?key=…) ficaria gravada até a troca de versão.
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.search ||
      !CACHED_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) {
    return;
  }

  event.respondWith(
    fetch(request)
      .then((response) => {
        // Cacheia resposta válida
        if (response.ok) {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
        }
        return response;
      })
      .catch(() => caches.match(request))
  );
});
