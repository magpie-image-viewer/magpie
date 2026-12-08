// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/main.js - starts the browser version inside the viewer page: the backend (backend.js) on the engine
// workers, answering the Service Worker's /api messages. window.magpieWeb lets the folder screens (and the checks)
// add folders.
import { Backend } from './backend.js';
import { Pool } from './pool.js';
import { Sources, HandleSource, fromFileList } from './sources.js';
import { MemoryStore } from './store.js';

// Open folder (POST /api/root/pick, as af_viewer.post_root_pick): the browser's folder dialog. Chromium: a directory
// handle opened for reading (showDirectoryPicker); other browsers: a folder input. -> {ok, root, open} or {cancelled}.
// The page's click is still the user's gesture here: the request came from it a moment ago.
async function pickFolder(sources, backend, upload = false) {
  let path;
  if (window.showDirectoryPicker && !upload) {
    let h;
    try { h = await window.showDirectoryPicker({ id: 'magpie-photos', mode: 'read' }); } catch (e) {
      if (e && e.name === 'AbortError') return { cancelled: true };
      throw e;
    }
    path = sources.add(new HandleSource(h)).path;
  } else {
    const files = await new Promise(ok => {
      const i = document.createElement('input');
      i.type = 'file'; i.webkitdirectory = true; i.multiple = true;
      i.onchange = () => ok(i.files);
      i.oncancel = () => ok(null);
      i.click();
    });
    if (!files || !files.length) return { cancelled: true };
    path = sources.add(fromFileList(files)).path;
  }
  const dirs = await backend.tree(), first = dirs.find(d => (d.path === path || d.path.startsWith(path + '/')) && d.raw > 0);
  return { ok: true, root: path, open: first ? first.path : path };
}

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
  backend.pickFolder = () => pickFolder(sources, backend);
  window.magpieWeb = {
    backend, sources,
    addHandle: h => sources.add(new HandleSource(h)).path,
    addFiles: (files, name) => sources.add(fromFileList(files, name)).path,
    // Open folder from the page's button: the dialog opens inside the click (a browser shows it only during a user
    // gesture), then the page opens the first folder with frames, as after POST /api/root/pick
    // upload: the folder input instead of folder access (Chrome refuses folder access under /run, where Linux mounts
    // removable drives, and to the home, Desktop, Documents and Downloads folders themselves)
    openFolder: async (upload = false) => {
      try {
        const j = await pickFolder(sources, backend, upload);
        if (!j.cancelled) await window.loadTree(j.open || j.root);
      } catch (e) {
        window.toast('Open folder failed: ' + ((e && e.message) || e), true);
      }
    },
  };
  return window.magpieWeb;
}
