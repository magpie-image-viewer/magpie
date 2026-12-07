// SPDX-License-Identifier: GPL-3.0-or-later
// sw.js - the Service Worker of the browser version (web/app/sw.js, copied to the site root by web/build.sh).
// The viewer page asks /api/... (and /icons/...) at the root of the origin, as it does from af_viewer.py. This worker
// answers those requests: /api/* goes to the backend inside the page that made the request (web/app/main.js, by
// message), and a root path of the site's own files is mapped into the site folder (a project site on GitHub
// Pages lives under /<repository>/).
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
// a hard reload (Ctrl+Shift+R) loads the page without its Service Worker: web/app/boot.js asks for it here
self.addEventListener('message', e => { if (e.data === 'magpie-claim') e.waitUntil(self.clients.claim()); });

const scope = () => new URL(self.registration.scope);

async function relay(e, u) {
  const client = await self.clients.get(e.clientId || e.resultingClientId);
  if (!client) return new Response('the page that asked is gone', { status: 503 });
  const body = e.request.method === 'POST' ? await e.request.text() : undefined;
  const ch = new MessageChannel();
  const reply = new Promise(ok => (ch.port1.onmessage = m => ok(m.data)));
  client.postMessage({ type: 'magpie-api', method: e.request.method, url: u.pathname + u.search, body }, [ch.port2]);
  const r = await reply;
  return new Response(r.body, { status: r.status, headers: r.headers });
}

self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.origin !== self.location.origin) return;
  if (u.pathname.startsWith('/api/')) return e.respondWith(relay(e, u));
  const base = scope().pathname;
  if (base !== '/' && !u.pathname.startsWith(base) && /^\/(icons\/|[^/]+\.(png|ico|svg|json)$)/.test(u.pathname))
    return e.respondWith(fetch(new URL(u.pathname.slice(1) + u.search, scope())));
});
