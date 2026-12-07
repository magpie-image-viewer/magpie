// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/main.js - starts the browser version inside the viewer page: the backend (backend.js) on the engine
// workers, answering the Service Worker's /api messages. window.magpieWeb lets the folder screens (and the checks)
// add folders.
import { Backend } from './backend.js';
import { Pool } from './pool.js';
import { Sources, HandleSource, fromFileList } from './sources.js';
import { MemoryStore } from './store.js';

export async function start() {
  const sources = new Sources();
  const engine = new Pool(new URL('../engine/worker.js', import.meta.url));
  const backend = new Backend({ sources, engine, store: new MemoryStore() });
  navigator.serviceWorker.onmessage = async ev => {
    if (!ev.data || ev.data.type !== 'magpie-api') return;
    const port = ev.ports[0];
    try {
      const r = await backend.handle(ev.data);
      // a body the backend keeps (its image caches) goes as a copy; only a fresh one (r.own: a RAW render) is transferred
      let body = r.body;
      if (ArrayBuffer.isView(body)) body = r.own && !body.byteOffset && body.byteLength === body.buffer.byteLength ? body.buffer : body.slice().buffer;
      else if (body instanceof ArrayBuffer && !r.own) body = body.slice(0);
      port.postMessage({ status: r.status, headers: r.headers, body }, body instanceof ArrayBuffer && r.own ? [body] : []);
    } catch (e) {
      port.postMessage({ status: 500, headers: { 'Content-Type': 'text/plain' }, body: String((e && e.message) || e) });
    }
  };
  window.magpieWeb = {
    backend, sources,
    addHandle: h => sources.add(new HandleSource(h)).path,
    addFiles: (files, name) => sources.add(fromFileList(files, name)).path,
  };
  return window.magpieWeb;
}
