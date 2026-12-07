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
    let r;
    try { r = await backend.handle(ev.data); } catch (e) { r = { status: 500, headers: { 'Content-Type': 'text/plain' }, body: String(e) }; }
    let body = r.body;
    const xfer = [];
    if (body instanceof Uint8Array) {
      if (body.byteOffset || body.byteLength !== body.buffer.byteLength) body = body.slice();
      body = body.buffer;
    }
    if (body instanceof ArrayBuffer) xfer.push(body);
    port.postMessage({ status: r.status, headers: r.headers, body }, xfer);
  };
  window.magpieWeb = {
    backend, sources,
    addHandle: h => sources.add(new HandleSource(h)).path,
    addFiles: (files, name) => sources.add(fromFileList(files, name)).path,
  };
  return window.magpieWeb;
}
